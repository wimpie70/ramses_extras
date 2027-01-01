"""HA REST/websocket API helpers and .storage readers.

These are module-level functions (not methods on RecipeContext) so recipes
can import exactly what they need.  Functions that require the current HA
token take it as an explicit parameter — recipes pass ``ctx.token``.

The target container (name, port, URL, config dir) is determined by the
current :class:`InstanceConfig` stored in a contextvar.  This is set
automatically when a :class:`RecipeContext` is constructed (see
:mod:`.base`), and by the parallel runner when it launches a per-container
asyncio task.  In single-container mode (``--parallel 1``) the default
instance (``ha-sim`` on port 8124) is used — identical to pre-parallel
behaviour.
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable
from datetime import datetime
from datetime import timedelta as td
from typing import Any

from .const import InstanceConfig

#: Scale factors for the two kinds of waits in the test suite.
#:
#: * ``WAIT_SCALE_BLIND`` — applied to every fixed ``wait()``/``ctx.wait()``
#:   blind sleep.  These are the dominant cost (80 of 138 calls use 5s,
#:   totalling ~400s), and also the riskiest to cut: 5s is already a
#:   deliberate "let MQTT/HA settle" pause, so 5→0.5 is a 10x cut on
#:   something that may genuinely need 2-3s.
#:
#: * ``WAIT_SCALE_POLL`` — applied to every ``wait_for()`` timeout ceiling.
#:   These poll and return as soon as the condition is met, so the
#:   timeout is just a safety margin.  On the simulator, conditions
#:   typically resolve in 2-3s; if they haven't, the test has probably
#:   failed.  Scaling 30s→3s just tightens the failure ceiling — safe to
#:   cut aggressively.
#:
#: Both default to ``HA_SIM_TEST_WAIT_SCALE`` (the legacy single knob) if
#: set, otherwise 1.0.  The per-bucket env vars take precedence when set.
WAIT_SCALE_BLIND: float = float(
    os.environ.get(
        "HA_SIM_TEST_WAIT_SCALE_BLIND",
        os.environ.get("HA_SIM_TEST_WAIT_SCALE", "0.5"),
    )
)
WAIT_SCALE_POLL: float = float(
    os.environ.get(
        "HA_SIM_TEST_WAIT_SCALE_POLL",
        os.environ.get("HA_SIM_TEST_WAIT_SCALE", "0.08"),
    )
)

#: Global minimum floors (seconds, pre-scaling) that all scaled waits respect.
#: Unlike the per-call ``floor=`` parameter (which takes the max with these),
#: these apply to *every* wait in the suite.  Set via env var or CLI flag.
#:
#: ``WAIT_FLOOR_BLIND`` ensures every blind sleep is at least N seconds real
#: time, regardless of ``WAIT_SCALE_BLIND``.  Useful when running at aggressive
#: scale factors: e.g. ``--wait-scale-blind 0.5 --wait-floor-blind 3`` means
#: ``wait(5)`` → max(2.5, 3) = 3s, ``wait(10)`` → max(5, 3) = 5s, but
#: ``wait(2)`` → max(1, 3) = 3s (slightly over, but safe).
#:
#: ``WAIT_FLOOR_POLL`` does the same for ``wait_for()`` timeout ceilings.
#: The per-call ``floor=`` parameter (e.g. ``wait_for_ha_ready`` uses floor=10)
#: takes the max with this global floor.
WAIT_FLOOR_BLIND: float = float(os.environ.get("HA_SIM_TEST_WAIT_FLOOR_BLIND", "1"))
WAIT_FLOOR_POLL: float = float(os.environ.get("HA_SIM_TEST_WAIT_FLOOR_POLL", "0"))

# ---------------------------------------------------------------------------
# Current instance contextvar — asyncio-safe per-task instance selection
# ---------------------------------------------------------------------------
_current_instance: contextvars.ContextVar[InstanceConfig | None] = (
    contextvars.ContextVar("ha_sim_instance", default=None)
)


def set_current_instance(
    inst: InstanceConfig,
) -> contextvars.Token[InstanceConfig | None]:
    """Set the current instance for this asyncio task/thread.

    Returns a token that can be used to restore the previous value.
    The parallel runner calls this at the start of each per-container task.
    """
    return _current_instance.set(inst)


def get_current_instance() -> InstanceConfig:
    """Return the current instance config (from contextvar)."""
    inst = _current_instance.get()
    if inst is None:
        from .const import InstanceConfig

        return InstanceConfig.default()
    return inst


def spawn_thread(
    fn: Callable[..., Any],
    *args: Any,
    daemon: bool = True,
    **kwargs: Any,
) -> threading.Thread[Any]:
    """Start a thread that inherits the current instance context.

    ``_current_instance`` is a contextvar — a plain ``threading.Thread``
    starts with a *fresh* context, so helpers like ``call_service``,
    ``get_token`` or ``get_docker_logs`` inside it silently fall back to
    ``InstanceConfig.default()`` (ha-sim).  In parallel runs that means
    worker threads (e.g. inject delays in R135/R150) talked to instance
    1 instead of the recipe's own container.

    Runs ``fn`` inside ``contextvars.copy_context()`` so the thread sees
    the same instance.  The thread is started before returning.
    """
    import threading

    ctx = contextvars.copy_context()
    thread: threading.Thread[Any] = threading.Thread(
        target=ctx.run,
        args=(fn, *args),
        kwargs=kwargs,
        daemon=daemon,
    )
    thread.start()
    return thread


def get_docker_logs(
    since: str | None = None,
    *,
    timeout: int = 30,
    tail: int | None = 5000,
) -> str:
    """Fetch docker logs for the current HA instance, with timeout safety.

    Uses ``--tail`` to limit output size (default 5000 lines) which prevents
    the ``docker logs`` command from timing out on containers with large
    log buffers (issue: R31/R33 TimeoutExpired after 10s in full suite).

    :param since: ISO timestamp (local time) for ``--since`` filter, or None.
    :param timeout: subprocess timeout in seconds (default 30).
    :param tail: number of recent lines to fetch (default 5000), or None
                 for all lines (not recommended for long-running containers).
    :returns: combined stderr+stdout log text, or empty string on error.
    """
    cmd: list[str] = ["docker", "logs"]
    if since:
        cmd.extend(["--since", since])
    if tail is not None:
        cmd.extend(["--tail", str(tail)])
    cmd.append(get_current_instance().name)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.stderr or result.stdout or ""
    except subprocess.TimeoutExpired:
        return ""
    except Exception:  # noqa: BLE001
        return ""


def log_section(title: str) -> None:
    print(f"\n{'=' * 60}")
    print(f"  {title}")
    print(f"{'=' * 60}")


# ---------------------------------------------------------------------------
# REST API helpers
# ---------------------------------------------------------------------------
def get_token() -> str:
    """Authenticate and return a bearer token."""
    inst = get_current_instance()
    ha_url = inst.ha_url
    data = json.dumps(
        {
            "client_id": ha_url + "/",
            "handler": ["homeassistant", None],
            "redirect_uri": ha_url + "/",
        }
    ).encode()
    req = urllib.request.Request(
        ha_url + "/auth/login_flow",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    flow_id = json.loads(urllib.request.urlopen(req).read())["flow_id"]

    data = json.dumps(
        {
            "client_id": ha_url + "/",
            "username": inst.ha_user,
            "password": inst.ha_pass,
        }
    ).encode()
    req = urllib.request.Request(
        f"{ha_url}/auth/login_flow/{flow_id}",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    auth_code = json.loads(urllib.request.urlopen(req).read())["result"]

    data = (
        f"grant_type=authorization_code&code={auth_code}&client_id={ha_url}/"
    ).encode()
    req = urllib.request.Request(
        ha_url + "/auth/token",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    return json.loads(urllib.request.urlopen(req).read())["access_token"]


def call_service(
    token: str,
    domain: str,
    service: str,
    data: dict | None = None,
    *,
    timeout: float = 30,
    retries: int = 3,
) -> dict:
    """Call a HA service and return the response.

    Retries with 2s backoff for transient connection errors (HA may be
    restarting after a profile reload).  Before the first attempt, does
    a fast HTTP ping to check if HA is reachable — if not, waits up to
    15s for it to come back.  On 401 Unauthorized, automatically
    refreshes the token.

    :param token: HA access token.
    :param domain: Service domain.
    :param service: Service name.
    :param data: Optional service data.
    :param timeout: HTTP timeout for each attempt.
    :param retries: Maximum number of attempts.
    :return: Decoded service response, or an empty dict.
    """
    ha_url = get_current_instance().ha_url
    url = f"{ha_url}/api/services/{domain}/{service}"
    body = json.dumps(data or {}).encode()

    # Pre-check: wait for HA to be reachable before attempting the call.
    # This avoids wasting a 30s HTTP timeout on a container that's
    # still restarting (docker restart takes 2-5s).
    if not is_ha_ready():
        wait_for(is_ha_ready, timeout=15, interval=1, msg="for HA before call_service")

    current_token = token
    for attempt in range(retries):
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {current_token}",
                "Content-Type": "application/json",
            },
        )
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
            content = resp.read()
            return json.loads(content) if content else {}
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt < retries - 1:
                current_token = get_token()
                print("  call_service: refreshed token after 401")
                continue
            err_body = e.read().decode()
            raise RuntimeError(f"HTTP {e.code}: {err_body}") from e
        except urllib.error.URLError as e:
            if attempt < retries - 1:
                print(
                    f"  call_service: retry {attempt + 1}/{retries} "
                    "(connection refused)"
                )
                time.sleep(2)
                continue
            raise RuntimeError(
                f"Connection failed after {retries} attempt(s): {e}"
            ) from e
        except TimeoutError as e:
            # socket.timeout (== TimeoutError) can be raised directly by
            # urlopen during the read phase, not wrapped in URLError.
            if attempt < retries - 1:
                print(f"  call_service: retry {attempt + 1}/{retries} (timeout)")
                time.sleep(2)
                continue
            raise RuntimeError(
                f"Service call timed out after {retries} attempt(s): {e}"
            ) from e
    return {}  # unreachable


# ---------------------------------------------------------------------------
# Websocket API helpers (for profile loading)
# ---------------------------------------------------------------------------
async def ws_send(
    token: str,
    msg: dict,
    *,
    retries: int = 3,
    refresh_token: Callable[[], str] | None = None,
) -> dict:
    """Send a websocket message and return the response.

    Retries up to *retries* times with backoff for transient timeouts
    and connection errors (common under parallel container contention
    where HA may be too busy to respond within the 30s websocket
    timeout, or may close the connection during a reload).

    If *refresh_token* is provided, it is called to acquire a fresh
    token on ``auth_invalid`` errors (e.g. after a container restart
    that invalidates the previous OAuth token).

    Before the first attempt, does a fast HTTP ping to check if HA is
    reachable — if not, waits up to 15s for it to come back (avoids
    wasting a 30s WS timeout on a container that's still restarting).
    """
    import aiohttp

    # Pre-check: wait for HA to be reachable before attempting WS.
    # This avoids wasting a 30s WS timeout on a container that's
    # still restarting (docker restart takes 2-5s).
    if not is_ha_ready():
        wait_for(is_ha_ready, timeout=15, interval=1, msg="for HA before ws_send")

    # Backoff schedule: short for the common "WebSocket closed during
    # reload" case (recovers in 1-3s), longer for persistent issues.
    _backoff = (1, 3, 5)

    current_token = token
    last_err: Exception | None = None
    extras_waited = False
    cc_waited = False
    for attempt in range(retries + 1):
        try:
            return await _ws_send_once(current_token, msg)
        # OSError covers TimeoutError and ConnectionResetError/
        # ConnectionRefusedError — the listener can drop accepted
        # sockets while HA restarts.
        except (OSError, aiohttp.ClientError, RuntimeError) as e:
            last_err = e
            err = str(e)
            # "unknown_command" or "not_ready" (e.g. "Config store not
            # initialized" / "Simulator not initialized") for a
            # ramses_extras WS command means the integration is still
            # finishing startup after a (re)start — wait once for extras
            # readiness, then let the retry loop re-send.  Genuine WS
            # error responses still fail fast.
            is_extras_not_ready = (
                "unknown_command" in err or "'not_ready'" in err
            ) and str(msg.get("type", "")).startswith("ramses_extras/")
            if is_extras_not_ready and not extras_waited:
                extras_waited = True
                wait_for_ramses_extras_ready(timeout=90)
                continue
            # "not_loaded" ("RAMSES RF is not loaded") for a ramses_extras
            # command means ramses_cc is mid-reload — transient, it comes
            # back within seconds.  Wait for it once, then retry.
            is_cc_reloading = "not_loaded" in err and str(
                msg.get("type", "")
            ).startswith("ramses_extras/")
            if is_cc_reloading and not cc_waited:
                cc_waited = True
                wait_for(
                    is_ramses_cc_loaded,
                    timeout=30,
                    interval=1,
                    msg="for ramses_cc after not_loaded",
                )
                continue
            if (
                not is_extras_not_ready
                and not is_cc_reloading
                and ("unknown_command" in err or "WS error:" in err)
            ):
                raise
            # On auth_invalid, refresh the token before retrying.
            if "auth_invalid" in err:
                if refresh_token is not None:
                    current_token = refresh_token()
                else:
                    current_token = get_token()
                print("  ws_send: refreshed token after auth_invalid")
            if attempt < retries:
                import asyncio as _asyncio

                delay = _backoff[min(attempt, len(_backoff) - 1)]
                print(
                    f"  ws_send: retry {attempt + 1}/{retries}"
                    f" ({type(e).__name__}: {err[:60]})"
                )
                await _asyncio.sleep(delay)
    # Wrap as RuntimeError so callers that catch RuntimeError (the common
    # pattern in recipes) also handle timeouts and connection errors.
    raise RuntimeError(
        f"ws_send failed after {retries + 1} attempts: {last_err}"
    ) from last_err


async def _ws_send_once(token: str, msg: dict) -> dict:
    """Single websocket send attempt (no retry)."""
    import aiohttp

    uri = get_current_instance().ws_url
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(uri, timeout=30, receive_timeout=30) as ws:

            async def _recv_json() -> dict:
                """Receive a JSON message, handling CLOSE frames gracefully."""
                import json

                resp = await ws.receive(timeout=30)
                if resp.type == aiohttp.WSMsgType.CLOSE:
                    raise RuntimeError(f"WebSocket closed by server (code={resp.data})")
                if resp.type in (aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.CLOSED):
                    raise RuntimeError("WebSocket closed unexpectedly")
                if resp.type != aiohttp.WSMsgType.TEXT:
                    raise RuntimeError(f"Unexpected WS message type: {resp.type}")
                return json.loads(resp.data)

            # Wait for auth_required
            auth_req = await _recv_json()
            if auth_req["type"] != "auth_required":
                raise RuntimeError(f"Expected auth_required, got {auth_req}")

            # Send auth
            await ws.send_json({"type": "auth", "access_token": token})
            auth_resp = await _recv_json()
            if auth_resp["type"] != "auth_ok":
                raise RuntimeError(f"Auth failed: {auth_resp}")

            # Send our message with an ID
            msg_with_id = {"id": 1, **msg}
            await ws.send_json(msg_with_id)

            # Read responses until we get our result.
            # HA may close the websocket (e.g. during a reload) — handle
            # CLOSE frames gracefully instead of raising WSMessageTypeError.
            while True:
                data = await _recv_json()
                if data.get("type") == "result" and data.get("id") == 1:
                    if not data.get("success", False):
                        raise RuntimeError(f"WS error: {data.get('error', data)}")
                    return data.get("result", {})


class WsSubscription:
    """A persistent websocket connection collecting subscription events.

    Unlike :func:`ws_send` — one shot, closed after its answer — this
    keeps the connection open, so the events a subscription pushes are
    collected while the recipe performs other actions (a schema edit,
    the reload it causes, ...).  The connection is to HA core's
    websocket API, so it survives a ramses_cc reload, which is exactly
    what the subscriptions this exists for tell about.

    Events arrive as ``{"id": 1, "type": "event", "event": {...}}`` and
    are appended to :attr:`events` as they come in; :meth:`wait_event`
    awaits one matching a predicate.  Closing the connection (or HA
    doing so) ends the subscription — HA drops it on disconnect, so
    :meth:`stop` only has to close.

    Usage::

        sub = WsSubscription(token, "ramses_extras/ramses_rf_ui/systems/changes")
        result = await sub.start()
        ...
        event = await sub.wait_event(lambda e: "schema" in e.get("changed", []))
        await sub.stop()
    """

    def __init__(self, token: str, msg_type: str, **extra: Any) -> None:
        """Prepare a subscription of ``msg_type`` (plus extra keys)."""
        self.token = token
        self.msg_type = msg_type
        self.extra = extra
        self.events: list[dict] = []
        self.error: str | None = None
        self._session: Any = None
        self._ws: Any = None
        self._reader: asyncio.Task | None = None

    async def start(self) -> dict:
        """Connect, authenticate and subscribe; return the result.

        Events already arriving before the subscription's own result
        are collected too.  Raises RuntimeError on auth or subscribe
        failure, as :func:`ws_send` does.
        """
        import aiohttp

        uri = get_current_instance().ws_url
        self._session = aiohttp.ClientSession()
        self._ws = await self._session.ws_connect(uri, timeout=30, heartbeat=30)

        async def _recv_json() -> dict:
            resp = await self._ws.receive(timeout=30)
            if resp.type in (
                aiohttp.WSMsgType.CLOSE,
                aiohttp.WSMsgType.CLOSING,
                aiohttp.WSMsgType.CLOSED,
            ):
                raise RuntimeError(f"WebSocket closed by server (code={resp.data})")
            if resp.type != aiohttp.WSMsgType.TEXT:
                raise RuntimeError(f"Unexpected WS message type: {resp.type}")
            return json.loads(resp.data)

        auth_req = await _recv_json()
        if auth_req.get("type") != "auth_required":
            raise RuntimeError(f"Expected auth_required, got {auth_req}")
        await self._ws.send_json({"type": "auth", "access_token": self.token})
        auth_resp = await _recv_json()
        if auth_resp.get("type") != "auth_ok":
            raise RuntimeError(f"Auth failed: {auth_resp}")

        await self._ws.send_json({"id": 1, "type": self.msg_type, **self.extra})
        while True:
            data = await _recv_json()
            if data.get("type") == "event" and data.get("id") == 1:
                self.events.append(data.get("event", {}))
                continue
            if data.get("type") == "result" and data.get("id") == 1:
                if not data.get("success", False):
                    raise RuntimeError(f"WS error: {data.get('error', data)}")
                break

        self._reader = asyncio.ensure_future(self._read_loop())
        return data.get("result") or {}

    async def _read_loop(self) -> None:
        """Collect events until the connection closes or is stopped."""
        import aiohttp

        try:
            while True:
                resp = await self._ws.receive()
                if resp.type != aiohttp.WSMsgType.TEXT:  # close/error ends it
                    if self.error is None and not self._ws.closed:
                        self.error = f"WebSocket ended: {resp.type}"
                    return
                data = json.loads(resp.data)
                if data.get("type") == "event" and data.get("id") == 1:
                    self.events.append(data.get("event", {}))
        except Exception as err:  # noqa: BLE001 — record, never raise in a task
            if self.error is None:
                self.error = f"reader failed: {err}"

    async def wait_event(
        self,
        predicate: Callable[[dict], bool] | None = None,
        timeout: float = 30.0,
        interval: float = 0.2,
    ) -> dict | None:
        """Return the first collected event matching ``predicate``.

        Events already collected count — an event that arrived before
        the wait started is found.  Returns ``None`` on timeout or when
        the connection died first.
        """
        predicate = predicate or (lambda _event: True)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for event in self.events:
                if predicate(event):
                    return event
            if self.error is not None:
                return None
            await asyncio.sleep(interval)
        return None

    async def stop(self) -> None:
        """Close the connection; HA drops the subscription on disconnect."""
        if self._reader is not None:
            self._reader.cancel()
            try:
                await self._reader
            except asyncio.CancelledError, Exception:  # noqa: BLE001
                pass
            self._reader = None
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()
        if self._session is not None and not self._session.closed:
            await self._session.close()


async def load_profile_yaml(
    token: str,
    yaml_text: str,
    *,
    speed: float = 0.01,
    preload_schema: bool = True,
    reload_ramses: bool = True,
    enable_eavesdrop: bool = False,
    refresh_token: Callable[[], str] | None = None,
) -> dict:
    """Load a custom YAML profile via the device_simulator scenario.

    This avoids a full docker restart — ramses_cc is reloaded in-process
    with the new schema/known_list, preserving logs and saving ~20s.

    The created profile is tracked in the module-level ``_CREATED_PROFILES``
    set so it can be cleaned up by :func:`delete_test_profiles`.

    Retries the entire load on failure (up to 2 retries) since a
    transient WebSocket error during profile load leaves the recipe
    in an unrecoverable state (devices not defined in the simulator).
    """
    import asyncio as _asyncio

    last_err: Exception | None = None
    for attempt in range(5):
        profile_name = f"test_{int(time.time())}_{attempt}"
        try:
            result = await ws_send(
                token,
                {
                    "type": "ramses_extras/device_simulator/start_scenario",
                    "scenario": "load_profile_yaml",
                    "params": {
                        "profile_yaml": yaml_text,
                        "profile_name": profile_name,
                        "speed": speed,
                        "preload_schema": preload_schema,
                        "reload_ramses": reload_ramses,
                        "enable_eavesdrop": enable_eavesdrop,
                    },
                },
                refresh_token=refresh_token,
            )
            _CREATED_PROFILES.add(profile_name)
            return result
        except RuntimeError as e:
            last_err = e
            if attempt < 4:
                # "unknown_command" means ramses_extras WS integration
                # hasn't registered yet after a restart — wait longer
                # (10s) before retrying.  Other errors (not_ready, etc.)
                # use a shorter delay (3s).
                delay = 10 if "unknown_command" in str(e) else 3
                print(f"  Profile load failed (attempt {attempt + 1}/5): {str(e)[:80]}")
                await _asyncio.sleep(delay)
    raise RuntimeError(
        f"Profile load failed after 5 attempts: {last_err}"
    ) from last_err


# Track profiles created by load_profile_yaml for cleanup.
_CREATED_PROFILES: set[str] = set()


async def delete_test_profiles(token: str) -> int:
    """Delete all test profiles created during the test run.

    Called by the runner after each recipe and during teardown to prevent
    the user_profiles.json store from growing unboundedly.

    :return: Number of profiles deleted.
    """
    deleted = 0
    # Try deleting via the websocket API first (clean — updates in-memory store)
    ws_failed = False
    for name in sorted(_CREATED_PROFILES):
        try:
            await ws_send(
                token,
                {
                    "type": "ramses_extras/device_simulator/delete_profile",
                    "profile": name,
                },
            )
            deleted += 1
        except Exception:
            ws_failed = True
    _CREATED_PROFILES.clear()
    # Fallback: clean up leftover test_ profiles by editing the JSON store
    # directly.  Only run the docker exec when WS deletes failed (the
    # in-memory store may be out of sync) — otherwise the WS API already
    # handled it and the docker exec is a no-op that wastes ~5-10s under
    # parallel contention.
    if not ws_failed and deleted > 0:
        return deleted
    # No profiles created this round, or WS failed — run the fallback
    # only if we actually attempted WS deletes (ws_failed) to avoid
    # spawning a docker exec for every recipe that creates no profiles.
    if not ws_failed and deleted == 0:
        return 0
    try:
        result = subprocess.run(
            [
                "docker",
                "exec",
                get_current_instance().name,
                "python3",
                "-c",
                """
import json
path = '/root/.ramses_simulator/user_profiles.json'
try:
    with open(path) as f:
        data = json.load(f)
except (FileNotFoundError, json.JSONDecodeError):
    raise SystemExit(0)
profiles = data.get('profiles', {})
removed = [k for k in list(profiles) if k.startswith('test_')]
for k in removed:
    del profiles[k]
if removed:
    with open(path, 'w') as f:
        json.dump(data, f, indent=2)
print(len(removed))
""",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        extra = int(result.stdout.strip() or "0")
        if extra:
            deleted += extra
    except Exception:
        pass
    return deleted


# ---------------------------------------------------------------------------
# Storage helpers (read .storage files directly from container)
# ---------------------------------------------------------------------------
def get_schema() -> dict:
    """Get the config entry schema from .storage (API may be stale).

    Reads from .storage/core.config_entries.  During profile reloads the
    schema may be temporarily empty — use get_schema_retry() if you need
    to wait for it to be populated.
    """
    result = subprocess.run(
        [
            "docker",
            "exec",
            get_current_instance().name,
            "cat",
            "/config/.storage/core.config_entries",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return {}
    data = json.loads(result.stdout)
    for e in data["data"]["entries"]:
        if e["domain"] == "ramses_cc":
            return e.get("options", {}).get("schema", {})
    return {}


def get_cached_schema() -> dict:
    """Get the cached schema from .storage/ramses_cc (client_state).

    This is the schema that ramses_cc's coordinator actually uses at runtime.
    It's more reliable than the config entry schema during reloads.
    """
    storage = get_ramses_storage()
    return storage.get("client_state", {}).get("schema", {})


def get_schema_retry(max_tries: int = 5, delay: int = 3) -> dict:
    """Get schema with retries (profile reload may be in progress).

    Tries config entry schema first, falls back to cached schema.
    """
    for i in range(max_tries):
        schema = get_schema()
        if schema:
            return schema
        # Try cached schema as fallback
        cached = get_cached_schema()
        if cached:
            return cached
        print(f"  (schema empty, retry {i + 1}/{max_tries}...)")
        time.sleep(delay)
    return {}


def get_known_list() -> dict:
    """Get the known_list derived from the schema in .storage.

    Phase 4: known_list is no longer stored in config entry options.
    It is derived from the schema.  This function now extracts device IDs
    from the schema (top-level device keys + TCS topology devices) and
    maps _-prefixed traits to their ramses_rf equivalents (class, alias,
    faked, bound, scheme) — matching what _derive_known_list_from_schema
    in coordinator.py produces.
    """
    result = subprocess.run(
        [
            "docker",
            "exec",
            get_current_instance().name,
            "cat",
            "/config/.storage/core.config_entries",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return {}
    data = json.loads(result.stdout)
    for e in data["data"]["entries"]:
        if e["domain"] == "ramses_cc":
            options = e.get("options", {})
            schema = options.get("schema", {})
            # Extract device IDs from schema — top-level device keys
            import re

            dev_id_re = re.compile(r"^\d{2}:[0-9A-Fa-f]{6}$")
            known = {}
            # Include gateway HGI ID (matching
            # coordinator._derive_known_list_from_schema)
            known.setdefault(get_current_instance().hgi_id, {})
            for k, v in schema.items():
                if dev_id_re.match(str(k)):
                    known[str(k)] = v if isinstance(v, dict) else {}
            # Also extract from TCS topology (zones, DHW, etc.)
            for k, v in schema.items():
                if not dev_id_re.match(str(k)) or not isinstance(v, dict):
                    continue
                # Zone sensors and actuators
                zones = v.get("zones", {})
                if isinstance(zones, dict):
                    for zone in zones.values():
                        if isinstance(zone, dict):
                            sensor = zone.get("sensor")
                            if sensor and dev_id_re.match(str(sensor)):
                                known.setdefault(str(sensor), {})
                            for act in zone.get("actuators", []):
                                if dev_id_re.match(str(act)):
                                    known.setdefault(str(act), {})
                # DHW sensor
                dhw = v.get("stored_hotwater", {})
                if isinstance(dhw, dict):
                    sensor = dhw.get("sensor")
                    if sensor and dev_id_re.match(str(sensor)):
                        known.setdefault(str(sensor), {})
                    valve = dhw.get("hotwater_valve")
                    if valve and dev_id_re.match(str(valve)):
                        known.setdefault(str(valve), {})
                # FAN remotes and sensors
                for rem in v.get("remotes", []):
                    if dev_id_re.match(str(rem)):
                        known.setdefault(str(rem), {})
                for sen in v.get("sensors", []):
                    if dev_id_re.match(str(sen)):
                        known.setdefault(str(sen), {})
            # Orphans
            for orphan_list_key in ("orphans_heat", "orphans_hvac"):
                for dev_id in schema.get(orphan_list_key, []):
                    if dev_id_re.match(str(dev_id)):
                        known.setdefault(str(dev_id), {})
            # Map _-prefixed traits to ramses_rf equivalents (matching
            # _derive_known_list_from_schema in coordinator.py)
            trait_map = {
                "_class": "class",
                "_alias": "alias",
                "_faked": "faked",
                "_bound": "bound",
                "_scheme": "scheme",
            }
            for dev_id, entry in known.items():
                if not isinstance(entry, dict):
                    continue
                mapped = {}
                for src_key, dst_key in trait_map.items():
                    if src_key in entry and entry[src_key] is not None:
                        val = entry[src_key]
                        if dst_key == "faked" and val is not True:
                            continue
                        mapped[dst_key] = val
                known[dev_id] = mapped
            return known
    return {}


def get_ramses_storage() -> dict:
    """Read .storage/ramses_cc directly from the container."""
    result = subprocess.run(
        [
            "docker",
            "exec",
            get_current_instance().name,
            "cat",
            "/config/.storage/ramses_cc",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return {}
    return json.loads(result.stdout).get("data", {})


def write_ramses_storage(data: dict) -> bool:
    """Write the data portion back to .storage/ramses_cc in the container.

    The container MUST be stopped before calling this (HA's storage is not
    safe to write while the container is running — HA will overwrite our
    edit on shutdown).  Reads the current file to preserve the version/key
    envelope, replaces the ``data`` key, writes a temp file locally, then
    ``docker cp``s it into the container.

    :return: True if the write succeeded.
    """
    # Read the current full file (envelope: version/minor_version/key/data).
    # Try docker exec first (works if container is running); fall back to the
    # host bind-mount path (needed when the container is stopped, since
    # `docker exec` requires a running container).
    inst = get_current_instance()
    storage_path = f"{inst.storage_path}/ramses_cc"
    result = subprocess.run(
        ["docker", "exec", inst.name, "cat", "/config/.storage/ramses_cc"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        # Container is likely stopped — read from the host bind mount instead.
        try:
            with open(storage_path) as f:
                content = f.read()
        except OSError as err:
            print(
                f"  write_ramses_storage: failed to read current file: "
                f"docker exec failed ({result.stderr[:60]}) and host read "
                f"failed ({err})"
            )
            return False
    else:
        content = result.stdout
    envelope = json.loads(content)
    envelope["data"] = data
    tmp_path = f"/tmp/ramses_cc_storage_{inst.name}.json"
    with open(tmp_path, "w") as f:
        json.dump(envelope, f, indent=2)
    # Try docker cp first; if the container is stopped, write directly to the
    # host bind-mount path (HA will pick up the file on next start).
    cp = subprocess.run(
        ["docker", "cp", tmp_path, f"{inst.name}:/config/.storage/ramses_cc"],
        capture_output=True,
        text=True,
    )
    if cp.returncode != 0:
        try:
            import shutil

            shutil.copyfile(tmp_path, storage_path)
        except OSError as err:
            print(
                f"  write_ramses_storage: docker cp failed ({cp.stderr[:60]}) "
                f"and host write failed ({err})"
            )
            return False
    return True


def find_battery_entity(entities: list, device_id: str) -> dict | None:
    """Find the battery binary_sensor entity for a ramses device.

    The entity_id slug is built from the device class + id + ``battery_low``
    (e.g. ``binary_sensor.trv_04_150003_battery_low``), so we match on the
    normalized device id AND ``battery`` being present in the entity_id.
    """
    normalized = device_id.replace(":", "_")
    for s in entities:
        eid = s.get("entity_id", "")
        if "battery" in eid and normalized in eid:
            return s
    return None


def _get_ramses_cc_entry_id() -> str:
    """Get the config entry ID for ramses_cc from .storage."""
    result = subprocess.run(
        [
            "docker",
            "exec",
            get_current_instance().name,
            "cat",
            "/config/.storage/core.config_entries",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return ""
    data = json.loads(result.stdout)
    for e in data["data"]["entries"]:
        if e["domain"] == "ramses_cc":
            return e.get("entry_id", e.get("id", ""))
    return ""


def get_ha_config(token: str) -> dict | None:
    """Get HA's /api/config payload (contains ``state``, e.g. RUNNING).

    Returns ``None`` while the API is not yet reachable or not yet
    authorised (container still booting), so callers can poll it.
    """
    req = urllib.request.Request(
        get_current_instance().ha_url + "/api/config",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        return json.loads(urllib.request.urlopen(req, timeout=10).read())
    except Exception:
        return None


def is_ha_running(token: str) -> bool:
    """True when ``hass.config.state`` reports RUNNING (startup wrapped up).

    ``is_ha_ready`` only proves the HTTP API responds — HA can serve
    the API while still in ``NOT_RUNNING`` because tracked startup
    tasks haven't finished.  This check catches integrations whose
    fire-and-forget tasks block the startup wrap-up phase.
    """
    config = get_ha_config(token)
    return bool(config) and config.get("state") == "RUNNING"


def get_entities(token: str) -> list:
    """Get all entity states from the HA API.

    Returns all states — caller should use find_entity_for_device with a
    prefix to narrow matches to ramses_cc entities (e.g. "trv_", "ctl_").

    Retries up to 3 times with 5s backoff for transient timeouts (common
    under memory pressure when the host is swapping).
    """
    req = urllib.request.Request(
        get_current_instance().ha_url + "/api/states",
        headers={"Authorization": f"Bearer {token}"},
    )
    for attempt in range(3):
        try:
            return json.loads(urllib.request.urlopen(req, timeout=60).read())
        except TimeoutError as e:
            if attempt < 2:
                print(f"  get_entities: retry {attempt + 1}/3 (timeout)")
                time.sleep(5)
                continue
            raise RuntimeError(f"get_entities timed out after 3 retries: {e}") from e
    return []  # unreachable


def find_entity_for_device(
    entities: list, device_id: str, *, prefix: str = ""
) -> dict | None:
    """Find an entity that references the given device_id.

    :param prefix: Optional entity-type prefix (e.g. "trv_", "ctl_") to
        narrow the match and avoid false positives from zone entities.
    """
    normalized = device_id.replace(":", "_")
    needle = prefix + normalized if prefix else normalized
    for s in entities:
        if needle in s["entity_id"]:
            return s
    return None


def wait(seconds: int, msg: str = "", *, floor: float = 0.0) -> None:
    """Wait and print progress (scaled by ``WAIT_SCALE_BLIND``).

    *floor* sets a minimum absolute sleep (seconds, real time) that the
    scaled sleep will not go below — use it for sensitive waits that need
    a hard minimum regardless of the global scale factor::

        wait(5, "for scan engine", floor=3)
        # At WAIT_SCALE_BLIND=0.5: scaled = min(max(2.5, 3), 5) = 3s, not 2.5s

    The floor never makes a wait *longer* than its original value — it
    only protects against scaling too aggressively.  So ``wait(2)`` with
    floor=3 stays 2s (the floor can't extend it beyond the original).

    The global ``WAIT_FLOOR_BLIND`` also applies — the effective floor is
    ``max(floor, WAIT_FLOOR_BLIND)``.
    """
    effective_floor = max(floor, WAIT_FLOOR_BLIND)
    scaled = min(max(seconds * WAIT_SCALE_BLIND, effective_floor), seconds)
    if scaled != seconds:
        scaled_str = f"{scaled:g}"
        print(f"  Waiting {seconds}s→{scaled_str}s {msg}...", end="", flush=True)
    else:
        print(f"  Waiting {seconds}s {msg}...", end="", flush=True)
    time.sleep(scaled)
    print(" done")


def wait_for(
    condition: Callable[[], bool],
    timeout: int = 30,
    interval: float = 1.0,
    msg: str = "",
    *,
    floor: float = 0.0,
) -> bool:
    """Poll a condition until True or timeout.

    Checks *condition* every *interval* seconds.  Returns True if the
    condition was met within *timeout* seconds, False otherwise.
    Prints progress like :func:`wait`.  Both *timeout* and *interval*
    are scaled by ``WAIT_SCALE_POLL`` — polling still exits as soon as
    *condition* is met, so scaling down mainly tightens the safety
    margin for genuinely slow conditions.

    *floor* sets a minimum absolute timeout (in seconds, real time) that
    the scaled timeout will not go below.  Use it for waits that have a
    hard physical minimum (e.g. docker container restart takes ~3-5s
    regardless of how aggressively you scale)::

        wait_for(is_ha_ready, timeout=30, floor=10, msg="for HA to start")
        # At WAIT_SCALE_POLL=0.05: scaled = min(max(1.5, 10), 30) = 10s

    The floor never makes the timeout *longer* than the original value —
    it only protects against scaling too aggressively.

    The global ``WAIT_FLOOR_POLL`` also applies — the effective floor is
    ``max(floor, WAIT_FLOOR_POLL)``.
    """
    effective_floor = max(floor, WAIT_FLOOR_POLL)
    scaled_timeout = min(max(timeout * WAIT_SCALE_POLL, effective_floor), timeout)
    scaled_interval = max(0.1, interval * WAIT_SCALE_POLL)
    if scaled_timeout != timeout:
        scaled_str = f"{scaled_timeout:g}"
        print(
            f"  Waiting up to {timeout}s→{scaled_str}s {msg}...",
            end="",
            flush=True,
        )
    else:
        print(f"  Waiting up to {timeout}s {msg}...", end="", flush=True)
    deadline = time.monotonic() + scaled_timeout
    while time.monotonic() < deadline:
        try:
            if condition():
                print(f" done ({int(scaled_timeout - (deadline - time.monotonic()))}s)")
                return True
        except Exception:
            pass  # condition may fail while HA is reloading
        time.sleep(scaled_interval)
    print(f" TIMEOUT ({scaled_timeout:g}s)")
    return False


async def wait_for_async(
    condition: Callable[[], Awaitable[bool]],
    timeout: int = 30,
    interval: float = 1.0,
    msg: str = "",
    *,
    floor: float = 0.0,
) -> bool:
    """Async poll a coroutine condition until True or timeout.

    Like :func:`wait_for` but for async conditions (e.g. websocket calls).
    """
    effective_floor = max(floor, WAIT_FLOOR_POLL)
    scaled_timeout = min(max(timeout * WAIT_SCALE_POLL, effective_floor), timeout)
    scaled_interval = max(0.1, interval * WAIT_SCALE_POLL)
    if scaled_timeout != timeout:
        scaled_str = f"{scaled_timeout:g}"
        print(
            f"  Waiting up to {timeout}s→{scaled_str}s {msg}...",
            end="",
            flush=True,
        )
    else:
        print(f"  Waiting up to {timeout}s {msg}...", end="", flush=True)
    deadline = time.monotonic() + scaled_timeout
    while time.monotonic() < deadline:
        try:
            if await condition():
                print(f" done ({int(scaled_timeout - (deadline - time.monotonic()))}s)")
                return True
        except Exception:
            pass
        await asyncio.sleep(scaled_interval)
    print(f" TIMEOUT ({scaled_timeout:g}s)")
    return False


def wait_for_ha_ready(timeout: int = 30, msg: str = "for ha-sim to start up") -> bool:
    """Wait for HA to be ready after a docker restart.

    Like :func:`wait_for` with :func:`is_ha_ready`, but with a *floor*
    of 10s — docker restarts take a hard 3-5s minimum before the API is
    even reachable, so scaling the timeout below 10s makes no sense.
    """
    return wait_for(is_ha_ready, timeout=timeout, interval=2, msg=msg, floor=10.0)


def wait_for_ramses_cc_loaded(
    timeout: int = 30, msg: str = "for ramses_cc to initialize"
) -> bool:
    """Wait for ramses_cc to be loaded after a docker restart.

    Like :func:`wait_for` with :func:`is_ramses_cc_loaded`, but with a
    *floor* of 15s — after a docker restart, ramses_cc's async_setup_entry
    takes 10-15s to complete under parallel contention (MQTT transport
    init, schema load, entity creation, scan engine start).  The schema
    check exits early once ramses_cc is loaded, so the 15s floor is just
    a safety margin for parallel contention.
    """
    return wait_for(
        is_ramses_cc_loaded, timeout=timeout, interval=1, msg=msg, floor=10.0
    )


def wait_for_ramses_cc_reload(
    timeout: int = 20, msg: str = "for ramses_cc reload"
) -> bool:
    """Wait for ramses_cc to reload after a profile change (in-process).

    Like :func:`wait_for` with :func:`is_ramses_cc_loaded`, but with a
    *floor* of 12s — profile reloads are in-process (no docker restart),
    but the full reload cycle (unload → reload → MQTT reconnect → schema
    load) takes 8-12s under parallel contention.  The readiness check
    exits early once done, so the 12s floor is just a safety margin.
    """
    return wait_for(
        is_ramses_cc_loaded, timeout=timeout, interval=0.5, msg=msg, floor=3.0
    )


def wait_for_ramses_extras_ready(
    timeout: int = 120, msg: str = "for ramses_extras to be ready"
) -> bool:
    """Wait for ramses_extras device simulator to be fully ready.

    After a docker restart, ramses_extras takes ~60s to load after HA
    is ready.  The ``device_simulator`` websocket commands are only
    available once ramses_extras' websocket_integration setup completes,
    and the simulator itself is only ready after "Device Simulator
    marked as ready" is logged.  Without this wait, profile loads via
    WS fail with ``unknown_command`` or ``not_ready`` errors.

    Uses a 90s floor because ramses_extras takes ~60s to load after a
    restart, and ``WAIT_SCALE_POLL`` may scale the timeout aggressively.
    Under parallel load on the primary container it can take even longer —
    an entity check running before the platform finishes setup then fails
    on entities that were never going to exist yet.
    """
    return wait_for(
        is_ramses_extras_ready,
        timeout=timeout,
        interval=2,
        msg=msg,
        floor=90.0,
    )


# ---------------------------------------------------------------------------
# Composite wait helpers — poll for common conditions instead of fixed sleeps
# ---------------------------------------------------------------------------
def wait_for_schema_populated(min_keys: int = 5, timeout: int = 20) -> bool:
    """Wait until the schema has at least *min_keys* device entries.

    Replaces ``wait(10, "for CTL heartbeats + schema population")`` —
    typically returns in 2-5s once ramses_rf has processed the first
    heartbeat batch and written the learned schema.
    """
    return wait_for(
        lambda: len(get_schema_retry(max_tries=1)) >= min_keys,
        timeout=timeout,
        interval=2,
        msg=f"for schema to have >= {min_keys} keys",
        floor=2.0,
    )


def wait_for_schema_stable(
    timeout: int = 10,
    quiet: float = 1.5,
    min_keys: int = 5,
    msg: str = "for schema to stabilise",
) -> bool:
    """Wait until the schema stops changing and has enough keys.

    Polls the schema every 0.5s and returns as soon as two consecutive
    reads produce the same JSON-serialised content (i.e. the schema has
    been quiet for *quiet* seconds) AND the schema has at least
    *min_keys* entries.  Replaces blind ``wait(5, "for
    sync_learned_topology")`` and ``wait(5, "for save_client_state")``
    calls — typically returns in 2-3s instead of sleeping the full 5s.

    The *min_keys* guard prevents premature "stable" returns when the
    schema is briefly empty after a profile reload (before heartbeats
    repopulate it).

    The *timeout* is the ceiling (scaled by ``WAIT_SCALE_POLL``); the
    *quiet* window is the stability threshold (not scaled — it's a
    real-time poll interval).
    """
    import json

    def _schema_hash() -> str:
        try:
            schema = get_schema_retry(max_tries=1)
            if len(schema) < min_keys:
                return ""  # not enough keys yet — force unstable
            return json.dumps(schema, sort_keys=True)
        except Exception:
            return ""

    last = _schema_hash()
    quiet_until = time.monotonic() + quiet
    scaled_timeout = min(
        max(timeout * WAIT_SCALE_POLL, max(WAIT_FLOOR_POLL, 2.0)), timeout
    )
    print(
        f"  Waiting up to {timeout}s→{scaled_timeout:g}s {msg}...",
        end="",
        flush=True,
    )
    deadline = time.monotonic() + scaled_timeout
    while time.monotonic() < deadline:
        time.sleep(0.5)
        current = _schema_hash()
        if current == last and current:
            if time.monotonic() >= quiet_until:
                print(" done (stable)")
                return True
        else:
            last = current
            quiet_until = time.monotonic() + quiet
    print(f" TIMEOUT ({scaled_timeout:g}s)")
    return False


def wait_for_transport_ready(timeout: int = 30) -> bool:
    """Wait until the ramses_rf MQTT transport has reconnected after a reload.

    After a profile reload with ``reload_ramses_cc=True``, the ramses_rf
    transport closes and takes ~15-20s to reconnect.  Injected packets are
    silently dropped ("Transport Error: Transport is closing or has closed")
    during this window.  This helper polls the HA log for the
    ``Subscribed to status topic`` message that indicates the MQTT transport
    has reconnected and the FSM is back in ``IsInIdle``.

    A profile reload can cause TWO disconnect/reconnect cycles (the old
    coordinator unloads, then the new one starts).  To avoid returning on
    the first (transient) reconnect, we require that the most recent
    ``Subscribed to status topic`` message is NOT followed by a
    ``MQTT disconnected`` message in the log window.
    """

    def _check() -> bool:
        # ``docker logs`` on a long-running container is too slow (the
        # json log grows unbounded and every call scans it), so read the
        # recent minutes of home-assistant.log via docker exec instead.
        now_ts = container_log_timestamp()
        if not now_ts:
            return False
        since = (datetime.fromisoformat(now_ts) - td(seconds=300)).isoformat()
        logs = "\n".join(log_lines_since("home-assistant.log*", since))
        # Ready iff the most recent "ready" marker postdates the most
        # recent disconnect marker — a stably connected but idle bridge
        # shows an old subscribe with no disconnect after it.
        # Ready markers (newest ramses_cc first):
        #   "MqttPoolBridge: Subscribed to broker status" — the
        #       ramses_cc MqttPoolBridge completes its (re)subscribe
        #   "MqttPoolBridge: RX <-"/"TX ->" — live bridge traffic, for
        #       when the reload finished before this wait started
        #   "MqttCallbackPool: child ... online" — ramses_tx pool
        #       (issue 1185)
        #   "Subscribed to status topic" — legacy ramses_tx transport
        ready_idx = max(
            logs.rfind(m)
            for m in (
                "MqttPoolBridge: RX <-",
                "MqttPoolBridge: TX ->",
                "MqttPoolBridge: Subscribed to broker status",
                "MqttCallbackPool: child",
                "Subscribed to status topic",
            )
        )
        if ready_idx == -1:
            return False
        down_idx = max(
            logs.rfind(m) for m in ("MQTT disconnected", "broker disconnected, pausing")
        )
        return ready_idx > down_idx

    return wait_for(
        _check,
        timeout=timeout,
        interval=3,
        msg="for transport to reconnect",
        floor=15.0,
    )


def wait_for_schema_has(
    device_id: str, timeout: int = 20, *, trait: str | None = None
) -> bool:
    """Wait until *device_id* appears in the schema.

    If *trait* is given (e.g. ``"_class"``), also require that the
    device's schema entry has that trait set.

    Replaces ``wait(10, "for sync_learned_topology to process")`` when
    the expected outcome is a specific device appearing in the schema.
    """

    def _check() -> bool:
        schema = get_schema_retry(max_tries=1)
        entry = schema.get(device_id)
        if entry is None:
            return False
        if trait is not None:
            return entry.get(trait) is not None
        return True

    return wait_for(
        _check,
        timeout=timeout,
        interval=2,
        msg=f"for {device_id} in schema",
        floor=5.0,
    )


def wait_for_discovered_device(
    token: str,
    device_id: str,
    *,
    timeout: int = 15,
    interval: float = 1.0,
) -> bool:
    """Wait until *device_id* is discovered by the scan engine.

    Polls the ``accept_discovered_device`` service — if the device is
    not yet discovered, the service call raises RuntimeError.  Once the
    scan engine has processed the injected packets, the call succeeds
    and the function returns True.

    Replaces ``ctx.wait(5, "for scan engine to process")`` followed by
    a bare ``accept_discovered_device`` call — typically returns in
    1-2s once the scan engine has processed the packet, instead of
    sleeping the full 5s.

    :returns: True if the device was discovered and accepted, False on
        timeout.
    """
    import time as _time

    deadline = _time.monotonic() + timeout
    while _time.monotonic() < deadline:
        try:
            call_service(
                token,
                "ramses_cc",
                "accept_discovered_device",
                {"device_id": device_id},
            )
            return True  # success — device was discovered and accepted
        except RuntimeError:
            pass  # not discovered yet — retry
        _time.sleep(interval)
    return False


def wait_for_entity_state(
    token: str,
    entity_id: str,
    *,
    expected: str | None = None,
    not_none: bool = False,
    timeout: int = 15,
) -> bool:
    """Wait until an entity state matches a condition.

    :param expected: If given, wait until ``state == expected``.
    :param not_none: If True, wait until the entity exists and state is not None.

    Replaces ``wait(5, "for entity state write")`` / ``wait(3, "for 1260 to process")``
    — typically returns in 1-2s once HA has processed the state update.
    """

    def _check() -> bool:
        req = urllib.request.Request(
            f"{get_current_instance().ha_url}/api/states/{entity_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        try:
            resp = urllib.request.urlopen(req, timeout=5)
            state = json.loads(resp.read()).get("state")
        except urllib.error.HTTPError:
            return False  # 404 = entity not yet created
        except Exception:
            return False
        if expected is not None:
            return state == expected
        if not_none:
            return state is not None
        return True  # entity exists

    return wait_for(
        _check,
        timeout=timeout,
        interval=1,
        msg=f"for {entity_id} state"
        + (f" == {expected!r}" if expected else " to be set"),
        floor=5.0,
    )


def entity_state(token: str, entity_id: str) -> str | None:
    """Return the current state of *entity_id*, or None when not found.

    ``"unavailable"``/``"unknown"`` are ordinary states; None means the
    entity does not exist in the state machine at all (404) — e.g. it was
    removed by a config-entry unload.
    """
    req = urllib.request.Request(
        f"{get_current_instance().ha_url}/api/states/{entity_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        resp = urllib.request.urlopen(req, timeout=5)
        return json.loads(resp.read()).get("state")
    except urllib.error.HTTPError:
        return None
    except Exception:
        return "err"  # transient — not evidence of an unload


def wait_for_entity_reload_cycle(
    token: str,
    entity_id: str,
    *,
    timeout: int = 25,
) -> bool:
    """Wait until *entity_id* disappears or goes unavailable.

    Discriminating evidence that a ramses_cc reload actually *happened*:
    when the config entry unloads, its entities are removed from the
    state machine (404) or go ``unavailable``.  Polling the stored schema
    cannot make this distinction — options land in ``.storage`` whether
    or not the reload ran — so a suppressed reload (ramses_cc issue 1513,
    a stale ``suppress_reload`` credit swallowing the listener) is
    invisible to schema checks but fails this one.

    Must be called immediately after the write that should trigger the
    reload, and only when the entity was available before the write.
    Polls at 0.5s because the unavailable window is a few seconds.
    """

    def _gone() -> bool:
        # Removal (None) is certain evidence of an unload; "unavailable"
        # is the transient teardown state observed in practice.  "unknown"
        # is an ordinary sensor state and proves nothing.
        state = entity_state(token, entity_id)
        return state is None or state == "unavailable"

    return wait_for(
        _gone,
        timeout=timeout,
        interval=0.5,
        msg=f"for {entity_id} to unload (reload evidence)",
    )


async def get_persistent_notifications(token: str) -> list:
    """Get all persistent notifications from the HA websocket API.

    Returns a list of notification dicts (notification_id, title, message).
    Uses the websocket API because the REST /api/states endpoint does not
    expose persistent notifications in recent HA versions.
    """
    return await ws_send(token, {"type": "persistent_notification/get"})


def get_entity_attributes(token: str, device_id: str, prefix: str = "") -> dict:
    """Get the state attributes for an entity associated with a device.

    :param device_id: The ramses device ID (e.g. "32:150000")
    :param prefix: Optional entity-type prefix (e.g. "fan_", "remote_")
    :return: The attributes dict, or empty dict if entity not found.
    """
    entities = get_entities(token)
    entity = find_entity_for_device(entities, device_id, prefix=prefix)
    if entity is None:
        return {}
    return entity.get("attributes", {})


def grep_ha_log(pattern: str, since_lines: int = 0) -> list[str]:
    """Grep the HA log inside the ha-sim container for a pattern.

    :param pattern: Extended regex to search for (case-insensitive, -iE).
    :param since_lines: If >0, only search the last N lines of the log.
    :return: List of matching log lines (stripped).
    """
    inst = get_current_instance()
    if since_lines > 0:
        cmd = [
            "docker",
            "exec",
            inst.name,
            "bash",
            "-c",
            f"tail -n {since_lines} /config/home-assistant.log | grep -iE '{pattern}'",
        ]
    else:
        cmd = ["docker", "exec", inst.name, "grep", "-iE", pattern]
        cmd += ["/config/home-assistant.log"]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=10,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def docker_exec_python(code: str, timeout: int = 30, retries: int = 2) -> dict:
    """Run Python code inside the ha-sim container and return the result.

    The code must print a JSON line to stdout (typically via ``json.dumps``).
    This is used by structural recipes that need to inspect ramses_rf/ramses_tx
    internals (CommandDTO, PacketDTO, load_fan, etc.) which are only available
    in the container's newer ramses_rf installation.

    Retries up to ``retries`` times on failure (transient container issues
    under parallel load).

    :param code: Python source code to execute inside the container.
    :param timeout: Timeout in seconds.
    :param retries: Number of retry attempts on failure.
    :return: Parsed JSON dict from stdout, or ``{"error": "..."}`` on failure.
    """
    cmd = [
        "docker",
        "exec",
        get_current_instance().name,
        "python3",
        "-c",
        code,
    ]
    last_error: str = ""
    for attempt in range(retries + 1):
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            if result.returncode != 0:
                last_error = result.stderr.strip()[:500]
                if attempt < retries:
                    import time as _time

                    _time.sleep(1)
                    continue
                return {"error": last_error}
            # The code should print exactly one JSON line
            for line in result.stdout.strip().splitlines():
                line = line.strip()
                if line.startswith("{"):
                    return json.loads(line)
            return {"error": f"no JSON in stdout: {result.stdout[:200]}"}
        except subprocess.TimeoutExpired:
            last_error = "timeout"
            if attempt < retries:
                import time as _time

                _time.sleep(1)
                continue
            return {"error": "timeout"}
        except (json.JSONDecodeError, Exception) as e:
            last_error = str(e)[:200]
            if attempt < retries:
                import time as _time

                _time.sleep(1)
                continue
            return {"error": last_error}
    return {"error": last_error}


def container_log_timestamp() -> str:
    """Return the current time inside the container as an ISO timestamp.

    Use as a baseline for :func:`log_lines_since` — both run on the
    container clock, so the comparison is consistent.

    :return: ISO-8601 timestamp with microsecond precision, or ``""``
        on failure.
    """
    result = docker_exec_python(
        """
import json
from datetime import datetime
print(json.dumps({"ts": datetime.now().isoformat(timespec="microseconds")}))
"""
    )
    return str(result.get("ts", ""))


def log_lines_since(filename_glob: str, since_ts: str) -> list[str]:
    """Return log lines timestamped at/after ``since_ts``.

    Scans every file in ``/config`` matching ``filename_glob`` (e.g.
    ``"packet_log.log*"`` or ``"home-assistant.log*"``), so a log rotation
    between the baseline and the check cannot hide freshly written lines.
    Both the packet-log (``2026-09-22T20:16:08.254015``) and HA log
    (``2026-09-22 20:13:23.643``) timestamp formats are recognised.

    Returns an empty list when ``since_ts`` is empty (baseline failed) —
    fail closed rather than silently matching stale lines.

    :param filename_glob: Glob for the log file(s), relative to /config.
    :param since_ts: ISO-8601 baseline timestamp (container clock).
    :return: Matching log lines.
    """
    if not since_ts:
        return []
    result = docker_exec_python(
        f"""
import json
import re
from datetime import datetime
from pathlib import Path
since = datetime.fromisoformat({since_ts!r})
ts_re = re.compile(
    r"^(\\d{{4}}-\\d{{2}}-\\d{{2}}[T ]\\d{{2}}:\\d{{2}}:\\d{{2}}(?:\\.\\d+)?"
    r"(?:[+-]\\d{{2}}:?\\d{{2}}|Z)?)"
)
lines = []
# Logs live either directly in /config or in the configured log dir
# (/config/ramses_rf_logs since ramses_cc 128c1be5, issue 1205).
# Deliberately not rglob: /config/ramses_rf is the source bind mount and
# its packet_log.log contains local test traffic, not HA's.
for root in ("/config", "/config/ramses_rf_logs"):
    for p in Path(root).glob({filename_glob!r}):
        try:
            lines += p.read_text().splitlines()
        except OSError:
            pass
matched = []
for ln in lines:
    m = ts_re.match(ln)
    if not m:
        continue
    ts = datetime.fromisoformat(m.group(1))
    if ts.tzinfo is not None:
        # packet_log lines are tz-aware UTC; normalise to container-local
        # naive so they compare with the baseline and HA-log timestamps
        ts = ts.astimezone().replace(tzinfo=None)
    if ts >= since:
        matched.append(ln)
print(json.dumps({{"lines": matched}}))
"""
    )
    return list(result.get("lines", []))


# ---------------------------------------------------------------------------
# Container lifecycle helpers
# ---------------------------------------------------------------------------
def is_ha_ready() -> bool:
    """Check if the ha-sim HA API is responding (event-driven startup wait).

    HA's /api/ endpoint returns 401 (Unauthorized) when the server is
    running but no auth token is provided.  Any HTTP response (even
    401) means the server is up — a connection refused means it's not.
    """
    try:
        req = urllib.request.Request(get_current_instance().ha_url + "/api/")
        urllib.request.urlopen(req, timeout=5)
        return True  # 200 (rare for /api/ without auth)
    except urllib.error.HTTPError as e:
        # 401 Unauthorized means HA is running (just needs auth)
        return e.code in (200, 401, 403)
    except Exception:
        return False  # connection refused = not ready yet


_probe_tokens: dict[str, str] = {}


def _probe_token() -> str | None:
    """Return a cached long-lived token for readiness probes."""
    ha_url = get_current_instance().ha_url
    token = _probe_tokens.get(ha_url)
    if token is None:
        try:
            token = get_token()
        except Exception:
            return None
        _probe_tokens[ha_url] = token
    return token


def is_ramses_cc_loaded() -> bool:
    """Check if ramses_cc is loaded and its schema is populated.

    During a cold start (docker restart), the schema is empty until
    ramses_cc's ``async_setup_entry`` completes and writes the learned
    schema.  During a profile reload, the schema is briefly cleared
    (unload) and then repopulated (reload).  In both cases, a non-empty
    schema indicates ramses_cc is loaded and ready.

    A non-empty persisted schema alone is not sufficient: it stays
    populated while the entry is mid-reload, and the domain services are
    unregistered on unload and only re-registered at the end of
    ``async_setup_entry``.  Service calls made in that window get HTTP
    400 "service not found", so also require ``remove_device`` (an
    unconditionally registered service) to be present.
    """
    if not get_schema():
        return False

    token = _probe_token()
    if not token:
        return False
    try:
        req = urllib.request.Request(
            get_current_instance().ha_url + "/api/services",
            headers={"Authorization": f"Bearer {token}"},
        )
        domains = json.loads(urllib.request.urlopen(req, timeout=10).read())
    except urllib.error.HTTPError as e:
        if e.code == 401:  # token expired mid-run — refresh next poll
            _probe_tokens.pop(get_current_instance().ha_url, None)
        return False
    except Exception:
        return False
    for domain in domains:
        if domain.get("domain") == "ramses_cc":
            return "remove_device" in (domain.get("services") or {})
    return False


def is_ramses_extras_ready() -> bool:
    """Check if ramses_extras device simulator is fully ready.

    During a cold start, ramses_extras takes ~60s to load after HA is
    ready.  The ``device_simulator`` websocket commands are only
    available once ramses_extras' websocket_integration setup completes,
    and the simulator itself is only ready after "Device Simulator
    marked as ready" is logged.  Checking only for the WS integration
    line is insufficient — the simulator may still return
    ``not_ready`` for profile load commands.

    Uses ``--tail 80`` to only check recent logs (after a restart,
    the full log history still contains stale "ready" lines from the
    previous run).
    """
    inst = get_current_instance()
    # Scope the scan to this container's current boot so a stale "ready"
    # line from before a docker restart cannot match.  Read the HA log
    # FILES (home-assistant.log*) — not ``docker logs``: under DEBUG log
    # volume the json-file driver rotates stdout constantly, so the
    # boot-time ready line scrolls out of docker's buffer within seconds
    # and the probe can never see it.  The rotated .log.1 file still
    # carries it, and log_lines_since scans both.
    started = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.StartedAt}}", inst.name],
        capture_output=True,
        text=True,
        timeout=15,
    ).stdout.strip()
    since = ""
    if started:
        # docker StartedAt is UTC RFC3339; HA log timestamps are
        # container-local — convert inside the container to stay tz-correct.
        conv = docker_exec_python(
            f"""
import json
from datetime import datetime
print(json.dumps({{"ts": datetime.fromisoformat(
    {started!r}.replace("Z", "+00:00")).astimezone().replace(
        tzinfo=None).isoformat()}}))
"""
        )
        since = str(conv.get("ts", ""))
    logs = log_lines_since("home-assistant.log*", since)
    # "Device Simulator marked as ready" fires after both the WS
    # integration AND the simulator's own setup complete (config profile
    # store, ramses_cc isolation, etc).  Checking for just this line is
    # sufficient — it's the last step in the startup sequence.  The
    # "profile load complete - marked as ready" variant covers simulator
    # instances that mark readiness on first profile load instead.
    return any(
        "Device Simulator" in line and "marked as ready" in line for line in logs
    )


def clear_cached_state(
    log_monitor: Any = None,
    label: str = "",
) -> None:
    """Stop ha-sim, delete .storage/ramses_cc + ramses.db, clear CONF_SCHEMA.

    This is the shared clean-slate pattern used by R34, R37, R38 (and
    any recipe that needs to eliminate cached state from previous tests).

    1. ``capture_before_restart`` (if log_monitor given) to save logs.
    2. ``docker stop <instance>``
    3. Delete ``.storage/ramses_cc`` (client state cache).
    4. Delete ``ramses.db`` (message database — replays old packets).
    5. Clear CONF_SCHEMA from ``core.config_entries`` (config entry options).
    6. ``docker start <instance>`` (caller then waits for readiness).
    """
    import os

    inst = get_current_instance()
    if log_monitor is not None:
        log_monitor.capture_before_restart(label)

    subprocess.run(["docker", "stop", inst.name], capture_output=True)
    time.sleep(2)

    # Delete .storage/ramses_cc (client state cache)
    storage_path = f"{inst.storage_path}/ramses_cc"
    if os.path.exists(storage_path):
        os.remove(storage_path)

    # Delete ramses.db (message database — replays old packets)
    for db_path in (
        f"{inst.config_dir}/ramses.db",
        f"{inst.config_dir}/ramses_rf/ramses.db",
    ):
        if os.path.exists(db_path):
            os.remove(db_path)

    # Clear CONF_SCHEMA from core.config_entries (config entry options).
    # The file is root-owned inside the container, so we can't edit it
    # directly from the host.  The container is stopped, so docker exec
    # won't work either.  Use a temporary python container with the config
    # volume mounted to modify the file.
    ce_path_host = f"{inst.storage_path}/core.config_entries"
    if os.path.exists(ce_path_host):
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{inst.config_dir}:/config",
                "python:3.12-slim",
                "python3",
                "-c",
                "import json; "
                "p='/config/.storage/core.config_entries'; "
                "d=json.load(open(p)); "
                "[e.get('options',{}).pop('schema',None) "
                "for e in d.get('data',{}).get('entries',[]) "
                "if e.get('domain')=='ramses_cc']; "
                "json.dump(d, open(p,'w')); "
                "print('Cleared CONF_SCHEMA')",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

    subprocess.run(["docker", "start", inst.name], capture_output=True)
