"""Unit tests for ramses_debugger log backend + websocket commands."""

from __future__ import annotations

import gzip
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest
from homeassistant.exceptions import Unauthorized

from custom_components.ramses_extras.const import DOMAIN
from custom_components.ramses_extras.features.ramses_debugger import websocket_commands
from custom_components.ramses_extras.features.ramses_debugger.log_backend import (
    discover_log_files,
    extract_windowed_log,
)
from custom_components.ramses_extras.features.ramses_debugger.messages_provider import (
    NormalizedMessage,
)

ws_log_list_files = websocket_commands.ws_log_list_files.__wrapped__
ws_log_get_tail = websocket_commands.ws_log_get_tail.__wrapped__
ws_log_search = websocket_commands.ws_log_search.__wrapped__
ws_packet_log_list_files = websocket_commands.ws_packet_log_list_files.__wrapped__
ws_packet_log_get_messages = websocket_commands.ws_packet_log_get_messages.__wrapped__
ws_log_prepare_download = (
    websocket_commands.ws_log_prepare_download.__wrapped__.__wrapped__
)


class _FakeConnection:
    def __init__(self) -> None:
        self.errors: list[tuple[int, str, str]] = []
        self.results: list[tuple[int, dict[str, Any]]] = []

    def send_error(self, msg_id: int, code: str, message: str) -> None:
        self.errors.append((msg_id, code, message))

    def send_result(self, msg_id: int, payload: dict[str, Any]) -> None:
        self.results.append((msg_id, payload))


def _setup_config_entry(
    hass, *, log_path: Path | None = None, packet_log_path: Path | None = None
) -> None:
    options: dict[str, Any] = {}
    if log_path is not None:
        options["ramses_debugger_log_path"] = str(log_path)
    if packet_log_path is not None:
        options["ramses_debugger_packet_log_path"] = str(packet_log_path)

    hass.data.setdefault(DOMAIN, {})["config_entry"] = MagicMock(options=options)


def test_extract_windowed_log_includes_continuations_and_scrubs(
    tmp_path: Path,
) -> None:
    """Extract only the window, keep tracebacks and redact obvious secrets."""
    log = tmp_path / "home-assistant.log"
    log.write_text(
        "2026-01-20 08:59:00.000 INFO old\n"
        "2026-01-20 09:00:00.000 ERROR boom\n"
        "Traceback line\n"
        "  detail token=abc123\n"
        '2026-01-20 09:15:00.000 ERROR {"token": "def456", '
        '"client_secret": "ghi789"}\n'
        "2026-01-20 09:16:00.000 ERROR Authorization: Bearer jkl012==\n"
        '2026-01-20 09:17:00.000 ERROR {"authorization": "Bearer json345"}\n'
        "2026-01-20 09:30:00.000 WARNING done\n",
        encoding="utf-8",
    )

    result = extract_windowed_log(
        [log],
        since=datetime(2026, 1, 20, 9, 0),
        max_chars=10_000,
    )

    assert "INFO old" not in result["text"]
    assert "ERROR boom\nTraceback line\n  detail" in result["text"]
    for secret in ("abc123", "def456", "ghi789", "jkl012", "json345"):
        assert secret not in result["text"]
    assert "token=<redacted>" in result["text"]
    assert "Authorization: <redacted>" in result["text"]
    assert '"authorization": "<redacted>"' in result["text"]
    assert "<redacted> <redacted>" not in result["text"]
    assert '"token": "<redacted>"' in result["text"]
    assert '"client_secret": "<redacted>"' in result["text"]
    assert result["line_count"] == 7
    assert result["truncated"] is False
    assert result["files"] == ["home-assistant.log"]


def test_extract_windowed_log_compares_offset_timestamps_correctly(
    tmp_path: Path,
) -> None:
    """Interpret ISO offsets and Z timestamps in the log line's own timezone."""
    log = tmp_path / "packet_log.log"
    log.write_text(
        "2026-01-20T10:29:59+01:00 INFO before window\n"
        "2026-01-20T10:30:00+01:00 INFO window start\n"
        "2026-01-20T09:45:00Z INFO zulu\n",
        encoding="utf-8",
    )

    result = extract_windowed_log(
        [log],
        since=datetime(2026, 1, 20, 9, 30, tzinfo=UTC),
        max_chars=10_000,
    )

    assert "before window" not in result["text"]
    assert "window start" in result["text"]
    assert "zulu" in result["text"]
    assert result["line_count"] == 2


def test_discover_log_files_orders_numbered_rotations(tmp_path: Path) -> None:
    """Order numbered rotations by rotation age, not by equal timestamps."""
    base = tmp_path / "packet_log.log"
    rotated_one = tmp_path / "packet_log.log.1"
    rotated_two = tmp_path / "packet_log.log.2.gz"
    for path in (rotated_two, rotated_one, base):
        path.write_text("x\n", encoding="utf-8")
    moment = 1_768_000_000
    for path in (base, rotated_one, rotated_two):
        path.touch()
        os.utime(path, (moment, moment))

    assert [info.file_id for info in discover_log_files(base)] == [
        "packet_log.log",
        "packet_log.log.1",
        "packet_log.log.2.gz",
    ]


def test_extract_windowed_log_spans_rotated_files_and_truncates(
    tmp_path: Path,
) -> None:
    """Use rotated files oldest-to-newest and keep the newest lines on cap."""
    current = tmp_path / "packet_log.log"
    rotated = tmp_path / "packet_log.log.1.gz"
    current.write_text(
        "2026-01-20T10:00:00 I 01:000001 02:000002 --:------ 31DA 003 010203\n",
        encoding="utf-8",
    )
    with gzip.open(rotated, "wt", encoding="utf-8") as rotated_file:
        rotated_file.write(
            "2026-01-20T09:00:00 I 01:000001 02:000002 --:------ "
            "31DA 003 000000\n"
            "2026-01-20T09:45:00 I 01:000001 02:000002 --:------ "
            "31DA 003 010203\n"
        )

    result = extract_windowed_log(
        [current, rotated],
        since=datetime(2026, 1, 20, 9, 30),
        max_chars=10_000,
    )

    assert result["files"] == ["packet_log.log.1.gz", "packet_log.log"]
    assert result["text"].index("09:45:00") < result["text"].index("10:00:00")
    assert "09:00:00" not in result["text"]

    capped = extract_windowed_log(
        [current, rotated],
        since=datetime(2026, 1, 20, 9, 30),
        max_chars=80,
    )

    assert capped["truncated"] is True
    assert "10:00:00" in capped["text"]
    assert "09:45:00" not in capped["text"]


def test_ws_log_prepare_download_schema_limits_the_window() -> None:
    """Reject windows and sizes outside the download contract."""
    schema = websocket_commands.ws_log_prepare_download._ws_schema  # noqa: SLF001
    valid = {
        "id": 1,
        "type": "ramses_extras/ramses_debugger/log/prepare_download",
        "source": "ha_log",
    }

    validated = schema({**valid, "window_minutes": 30})
    assert validated["window_minutes"] == 30
    assert validated["scrub_secrets"] is True

    for extra in (
        {"window_minutes": 4},
        {"window_minutes": 7 * 24 * 60 + 1},
        {"max_chars": 9_999},
        {"max_chars": 8_000_001},
        {"source": "../home-assistant.log"},
    ):
        with pytest.raises(probatio.Invalid):
            schema({**valid, **extra})


def test_ws_log_prepare_download_requires_admin(hass) -> None:
    """Reject raw-log downloads for non-admin users before scanning files."""
    conn = _FakeConnection()
    conn.user = MagicMock(is_admin=False)

    with pytest.raises(Unauthorized):
        websocket_commands.ws_log_prepare_download(
            hass,
            conn,
            {
                "id": 1,
                "type": "ramses_extras/ramses_debugger/log/prepare_download",
                "source": "ha_log",
            },
        )


@pytest.mark.asyncio
async def test_ws_log_prepare_download_ha_log(hass, tmp_path: Path) -> None:
    """Prepare a downloadable windowed extract of the Home Assistant log."""
    base = tmp_path / "home-assistant.log"
    now = datetime.now()
    old_stamp = (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S.%f")
    new_stamp = now.strftime("%Y-%m-%d %H:%M:%S.%f")
    base.write_text(
        f"{old_stamp} INFO old\n{new_stamp} ERROR new token=abc123\n",
        encoding="utf-8",
    )
    _setup_config_entry(hass, log_path=base)
    conn = _FakeConnection()

    await ws_log_prepare_download(
        hass,
        conn,
        {
            "id": 1,
            "type": "ramses_extras/ramses_debugger/log/prepare_download",
            "source": "ha_log",
            "window_minutes": 60,
        },
    )

    assert not conn.errors
    payload = conn.results[-1][1]
    assert payload["filename"].startswith("home-assistant-last-1h-")
    assert payload["content_type"] == "text/plain;charset=utf-8"
    assert payload["line_count"] == 1
    assert "# source: Home Assistant log" in payload["text"]
    assert "INFO old" not in payload["text"]
    assert "ERROR new" in payload["text"]
    assert "abc123" not in payload["text"]


@pytest.mark.asyncio
async def test_ws_log_prepare_download_can_skip_secret_scrubbing(
    hass, tmp_path: Path
) -> None:
    """Let the user choose an unredacted extract for private debugging."""
    base = tmp_path / "home-assistant.log"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
    base.write_text(f"{stamp} ERROR token=abc123\n", encoding="utf-8")
    _setup_config_entry(hass, log_path=base)
    conn = _FakeConnection()

    await ws_log_prepare_download(
        hass,
        conn,
        {
            "id": 1,
            "type": "ramses_extras/ramses_debugger/log/prepare_download",
            "source": "ha_log",
            "window_minutes": 60,
            "scrub_secrets": False,
        },
    )

    assert not conn.errors
    payload = conn.results[-1][1]
    assert payload["scrub_secrets"] is False
    assert "# obvious secrets redacted: no" in payload["text"]
    assert "token=abc123" in payload["text"]


@pytest.mark.asyncio
async def test_ws_log_prepare_download_packet_log_not_configured(hass) -> None:
    """Return a clear error when there is no packet log to download."""
    conn = _FakeConnection()

    await ws_log_prepare_download(
        hass,
        conn,
        {
            "id": 1,
            "type": "ramses_extras/ramses_debugger/log/prepare_download",
            "source": "packet_log",
            "window_minutes": 60,
        },
    )

    assert conn.errors
    assert conn.errors[-1][1] == "packet_log_not_configured"


@pytest.mark.asyncio
async def test_ws_log_list_tail_and_search(hass, tmp_path: Path) -> None:
    base = tmp_path / "home-assistant.log"
    base.write_text(
        "INFO boot\nERROR first\nINFO mid\nERROR second\n",
        encoding="utf-8",
    )

    rotated = tmp_path / "home-assistant.log.1.gz"
    with gzip.open(rotated, "wt", encoding="utf-8") as f:
        f.write("INFO rotated\nERROR rotated\n")

    _setup_config_entry(hass, log_path=base)

    conn = _FakeConnection()

    await ws_log_list_files(
        hass,
        conn,
        {"id": 1, "type": "ramses_extras/ramses_debugger/log/list_files"},
    )

    assert not conn.errors
    assert conn.results and conn.results[0][0] == 1
    files = conn.results[0][1]["files"]
    file_ids = {f["file_id"] for f in files}
    assert base.name in file_ids
    assert rotated.name in file_ids

    await ws_log_get_tail(
        hass,
        conn,
        {
            "id": 2,
            "type": "ramses_extras/ramses_debugger/log/get_tail",
            "file_id": base.name,
            "max_lines": 2,
        },
    )
    assert conn.results[-1][0] == 2
    assert "ERROR second" in conn.results[-1][1]["text"]

    await ws_log_get_tail(
        hass,
        conn,
        {
            "id": 3,
            "type": "ramses_extras/ramses_debugger/log/get_tail",
            "file_id": rotated.name,
            "max_lines": 50,
        },
    )
    assert conn.results[-1][0] == 3
    assert "ERROR rotated" in conn.results[-1][1]["text"]

    await ws_log_search(
        hass,
        conn,
        {
            "id": 4,
            "type": "ramses_extras/ramses_debugger/log/search",
            "file_id": base.name,
            "query": "ERROR",
            "before": 1,
            "after": 0,
        },
    )

    assert conn.results[-1][0] == 4
    payload = conn.results[-1][1]
    assert payload["matches"] == 2
    assert payload["blocks"]
    assert "ERROR first" in payload["plain"]


@pytest.mark.asyncio
async def test_ws_packet_log_list_and_get_messages(hass, tmp_path: Path) -> None:
    base = tmp_path / "packet_log.log"
    base.write_text(
        "2026-01-20T09:58:48.263427 I 32:153289 37:123456 --:------ 31DA 003 010203\n"
        "2026-01-20T09:58:48.275061 I 32:153289 37:123456 --:------ 31DA 003 010204\n"
        "2026-01-20T09:58:48.285690 I 32:153289 37:123456 --:------ 31DA 003 010205\n",
        encoding="utf-8",
    )

    rotated = tmp_path / "packet_log.log.1"
    rotated.write_text(
        "2026-01-20T09:50:00.000000 I 01:111111 02:222222 --:------ 10E0 000\n",
        encoding="utf-8",
    )

    _setup_config_entry(hass, packet_log_path=base)
    conn = _FakeConnection()

    await ws_packet_log_list_files(
        hass,
        conn,
        {"id": 1, "type": "ramses_extras/ramses_debugger/packet_log/list_files"},
    )

    assert not conn.errors
    assert conn.results and conn.results[-1][0] == 1
    files = conn.results[-1][1]["files"]
    file_ids = {f["file_id"] for f in files}
    assert base.name in file_ids
    assert rotated.name in file_ids

    await ws_packet_log_get_messages(
        hass,
        conn,
        {
            "id": 2,
            "type": "ramses_extras/ramses_debugger/packet_log/get_messages",
            "file_id": base.name,
            "limit": 50,
            "src": "32:153289",
        },
    )

    assert not conn.errors
    assert conn.results[-1][0] == 2
    payload = conn.results[-1][1]
    assert payload["file_id"] == base.name
    assert payload["messages"]
    assert payload["messages"][0]["source"] == "packet_log"


@pytest.mark.asyncio
async def test_ws_packet_log_not_configured(hass) -> None:
    conn = _FakeConnection()

    await ws_packet_log_get_messages(
        hass,
        conn,
        {
            "id": 1,
            "type": "ramses_extras/ramses_debugger/packet_log/get_messages",
            "file_id": "ramses_log",
        },
    )

    assert conn.errors
    assert conn.errors[-1][0] == 1
    assert conn.errors[-1][1] == "packet_log_not_configured"


@pytest.mark.asyncio
async def test_ws_packet_log_list_files_not_configured(hass) -> None:
    conn = _FakeConnection()

    await ws_packet_log_list_files(
        hass,
        conn,
        {"id": 1, "type": "ramses_extras/ramses_debugger/packet_log/list_files"},
    )

    assert not conn.errors
    expected = (1, {"base": None, "files": [], "_backend_version": "0.0.0"})
    assert conn.results[-1] == expected


@pytest.mark.asyncio
async def test_ws_packet_log_get_messages_rejects_unknown_file_id(
    hass,
    tmp_path: Path,
) -> None:
    base = tmp_path / "packet_log.log"
    base.write_text("test\n", encoding="utf-8")
    _setup_config_entry(hass, packet_log_path=base)

    conn = _FakeConnection()

    await ws_packet_log_get_messages(
        hass,
        conn,
        {
            "id": 1,
            "type": "ramses_extras/ramses_debugger/packet_log/get_messages",
            "file_id": "not-allowed.log",
        },
    )

    assert conn.errors
    assert conn.errors[-1][0] == 1
    assert conn.errors[-1][1] == "file_not_allowed"


@pytest.mark.asyncio
async def test_ws_packet_log_get_messages_decode(hass, tmp_path: Path) -> None:
    base = tmp_path / "packet_log.log"
    base.write_text("test\n", encoding="utf-8")
    _setup_config_entry(hass, packet_log_path=base)

    conn = _FakeConnection()

    messages = [
        NormalizedMessage(
            dtm="2026-01-20T10:00:00.000000",
            src="01:111111",
            dst="02:222222",
            verb="RQ",
            code="31DA",
            payload="003 010203",
            packet="RQ 01:111111 02:222222 --:------ 31DA 003 010203",
            source="packet_log",
        )
    ]

    with (
        patch(
            "custom_components.ramses_extras.features.ramses_debugger.messages_provider.PacketLogParser.get_messages",
            new=AsyncMock(return_value=messages),
        ),
        patch(
            "custom_components.ramses_extras.features.ramses_debugger.messages_provider.decode_message_with_ramses_rf",
            return_value={"decoded": True},
        ),
    ):
        await ws_packet_log_get_messages(
            hass,
            conn,
            {
                "id": 1,
                "type": "ramses_extras/ramses_debugger/packet_log/get_messages",
                "file_id": base.name,
                "decode": True,
                "limit": 50,
            },
        )

    assert not conn.errors
    payload = conn.results[-1][1]
    assert payload["file_id"] == base.name
    assert payload["messages"][0]["decoded"] == {"decoded": True}


@pytest.mark.asyncio
async def test_ws_log_rejects_unknown_file_id(hass, tmp_path: Path) -> None:
    base = tmp_path / "home-assistant.log"
    base.write_text("INFO boot\n", encoding="utf-8")

    _setup_config_entry(hass, log_path=base)

    conn = _FakeConnection()

    await ws_log_get_tail(
        hass,
        conn,
        {
            "id": 1,
            "type": "ramses_extras/ramses_debugger/log/get_tail",
            "file_id": "not-allowed.log",
        },
    )

    assert conn.errors
    assert conn.errors[-1][0] == 1
    assert conn.errors[-1][1] == "file_not_allowed"


@pytest.mark.asyncio
async def test_ws_log_search_truncated_by_max_matches(hass, tmp_path: Path) -> None:
    base = tmp_path / "home-assistant.log"
    base.write_text(
        "\n".join(["ERROR one", "ERROR two", "ERROR three"]) + "\n",
        encoding="utf-8",
    )

    _setup_config_entry(hass, log_path=base)
    conn = _FakeConnection()

    await ws_log_search(
        hass,
        conn,
        {
            "id": 1,
            "type": "ramses_extras/ramses_debugger/log/search",
            "file_id": base.name,
            "query": "ERROR",
            "before": 0,
            "after": 0,
            "max_matches": 1,
        },
    )

    payload = conn.results[-1][1]
    assert payload["matches"] == 1
    assert payload["truncated"] is True
    assert payload.get("truncated_by_max_matches") is True


@pytest.mark.asyncio
async def test_ws_log_search_truncated_by_max_chars(hass, tmp_path: Path) -> None:
    base = tmp_path / "home-assistant.log"
    base.write_text(
        "INFO start\n" + "ERROR " + ("x" * 200) + "\n" + "INFO end\n",
        encoding="utf-8",
    )

    _setup_config_entry(hass, log_path=base)
    conn = _FakeConnection()

    await ws_log_search(
        hass,
        conn,
        {
            "id": 1,
            "type": "ramses_extras/ramses_debugger/log/search",
            "file_id": base.name,
            "query": "ERROR",
            "before": 1,
            "after": 1,
            "max_chars": 50,
        },
    )

    payload = conn.results[-1][1]
    assert payload["matches"] == 1
    assert payload["truncated"] is True
    assert payload.get("truncated_by_max_chars") is True
    assert len(payload["plain"]) <= 50


@pytest.mark.asyncio
async def test_get_configured_packet_log_path_from_packet_log_options(
    hass, tmp_path: Path
) -> None:
    """Test that packet_log.packet_log_path is resolved to the base log file."""
    from custom_components.ramses_extras.features.ramses_debugger.log_backend import (
        get_configured_packet_log_path,
    )

    v2_path = tmp_path / "v2_logs"
    v2_path.mkdir()
    # packet_log.path is a directory - function constructs packet_log.log
    expected_v2_path = v2_path / "packet_log.log"
    expected_v2_path.write_text("v2 log\n", encoding="utf-8")

    fake_cc_entry = MagicMock()
    fake_cc_entry.options = {
        "packet_log": {"packet_log_path": str(v2_path)},
    }

    with patch.object(
        hass.config_entries, "async_entries", return_value=[fake_cc_entry]
    ):
        result = get_configured_packet_log_path(hass)

    assert result is not None
    assert result == expected_v2_path


@pytest.mark.asyncio
async def test_get_configured_packet_log_path_defaults_when_path_empty(
    hass, tmp_path: Path
) -> None:
    """If packet_log_path is empty, fall back to default packet_log.log locations."""
    from custom_components.ramses_extras.features.ramses_debugger.log_backend import (
        get_configured_packet_log_path,
    )

    expected = tmp_path / "packet_log.log"
    expected.write_text("default location\n", encoding="utf-8")

    fake_cc_entry = MagicMock()
    fake_cc_entry.options = {
        "packet_log": {
            "packet_log_path": "",
            "packet_log_prefix": "packet_log",
        }
    }
    fake_cc_entry.data = {}

    hass.config.path = MagicMock(
        side_effect=lambda *parts: str(tmp_path / Path(*parts))
    )

    with patch.object(
        hass.config_entries, "async_entries", return_value=[fake_cc_entry]
    ):
        result = get_configured_packet_log_path(hass)

    assert result is not None
    assert result == expected


@pytest.mark.asyncio
async def test_get_configured_packet_log_path_prefers_active_over_stale_legacy(
    hass, tmp_path: Path
) -> None:
    """A stale legacy /config/packet_log.log must not shadow the live log."""
    from custom_components.ramses_extras.features.ramses_debugger.log_backend import (
        get_configured_packet_log_path,
    )

    legacy = tmp_path / "packet_log.log"
    legacy.write_text("stale\n", encoding="utf-8")
    modern_dir = tmp_path / "ramses_rf_logs"
    modern_dir.mkdir()
    modern = modern_dir / "packet_log.log"
    modern.write_text("live\n", encoding="utf-8")

    legacy_time = datetime(2026, 9, 22).timestamp()
    modern_time = datetime(2026, 12, 30).timestamp()
    os.utime(legacy, (legacy_time, legacy_time))
    os.utime(modern, (modern_time, modern_time))

    fake_cc_entry = MagicMock()
    fake_cc_entry.options = {}
    fake_cc_entry.data = {}

    hass.config.path = MagicMock(
        side_effect=lambda *parts: str(tmp_path / Path(*parts))
    )

    with patch.object(
        hass.config_entries, "async_entries", return_value=[fake_cc_entry]
    ):
        result = get_configured_packet_log_path(hass)

    assert result == modern

    # If the legacy file genuinely is the active one, it wins instead.
    newer_legacy = datetime(2026, 12, 31).timestamp()
    os.utime(legacy, (newer_legacy, newer_legacy))
    with patch.object(
        hass.config_entries, "async_entries", return_value=[fake_cc_entry]
    ):
        assert get_configured_packet_log_path(hass) == legacy


@pytest.mark.asyncio
async def test_get_configured_packet_log_path_reads_entry_data(
    hass, tmp_path: Path
) -> None:
    """Use ramses_cc entry.data packet_log when options are empty."""
    from custom_components.ramses_extras.features.ramses_debugger.log_backend import (
        get_configured_packet_log_path,
    )

    packet_dir = tmp_path / "rf_logs"
    packet_dir.mkdir()
    expected = packet_dir / "custom_prefix.log"
    expected.write_text("from data\n", encoding="utf-8")

    fake_cc_entry = MagicMock()
    fake_cc_entry.options = {}
    fake_cc_entry.data = {
        "packet_log": {
            "path": str(packet_dir),
            "prefix": "custom_prefix",
        }
    }

    with patch.object(
        hass.config_entries, "async_entries", return_value=[fake_cc_entry]
    ):
        result = get_configured_packet_log_path(hass)

    assert result is not None
    assert result == expected
