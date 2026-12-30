"""WebSocket commands for the Ramses Debugger feature.

This module implements websocket endpoints used by the debugger cards, e.g.:

- traffic statistics (live + log-backed)
- log file listing/tail/search
- packet log file listing/message parsing
- debugger cache diagnostics

Some endpoints use a shared
:class:`~custom_components.ramses_extras.features.ramses_debugger.debugger_cache.DebuggerCache`
to de-duplicate expensive work across multiple card instances.
"""

import logging
from collections import Counter
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers.hassio import is_hassio

from custom_components.ramses_extras.const import DOMAIN
from custom_components.ramses_extras.framework.helpers.config.export import (
    export_config_to_yaml,
)

from .const import DOMAIN as RAMSES_DEBUGGER_DOMAIN
from .debugger_cache import DebuggerCache, freeze_for_key
from .log_backend import (
    LogSnapshot,
    discover_log_files,
    extract_windowed_log,
    get_configured_log_path,
    get_configured_packet_log_path,
    read_file_lines,
    resolve_log_file_id,
    search_with_context,
    tail_text,
)
from .messages_provider import get_messages_from_sources
from .supervisor_log import (
    SUPERVISOR_LOG_ID,
    SUPERVISOR_LOG_IDS,
    SUPERVISOR_LOG_LINES,
    SupervisorLogError,
    held_supervisor_log,
    read_supervisor_log,
)
from .traffic_collector import TrafficCollector

if TYPE_CHECKING:
    from homeassistant.components.websocket_api import ActiveConnection

_LOGGER = logging.getLogger(__name__)


def _inject_version(hass: HomeAssistant, result: Any) -> Any:
    """Register ramses_debugger WebSocket commands.

    :param hass: Home Assistant instance
    :param result: Result data to send
    :return: Result with version injected if it's a dict
    """
    if isinstance(result, dict):
        version = hass.data.get(DOMAIN, {}).get("_integration_version", "0.0.0")
        result["_backend_version"] = version
    return result


def _get_cache(hass: HomeAssistant) -> DebuggerCache | None:
    """Return the shared debugger cache instance, if configured."""
    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        return None

    debugger_data = domain_data.get(RAMSES_DEBUGGER_DOMAIN)
    if not isinstance(debugger_data, dict):
        return None

    cache = debugger_data.get("cache")
    if not isinstance(cache, DebuggerCache):
        return None

    return cache


def _get_cache_ttl_s(hass: HomeAssistant) -> float:
    """Return cache TTL in seconds from config entry options."""
    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        return 1.0

    entry = domain_data.get("config_entry")
    options = getattr(entry, "options", {}) if entry else {}
    ttl_ms = options.get("ramses_debugger_cache_ttl_ms")
    if isinstance(ttl_ms, int):
        return max(0.0, float(ttl_ms) / 1000.0)

    return 1.0


def _file_state(path: Path | LogSnapshot) -> tuple[int, int] | None:
    """Return a stable file state tuple for cache keying.

    :return: ``(mtime_ns, size)`` if the file exists, otherwise ``None``.
    """
    if isinstance(path, LogSnapshot):
        return None
    try:
        st = path.stat()
    except OSError:
        return None
    return (int(st.st_mtime_ns), int(st.st_size))


async def _resolve_log(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
    *,
    held: bool = False,
) -> Path | LogSnapshot | None:
    """Return the log a request is about, or send the error.

    :param hass: Home Assistant instance
    :param connection: Connection the request came from
    :param msg: The request, with the ``file_id`` of the log
    :param held: Whether the log of the Supervisor may be as it was read last
    :return: The log, or None when an error was sent
    """
    file_id = msg.get("file_id")
    if not isinstance(file_id, str) or not file_id:
        connection.send_error(msg["id"], "invalid_file_id", "Missing file_id")
        return None

    if file_id in SUPERVISOR_LOG_IDS and is_hassio(hass):
        # The same rule as for the log page of Home Assistant
        if not connection.user.is_admin:
            connection.send_error(msg["id"], "unauthorized", "Unauthorized")
            return None
        if held and (log := held_supervisor_log(hass, file_id)):
            return log
        cache = _get_cache(hass) or DebuggerCache()
        try:
            logs = await cache.get_or_create(
                (SUPERVISOR_LOG_ID,),
                ttl_s=_get_cache_ttl_s(hass),
                create_fn=partial(read_supervisor_log, hass),
            )
        except SupervisorLogError as err:
            connection.send_error(msg["id"], "supervisor_log_failed", str(err))
            return None
        return cast(LogSnapshot, logs[file_id])

    base = get_configured_log_path(hass)
    path: Path | None = await hass.async_add_executor_job(
        resolve_log_file_id, base, file_id
    )
    if path is None:
        connection.send_error(
            msg["id"],
            "file_not_allowed",
            "Requested file_id is not available",
        )
    return path


def _get_traffic_collector(hass: HomeAssistant) -> TrafficCollector | None:
    """Return the active :class:`~TrafficCollector` instance if available."""
    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        return None

    debugger_data = domain_data.get(RAMSES_DEBUGGER_DOMAIN)
    if not isinstance(debugger_data, dict):
        return None

    collector = debugger_data.get("traffic_collector")
    if not isinstance(collector, TrafficCollector):
        return None

    return collector


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/traffic/get_stats",
        probatio.Optional("traffic_source", default="live"): probatio.In(
            ["live", "packet_log", "ha_log"]
        ),
        probatio.Optional("device_id"): str,
        probatio.Optional("src"): str,
        probatio.Optional("dst"): str,
        probatio.Optional("code"): str,
        probatio.Optional("verb"): str,
        probatio.Optional("limit", default=200): probatio.All(
            int, probatio.Range(min=0, max=5000)
        ),
    }
)
@websocket_api.async_response
async def ws_traffic_get_stats(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return traffic statistics for live or log-backed sources."""
    collector = _get_traffic_collector(hass)
    if collector is None:
        connection.send_error(
            msg["id"],
            "collector_not_ready",
            "Traffic collector is not available (is the feature enabled?)",
        )
        return

    traffic_source = msg.get("traffic_source", "live")
    limit = msg.get("limit", 200)
    device_id = msg.get("device_id")

    if traffic_source == "live":
        stats = collector.get_stats(
            device_id=msg.get("device_id"),
            src=msg.get("src"),
            dst=msg.get("dst"),
            code=msg.get("code"),
            verb=msg.get("verb"),
            limit=limit,
        )
        connection.send_result(msg["id"], _inject_version(hass, stats))
        return

    if traffic_source == "packet_log":
        sources = ["packet_log"]
    elif traffic_source == "ha_log":
        sources = ["ha_log"]
    else:
        sources = ["traffic_buffer"]

    # For log sources, `limit` is the number of flows to return, not how many
    # messages we should scan to build the stats.
    message_limit = 20_000

    cache = _get_cache(hass)
    backing_path: Path | None = None
    if traffic_source == "packet_log":
        backing_path = get_configured_packet_log_path(hass)
    elif traffic_source == "ha_log":
        backing_path = get_configured_log_path(hass)
    state = _file_state(backing_path) if isinstance(backing_path, Path) else None

    async def _build_stats() -> dict[str, Any]:
        messages = await get_messages_from_sources(
            hass,
            sources,
            src=msg.get("src"),
            dst=msg.get("dst"),
            verb=msg.get("verb"),
            code=msg.get("code"),
            limit=message_limit,
            dedupe=True,
        )

        by_code: Counter[str] = Counter()
        by_verb: Counter[str] = Counter()
        flows: dict[tuple[str, str], dict[str, Any]] = {}
        started_at: str | None = None
        total_count = 0

        for m in messages:
            src_ = m.get("src")
            dst_ = m.get("dst")
            if not isinstance(src_, str) or not isinstance(dst_, str):
                continue

            if (
                isinstance(device_id, str)
                and device_id
                and device_id not in (src_, dst_)
            ):
                continue

            total_count += 1

            dtm = m.get("dtm")
            if isinstance(dtm, str) and dtm:
                started_at = dtm if started_at is None else min(started_at, dtm)

            code_ = m.get("code")
            if isinstance(code_, str) and code_:
                by_code[code_] += 1

            verb_ = m.get("verb")
            if isinstance(verb_, str) and verb_:
                by_verb[verb_] += 1

            key = (src_, dst_)
            flow = flows.get(key)
            if flow is None:
                flow = {
                    "src": src_,
                    "dst": dst_,
                    "count_total": 0,
                    "last_seen": None,
                    "verbs": Counter(),
                    "codes": Counter(),
                }
                flows[key] = flow

            flow["count_total"] += 1

            if isinstance(dtm, str) and dtm:
                last_seen = flow.get("last_seen")
                if not isinstance(last_seen, str) or dtm > last_seen:
                    flow["last_seen"] = dtm

            if isinstance(verb_, str) and verb_:
                flow["verbs"][verb_] += 1
            if isinstance(code_, str) and code_:
                flow["codes"][code_] += 1

        flow_list = list(flows.values())
        flow_list.sort(key=lambda f: int(f.get("count_total", 0)), reverse=True)

        return {
            "started_at": started_at or "",
            "total_count": total_count,
            "by_code": dict(by_code),
            "by_verb": dict(by_verb),
            "flows": [
                {
                    "src": f.get("src", ""),
                    "dst": f.get("dst", ""),
                    "count_total": f.get("count_total", 0),
                    "last_seen": f.get("last_seen"),
                    "verbs": dict(f.get("verbs", {})),
                    "codes": dict(f.get("codes", {})),
                }
                for f in flow_list[: max(0, int(limit))]
            ],
        }

    cache_key = (
        "traffic_get_stats",
        traffic_source,
        str(backing_path) if backing_path else None,
        state,
        freeze_for_key(
            {
                "device_id": device_id,
                "src": msg.get("src"),
                "dst": msg.get("dst"),
                "verb": msg.get("verb"),
                "code": msg.get("code"),
                "limit": int(limit),
                "message_limit": int(message_limit),
            }
        ),
    )

    if cache is not None and state is not None:
        ttl_s = _get_cache_ttl_s(hass)
        stats = await cache.get_or_create(
            cache_key,
            ttl_s=ttl_s,
            create_fn=_build_stats,
        )
    else:
        stats = await _build_stats()

    connection.send_result(msg["id"], _inject_version(hass, stats))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/traffic/reset_stats",
    }
)
@websocket_api.async_response
async def ws_traffic_reset_stats(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    collector = _get_traffic_collector(hass)
    if collector is None:
        connection.send_error(
            msg["id"],
            "collector_not_ready",
            "Traffic collector is not available (is the feature enabled?)",
        )
        return

    collector.reset()
    connection.send_result(msg["id"], _inject_version(hass, {"success": True}))


@websocket_api.websocket_command(
    {
        probatio.Required(
            "type"
        ): "ramses_extras/ramses_debugger/traffic/subscribe_stats",
        probatio.Optional("device_id"): str,
        probatio.Optional("src"): str,
        probatio.Optional("dst"): str,
        probatio.Optional("code"): str,
        probatio.Optional("verb"): str,
        probatio.Optional("limit", default=200): probatio.All(
            int, probatio.Range(min=0, max=5000)
        ),
        probatio.Optional("throttle_ms", default=1000): probatio.All(
            int,
            probatio.Range(min=0, max=30000),
        ),
    }
)
@websocket_api.async_response
async def ws_traffic_subscribe_stats(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    collector = _get_traffic_collector(hass)
    if collector is None:
        connection.send_error(
            msg["id"],
            "collector_not_ready",
            "Traffic collector is not available (is the feature enabled?)",
        )
        return

    device_id = msg.get("device_id")
    src = msg.get("src")
    dst = msg.get("dst")
    code = msg.get("code")
    verb = msg.get("verb")
    limit = msg.get("limit", 200)
    throttle_ms = msg.get("throttle_ms", 1000)

    throttle_s = max(0.0, float(throttle_ms) / 1000.0)
    last_sent: float = 0.0

    def _send_snapshot() -> None:
        snapshot = collector.get_stats(
            device_id=device_id,
            src=src,
            dst=dst,
            code=code,
            verb=verb,
            limit=limit,
        )
        connection.send_message(websocket_api.event_message(msg["id"], snapshot))

    def _on_message(payload: dict[str, Any]) -> None:
        nonlocal last_sent

        ev_src = payload.get("src")
        ev_dst = payload.get("dst")
        if device_id and device_id not in (ev_src, ev_dst):
            return

        if src and ev_src != src:
            return
        if dst and ev_dst != dst:
            return

        ev_code = payload.get("code")
        if code and ev_code != code:
            return

        ev_verb = payload.get("verb")
        if verb and ev_verb != verb:
            return

        if throttle_s == 0:
            _send_snapshot()
            return

        loop = getattr(hass, "loop", None)
        now = loop.time() if loop is not None else 0.0
        if now - last_sent < throttle_s:
            return

        last_sent = now
        _send_snapshot()

    unsub = collector.subscribe(_on_message)

    if not hasattr(connection, "subscriptions"):
        connection.subscriptions = {}
    connection.subscriptions[msg["id"]] = unsub

    connection.send_result(msg["id"], _inject_version(hass, {"success": True}))
    _send_snapshot()


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/log/list_files",
    }
)
@websocket_api.async_response
async def ws_log_list_files(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    base = get_configured_log_path(hass)
    found = await hass.async_add_executor_job(discover_log_files, base)
    files: list[dict[str, Any]] = [
        {
            "file_id": f.file_id,
            "size": f.size,
            "modified_at": f.modified_at,
        }
        for f in found
    ]
    # Older files can still be there, but only the log file itself gets new lines
    if (
        is_hassio(hass)
        and connection.user.is_admin
        and not any(f.file_id == base.name for f in found)
    ):
        files.insert(
            0, {"file_id": SUPERVISOR_LOG_ID, "max_lines": SUPERVISOR_LOG_LINES}
        )
    connection.send_result(
        msg["id"],
        _inject_version(hass, {"base": str(base), "files": files}),
    )


@websocket_api.websocket_command(
    {
        probatio.Required(
            "type"
        ): "ramses_extras/ramses_debugger/packet_log/list_files",
    }
)
@websocket_api.async_response
async def ws_packet_log_list_files(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    base = get_configured_packet_log_path(hass)
    if base is None:
        result = _inject_version(hass, {"base": None, "files": []})
        connection.send_result(msg["id"], result)
        return

    files = await hass.async_add_executor_job(discover_log_files, base)
    connection.send_result(
        msg["id"],
        _inject_version(
            hass,
            {
                "base": str(base),
                "files": [
                    {
                        "file_id": f.file_id,
                        "size": f.size,
                        "modified_at": f.modified_at,
                    }
                    for f in files
                ],
            },
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required(
            "type"
        ): "ramses_extras/ramses_debugger/packet_log/get_messages",
        probatio.Required("file_id"): str,
        probatio.Optional("src"): str,
        probatio.Optional("dst"): str,
        probatio.Optional("verb"): str,
        probatio.Optional("code"): str,
        probatio.Optional("since"): str,
        probatio.Optional("until"): str,
        probatio.Optional("limit", default=200): probatio.All(
            int, probatio.Range(min=0, max=5000)
        ),
        probatio.Optional("decode", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_packet_log_get_messages(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    file_id = msg.get("file_id")
    if not isinstance(file_id, str) or not file_id:
        connection.send_error(msg["id"], "invalid_file_id", "Missing file_id")
        return

    base = get_configured_packet_log_path(hass)
    if base is None:
        connection.send_error(
            msg["id"], "packet_log_not_configured", "No packet log configured"
        )
        return

    path = await hass.async_add_executor_job(resolve_log_file_id, base, file_id)
    if path is None:
        connection.send_error(
            msg["id"],
            "file_not_allowed",
            "Requested file_id is not available",
        )
        return

    from .messages_provider import PacketLogParser

    cache = _get_cache(hass)
    state = _file_state(path)
    decode = bool(msg.get("decode"))

    async def _load_result() -> dict[str, Any]:
        messages = await PacketLogParser.get_messages(
            hass,
            log_path=path,
            src=msg.get("src"),
            dst=msg.get("dst"),
            verb=msg.get("verb"),
            code=msg.get("code"),
            since=msg.get("since"),
            until=msg.get("until"),
            limit=msg.get("limit", 200),
        )

        message_dicts = [m.__dict__ for m in messages]
        if decode:
            from .messages_provider import decode_message_with_ramses_rf

            for message in message_dicts:
                decoded = decode_message_with_ramses_rf(message)
                if decoded is not None:
                    message["decoded"] = decoded

        return {"file_id": path.name, "messages": message_dicts}

    cache_key = (
        "packet_log_get_messages",
        str(path),
        state,
        freeze_for_key(
            {
                "src": msg.get("src"),
                "dst": msg.get("dst"),
                "verb": msg.get("verb"),
                "code": msg.get("code"),
                "since": msg.get("since"),
                "until": msg.get("until"),
                "limit": int(msg.get("limit", 200)),
                "decode": decode,
            }
        ),
    )

    if cache is not None and state is not None:
        ttl_s = _get_cache_ttl_s(hass)
        result = await cache.get_or_create(
            cache_key,
            ttl_s=ttl_s,
            create_fn=_load_result,
        )
    else:
        result = await _load_result()

    connection.send_result(msg["id"], _inject_version(hass, result))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/log/prepare_download",
        probatio.Required("source"): probatio.In(["ha_log", "packet_log"]),
        probatio.Optional("window_minutes", default=120): probatio.All(
            int, probatio.Range(min=5, max=7 * 24 * 60)
        ),
        probatio.Optional("max_chars", default=4_000_000): probatio.All(
            int, probatio.Range(min=10_000, max=8_000_000)
        ),
        probatio.Optional("scrub_secrets", default=True): bool,
    }
)
@websocket_api.async_response
async def ws_log_prepare_download(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Prepare a windowed raw log extract for browser download."""
    source = msg.get("source")
    window_minutes = int(msg.get("window_minutes", 120))
    max_chars = int(msg.get("max_chars", 4_000_000))
    scrub_secrets = bool(msg.get("scrub_secrets", True))

    if source == "packet_log":
        base = get_configured_packet_log_path(hass)
        if base is None:
            connection.send_error(
                msg["id"], "packet_log_not_configured", "No packet log configured"
            )
            return
    else:
        base = get_configured_log_path(hass)

    files = await hass.async_add_executor_job(discover_log_files, base)
    if not files:
        connection.send_error(
            msg["id"], "log_not_found", f"No log file found at {base}"
        )
        return

    now = datetime.now().astimezone()
    since = now - timedelta(minutes=window_minutes)
    paths = [file.path for file in files]
    extract = await hass.async_add_executor_job(
        partial(
            extract_windowed_log,
            paths,
            since=since,
            max_chars=max_chars,
            scrub_secrets=scrub_secrets,
        )
    )

    source_name = "ramses-packet" if source == "packet_log" else "home-assistant"
    if source == "packet_log":
        source_title = "Ramses packet log"
    else:
        source_title = "Home Assistant log"
    if window_minutes % 60 == 0:
        window_label = f"{window_minutes // 60}h"
    else:
        window_label = f"{window_minutes}m"
    stamp = now.strftime("%Y%m%dT%H%M%S")
    filename = f"{source_name}-last-{window_label}-{stamp}.log"

    used_files = ", ".join(extract["files"]) or "none"
    truncated = "yes" if extract["truncated"] else "no"
    scrubbed = "yes" if scrub_secrets else "no"
    header = (
        "# Ramses Extras debug log extract\n"
        f"# source: {source_title}\n"
        f"# window: last {window_minutes} minutes\n"
        f"# since: {since.isoformat(timespec='seconds')}\n"
        f"# created: {now.isoformat(timespec='seconds')}\n"
        f"# files: {used_files}\n"
        f"# truncated: {truncated}\n"
        f"# body character cap: {max_chars}\n"
        f"# obvious secrets redacted: {scrubbed}\n"
        "# privacy: review before sharing; device IDs and entity names may remain\n"
        "\n"
    )

    connection.send_result(
        msg["id"],
        _inject_version(
            hass,
            {
                **extract,
                "source": source,
                "window_minutes": window_minutes,
                "scrub_secrets": scrub_secrets,
                "max_chars": max_chars,
                "since": since.isoformat(timespec="seconds"),
                "created_at": now.isoformat(timespec="seconds"),
                "filename": filename,
                "content_type": "text/plain;charset=utf-8",
                "text": header + extract["text"],
            },
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/log/get_tail",
        probatio.Required("file_id"): str,
        probatio.Optional("max_lines", default=200): probatio.All(
            int,
            probatio.Range(min=0, max=10_000),
        ),
        probatio.Optional("offset_lines", default=0): probatio.All(
            int,
            probatio.Range(min=0, max=100_000),
        ),
        probatio.Optional("max_chars", default=200_000): probatio.All(
            int,
            probatio.Range(min=0, max=2_000_000),
        ),
        # Move over the lines that were read last, do not read new ones
        probatio.Optional("held", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_log_get_tail(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    path = await _resolve_log(hass, connection, msg, held=msg.get("held", False))
    if path is None:
        return

    max_lines = msg.get("max_lines", 200)
    offset_lines = msg.get("offset_lines", 0)
    max_chars = msg.get("max_chars", 200_000)

    cache = _get_cache(hass)
    state = _file_state(path)

    async def _read_tail() -> str:
        if offset_lines:
            text = cast(
                str,
                await hass.async_add_executor_job(
                    partial(
                        tail_text,
                        path,
                        max_lines=max_lines + offset_lines,
                        max_chars=max_chars,
                    )
                ),
            )
            lines = text.splitlines(keepends=True)
            if offset_lines >= len(lines):
                return ""
            return "".join(lines[:-offset_lines])

        return cast(
            str,
            await hass.async_add_executor_job(
                partial(tail_text, path, max_lines=max_lines, max_chars=max_chars)
            ),
        )

    cache_key = (
        "log_get_tail",
        str(path),
        state,
        freeze_for_key(
            {
                "max_lines": int(max_lines),
                "offset_lines": int(offset_lines),
                "max_chars": int(max_chars),
            }
        ),
    )

    if cache is not None and state is not None:
        ttl_s = _get_cache_ttl_s(hass)
        text = await cache.get_or_create(cache_key, ttl_s=ttl_s, create_fn=_read_tail)
    else:
        text = await _read_tail()

    # Calculate line numbers for the tail
    def _count_lines() -> int:
        if isinstance(path, LogSnapshot):
            return path.last_line
        return sum(1 for _ in path.open("r", encoding="utf-8", errors="replace"))

    lines = text.splitlines()
    total_lines = await hass.async_add_executor_job(_count_lines)
    # Account for offset: if offset is 50, we show lines ending 50 before EOF
    end_line = total_lines - offset_lines
    start_line = max(1, end_line - len(lines) + 1)

    connection.send_result(
        msg["id"],
        _inject_version(
            hass,
            {
                "file_id": path.name if hasattr(path, "name") else str(path),
                "text": text,
                "start_line": start_line,
                "end_line": end_line,
            },
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required(
            "type"
        ): "ramses_extras/ramses_debugger/messages/get_messages",
        probatio.Optional(
            "sources",
            default=["traffic_buffer", "packet_log", "ha_log"],
        ): [str],
        probatio.Optional("src"): str,
        probatio.Optional("dst"): str,
        probatio.Optional("verb"): str,
        probatio.Optional("code"): str,
        probatio.Optional("since"): str,
        probatio.Optional("until"): str,
        probatio.Optional("limit", default=200): probatio.All(
            int, probatio.Range(min=0, max=5000)
        ),
        probatio.Optional("dedupe", default=True): bool,
        probatio.Optional("decode", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_messages_get_messages(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    sources = msg.get("sources", ["traffic_buffer", "packet_log", "ha_log"])
    src = msg.get("src")
    dst = msg.get("dst")
    verb = msg.get("verb")
    code = msg.get("code")
    since = msg.get("since")
    until = msg.get("until")
    limit = msg.get("limit", 200)
    dedupe = msg.get("dedupe", True)
    decode = bool(msg.get("decode", False))

    try:
        messages = await get_messages_from_sources(
            hass,
            sources,
            src=src,
            dst=dst,
            verb=verb,
            code=code,
            since=since,
            until=until,
            limit=limit,
            dedupe=dedupe,
        )

        if decode:
            from .messages_provider import decode_message_with_ramses_rf

            for m in messages:
                # If the traffic buffer already has a decoded payload
                # from ramses_rf, use it directly instead of re-decoding.
                if m.get("decoded_payload") is not None:
                    m["decoded"] = {
                        "payload": m["decoded_payload"],
                    }
                    continue
                decoded = decode_message_with_ramses_rf(m)
                if decoded is not None:
                    m["decoded"] = decoded

        connection.send_result(msg["id"], _inject_version(hass, {"messages": messages}))
    except Exception as exc:
        _LOGGER.warning("Error in messages/get_messages: %s", exc)
        connection.send_error(msg["id"], "error", str(exc))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/log/search",
        probatio.Required("file_id"): str,
        probatio.Required("query"): str,
        probatio.Optional("before", default=3): probatio.All(
            int, probatio.Range(min=0, max=200)
        ),
        probatio.Optional("after", default=3): probatio.All(
            int, probatio.Range(min=0, max=200)
        ),
        probatio.Optional("max_matches", default=200): probatio.All(
            int,
            probatio.Range(min=0, max=5000),
        ),
        probatio.Optional("max_chars", default=400_000): probatio.All(
            int,
            probatio.Range(min=0, max=2_000_000),
        ),
        probatio.Optional("case_sensitive", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_log_search(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    path = await _resolve_log(hass, connection, msg)
    if path is None:
        return

    query = msg.get("query")
    if not isinstance(query, str) or not query:
        connection.send_error(msg["id"], "invalid_query", "Missing query")
        return

    before = msg.get("before", 3)
    after = msg.get("after", 3)
    max_matches = msg.get("max_matches", 200)
    max_chars = msg.get("max_chars", 400_000)
    case_sensitive = bool(msg.get("case_sensitive", False))

    cache = _get_cache(hass)
    state = _file_state(path)

    async def _do_search() -> dict[str, Any]:
        return cast(
            dict[str, Any],
            await hass.async_add_executor_job(
                partial(
                    search_with_context,
                    path,
                    query=query,
                    before=before,
                    after=after,
                    max_matches=max_matches,
                    max_chars=max_chars,
                    case_sensitive=case_sensitive,
                )
            ),
        )

    cache_key = (
        "log_search",
        str(path),
        state,
        freeze_for_key(
            {
                "query": query,
                "before": int(before),
                "after": int(after),
                "max_matches": int(max_matches),
                "max_chars": int(max_chars),
                "case_sensitive": bool(case_sensitive),
            }
        ),
    )

    if cache is not None and state is not None:
        ttl_s = _get_cache_ttl_s(hass)
        result = await cache.get_or_create(cache_key, ttl_s=ttl_s, create_fn=_do_search)
    else:
        result = await _do_search()

    connection.send_result(
        msg["id"],
        _inject_version(
            hass,
            {
                "file_id": path.name if hasattr(path, "name") else str(path),
                **result,
            },
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/log/get_lines",
        probatio.Required("file_id"): str,
        probatio.Required("start_line"): probatio.All(int, probatio.Range(min=1)),
        probatio.Required("end_line"): probatio.All(int, probatio.Range(min=1)),
    }
)
@websocket_api.async_response
async def ws_log_get_lines(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Fetch specific line range from a log file."""
    # These belong to a search result, so to the lines that were searched
    path = await _resolve_log(hass, connection, msg, held=True)
    if path is None:
        return

    start_line = msg.get("start_line")
    end_line = msg.get("end_line")

    if not isinstance(start_line, int) or not isinstance(end_line, int):
        connection.send_error(msg["id"], "invalid_line_range", "Invalid line numbers")
        return

    if start_line > end_line:
        connection.send_error(
            msg["id"], "invalid_line_range", "start_line must be <= end_line"
        )
        return

    try:
        lines = await hass.async_add_executor_job(
            read_file_lines, path, start_line, end_line
        )
        connection.send_result(msg["id"], _inject_version(hass, {"lines": lines}))
    except Exception as exc:
        _LOGGER.warning("Error in log/get_lines: %s", exc)
        connection.send_error(msg["id"], "error", str(exc))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/cache/get_stats",
    }
)
@websocket_api.async_response
async def ws_cache_get_stats(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    cache = _get_cache(hass)
    if cache is None:
        connection.send_result(
            msg["id"],
            _inject_version(
                hass,
                {
                    "available": False,
                    "stats": None,
                },
            ),
        )
        return

    connection.send_result(
        msg["id"],
        _inject_version(
            hass,
            {
                "available": True,
                "stats": cache.stats(),
            },
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/cache/clear",
    }
)
@websocket_api.async_response
async def ws_cache_clear(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    cache = _get_cache(hass)
    if cache is None:
        result = _inject_version(hass, {"available": False, "cleared": False})
        connection.send_result(msg["id"], result)
        return

    cache.clear()
    result = _inject_version(hass, {"available": True, "cleared": True})
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/config/export",
        probatio.Optional("include_sensitive", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_config_export(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Export the full structured canonical config as YAML.

    Returns the effective persisted configuration with runtime-only
    fields and sensitive values redacted by default.
    """
    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        connection.send_error(
            msg["id"], "integration_not_loaded", "Ramses Extras not loaded"
        )
        return

    entry = domain_data.get("config_entry")
    if not entry:
        connection.send_error(
            msg["id"], "no_config_entry", "No configuration entry found"
        )
        return

    options = getattr(entry, "options", {}) if entry else {}
    if not options:
        connection.send_result(
            msg["id"],
            _inject_version(
                hass,
                {
                    "yaml": "",
                    "empty": True,
                },
            ),
        )
        return

    try:
        # Export with redaction unless explicitly requested otherwise
        include_sensitive = msg.get("include_sensitive", False)
        if include_sensitive:
            # Export without redacting sensitive values
            from ...framework.helpers.config.migration import (
                migrate_to_canonical_config,
            )

            yaml_content = export_config_to_yaml(
                migrate_to_canonical_config(options),
                sensitive_keys=set(),  # Don't redact sensitive keys
                runtime_only_keys={  # Still redact runtime-only
                    "binding_health_cache",
                    "cache",
                    "discovery_hints",
                    "health_cache",
                    "last_seen",
                    "last_seen_at",
                    "runtime_state",
                    "suggestions",
                    "transport_snapshot",
                    "ui_state",
                },
            )
        else:
            yaml_content = export_config_to_yaml(options)

        connection.send_result(
            msg["id"],
            _inject_version(
                hass,
                {
                    "yaml": yaml_content,
                    "empty": not yaml_content.strip(),
                },
            ),
        )
    except Exception as e:
        _LOGGER.exception("Failed to export config")
        connection.send_error(
            msg["id"], "export_failed", f"Failed to export config: {e}"
        )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/config/diagnostics",
    }
)
@websocket_api.async_response
async def ws_config_diagnostics(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return diagnostics comparing discovered vs explicit config.

    Shows discovered devices from ramses_cc vs explicitly configured
    devices in ramses_extras, highlighting mismatches.
    """
    from ...framework.helpers.config.migration import migrate_to_canonical_config
    from ...framework.helpers.config.model import get_fan_ids, get_feature_section

    # Feature IDs used locally
    feature_remote_binding = "remote_binding"
    feature_sensor_control = "sensor_control"
    feature_zones = "zones"

    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        connection.send_error(
            msg["id"], "integration_not_loaded", "Ramses Extras not loaded"
        )
        return

    # Get discovered devices
    discovered_devices = domain_data.get("devices", [])
    discovered_fan_ids: set[str] = set()
    discovered_rem_ids: set[str] = set()

    for device in discovered_devices:
        if isinstance(device, dict):
            device_id = device.get("device_id")
            device_type = device.get("type", "").upper()
        else:
            device_id = getattr(device, "device_id", None)
            device_type = getattr(device, "_SLUG", None) or getattr(device, "type", "")
            if device_type is not None:
                device_type = str(device_type).upper()

        if device_id:
            normalized_id = str(device_id).replace("_", ":")
            if "FAN" in device_type or "VENTILATOR" in device_type:
                discovered_fan_ids.add(normalized_id)
            elif "REM" in device_type or "REMOTE" in device_type:
                discovered_rem_ids.add(normalized_id)

    # Get explicitly configured devices from config
    entry = domain_data.get("config_entry")
    configured_fan_ids: set[str] = set()
    configured_rem_ids: set[str] = set()
    configured_zone_fans: set[str] = set()

    if entry:
        raw_config: dict[str, Any] = {}
        if getattr(entry, "data", None):
            raw_config.update(dict(entry.data))
        if getattr(entry, "options", None):
            raw_config.update(dict(entry.options))

        canonical_config = migrate_to_canonical_config(raw_config)

        # Get sensor_control configured devices
        sensor_section = get_feature_section(canonical_config, feature_sensor_control)
        configured_fan_ids.update(get_fan_ids(sensor_section))

        # Get remote_binding configured devices
        binding_section = get_feature_section(canonical_config, feature_remote_binding)
        configured_fan_ids.update(get_fan_ids(binding_section))
        # Extract REM IDs from bindings
        for fan_id in get_fan_ids(binding_section):
            fan_section = binding_section.get("FANs", {}).get(fan_id, {})
            rems = fan_section.get("REMs", [])
            for rem in rems:
                rem_id = rem.get("rem_id") or rem.get("remote_id")
                if rem_id:
                    configured_rem_ids.add(str(rem_id).replace("_", ":"))

        # Get zones configured devices
        zones_section = get_feature_section(canonical_config, feature_zones)
        zone_fan_ids = get_fan_ids(zones_section)
        configured_fan_ids.update(zone_fan_ids)
        configured_zone_fans.update(zone_fan_ids)

    # Calculate differences
    discovered_not_configured_fans = discovered_fan_ids - configured_fan_ids
    configured_not_discovered_fans = configured_fan_ids - discovered_fan_ids
    discovered_not_configured_rems = discovered_rem_ids - configured_rem_ids
    configured_not_discovered_rems = configured_rem_ids - discovered_rem_ids

    connection.send_result(
        msg["id"],
        _inject_version(
            hass,
            {
                "discovered": {
                    "fans": sorted(discovered_fan_ids),
                    "rems": sorted(discovered_rem_ids),
                    "total": len(discovered_fan_ids) + len(discovered_rem_ids),
                },
                "configured": {
                    "fans": sorted(configured_fan_ids),
                    "rems": sorted(configured_rem_ids),
                    "zone_fans": sorted(configured_zone_fans),
                    "total": len(configured_fan_ids) + len(configured_rem_ids),
                },
                "mismatches": {
                    "discovered_not_configured": {
                        "fans": sorted(discovered_not_configured_fans),
                        "rems": sorted(discovered_not_configured_rems),
                        "description": "Discovered devices not in ramses_extras config",
                    },
                    "configured_not_discovered": {
                        "fans": sorted(configured_not_discovered_fans),
                        "rems": sorted(configured_not_discovered_rems),
                        "description": (
                            "Configured devices not found in ramses_cc discovery"
                        ),
                    },
                },
                "summary": {
                    "all_fans_configured": len(discovered_not_configured_fans) == 0,
                    "all_rems_configured": len(discovered_not_configured_rems) == 0,
                    "orphan_config_count": len(configured_not_discovered_fans)
                    + len(configured_not_discovered_rems),
                },
            },
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/ramses_debugger/config/import",
        probatio.Required("yaml_content"): str,
        probatio.Optional("dry_run", default=True): bool,
    }
)
@websocket_api.async_response
async def ws_config_import(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Import full ramses_extras configuration from YAML.

    Validates the YAML and optionally applies the configuration.
    By default runs in dry-run mode for safety.
    """
    from ...framework.helpers.config.import_full import (
        parse_full_config_yaml,
        validate_full_config_import,
    )
    from ...framework.helpers.config.migration import migrate_to_canonical_config

    yaml_content = msg.get("yaml_content", "")
    dry_run = msg.get("dry_run", True)

    # Parse and validate
    try:
        imported_config = parse_full_config_yaml(yaml_content)
    except ValueError as e:
        connection.send_error(msg["id"], "invalid_yaml", str(e))
        return

    # Validate the import
    validation_errors = validate_full_config_import(imported_config, hass)

    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        connection.send_error(
            msg["id"], "integration_not_loaded", "Ramses Extras not loaded"
        )
        return

    entry = domain_data.get("config_entry")
    if not entry:
        connection.send_error(
            msg["id"], "no_config_entry", "No configuration entry found"
        )
        return

    # Get current config
    raw_config: dict[str, Any] = {}
    if getattr(entry, "data", None):
        raw_config.update(dict(entry.data))
    if getattr(entry, "options", None):
        raw_config.update(dict(entry.options))

    canonical_config = migrate_to_canonical_config(raw_config)

    # Always replace entire config with imported
    # Calculate what would change
    changes_summary = _calculate_config_changes(canonical_config, imported_config)

    if dry_run:
        connection.send_result(
            msg["id"],
            _inject_version(
                hass,
                {
                    "dry_run": True,
                    "valid": len(validation_errors) == 0,
                    "validation_errors": validation_errors,
                    "changes": changes_summary,
                    "config_preview": imported_config,
                },
            ),
        )
        return

    # Apply the configuration
    try:
        # Update config entry options with imported config
        hass.config_entries.async_update_entry(entry, options=imported_config)

        connection.send_result(
            msg["id"],
            _inject_version(
                hass,
                {
                    "dry_run": False,
                    "applied": True,
                    "valid": len(validation_errors) == 0,
                    "validation_warnings": validation_errors,
                    "changes": changes_summary,
                },
            ),
        )
    except Exception as e:
        _LOGGER.exception("Failed to apply config import")
        connection.send_error(
            msg["id"], "apply_failed", f"Failed to apply configuration: {e}"
        )


def _calculate_config_changes(
    old_config: dict[str, Any], new_config: dict[str, Any]
) -> dict[str, Any]:
    """Calculate summary of changes between old and new config."""
    old_features = old_config.get("ramses_extras", {}).get("features", {})
    new_features = new_config.get("ramses_extras", {}).get("features", {})

    added_features = [f for f in new_features if f not in old_features]
    removed_features = [f for f in old_features if f not in new_features]
    modified_features = [
        f
        for f in new_features
        if f in old_features and old_features[f] != new_features[f]
    ]

    return {
        "added_features": added_features,
        "removed_features": removed_features,
        "modified_features": modified_features,
        "total_features_after": len(new_features),
    }
