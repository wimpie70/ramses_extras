"""R148: per-area overruns run independently and step down in order.

Two areas (bathroom, kitchen) trigger the same boost.  The bathroom
overruns at low speed for 2 minutes, the kitchen at medium for 1 minute
— the device-level entities stay at their defaults (minutes 0), so all
overrun behaviour comes from the per-area configuration.  The arbiter
must resolve the concurrent demands highest-speed-first and step the
fan down as each area timer expires:

    boost (fan_high) → overrun: fan_medium (both areas)
    → kitchen expires after ~1 min: fan_low (bathroom only)
    → bathroom expires after ~2 min: fan_auto, sensor off

The ordered 22F1 packet sequence (medium before low before auto) and
the ``overrun_speed`` attribute transitions are the evidence.
"""

import json
import subprocess
import time
import urllib.request

from ..base import Recipe, RecipeContext
from ..const import FAN
from ..helpers import (
    call_service,
    container_log_timestamp,
    get_current_instance,
    is_ha_running,
    load_profile_yaml,
    log_lines_since,
    wait_for,
    wait_for_ramses_cc_loaded,
    wait_for_ramses_extras_ready,
    wait_for_schema_populated,
    wait_for_transport_ready,
    ws_send,
)
from ..profile import minimal_hvac_yaml

_BATH_TEMP = "sensor.sim_bathroom_temp"
_BATH_HUM = "sensor.sim_bathroom_humidity"
_KITCH_TEMP = "sensor.sim_kitchen_temp"
_KITCH_HUM = "sensor.sim_kitchen_humidity"
_FAN_IN_TEMP = "sensor.fan_32_150000_indoor_temperature"
_FAN_IN_HUM = "sensor.fan_32_150000_indoor_humidity"
_FAN_OUT_TEMP = "sensor.fan_32_150000_outdoor_temperature"
_FAN_OUT_HUM = "sensor.fan_32_150000_outdoor_humidity"
_DEHUMIDIFY_SWITCH = "switch.dehumidify_32_150000"
_DEHUMIDIFYING = "binary_sensor.dehumidifying_active_32_150000"


def _set_entity_state(
    token: str, entity_id: str, state: str, attributes: dict | None = None
) -> None:
    """Create/overwrite a state via the REST API (sim-only fake sensors)."""
    url = f"{get_current_instance().ha_url}/api/states/{entity_id}"
    body = json.dumps({"state": state, "attributes": attributes or {}}).encode()
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    urllib.request.urlopen(req, timeout=15).read()


def _get_state(token: str, entity_id: str) -> dict | None:
    """GET /api/states/<entity_id> → {state, attributes} or None."""
    url = f"{get_current_instance().ha_url}/api/states/{entity_id}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=10).read())
    except Exception:
        return None


def _dump_dehumidify_states(token: str) -> str:
    """Diagnostic: all binary_sensor states mentioning 'dehumidify'."""
    url = f"{get_current_instance().ha_url}/api/states"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        states = json.loads(urllib.request.urlopen(req, timeout=10).read())
    except Exception as exc:
        return f"<states query failed: {exc}>"
    rows = []
    for st in states:
        if "dehumidify" in st.get("entity_id", ""):
            attrs = st.get("attributes", {})
            rows.append(
                f"{st['entity_id']}: state={st.get('state')} "
                f"overrun_speed={attrs.get('overrun_speed')} "
                f"control_mode={attrs.get('control_mode')} "
                f"overrun_areas={attrs.get('overrun_areas')} "
                f"last_changed={st.get('last_changed')}"
            )
    return " | ".join(rows) or "<no dehumidify entities found>"


def _write_extras_options(enable: bool) -> None:
    """Write humidity_control + sensor_control config into the sim's
    core.config_entries (container must be stopped)."""
    inst = get_current_instance()
    tmp_path = "/tmp/r148_core.config_entries.json"
    subprocess.run(
        [
            "docker",
            "cp",
            f"{inst.name}:/config/.storage/core.config_entries",
            tmp_path,
        ],
        check=True,
        timeout=30,
    )
    with open(tmp_path) as fh:
        doc = json.load(fh)
    for entry in doc["data"]["entries"]:
        if entry["domain"] == "ramses_cc" and enable:
            cc_schema = entry.setdefault("options", {}).setdefault("schema", {})
            fan_entry = cc_schema.setdefault("32:150000", {})
            if isinstance(fan_entry, dict):
                fan_entry["_class"] = "FAN"
                fan_entry.setdefault("remotes", ["37:170000"])
            rem_entry = cc_schema.setdefault("37:170000", {})
            if isinstance(rem_entry, dict):
                rem_entry.setdefault("_class", "REM")
            continue
        if entry["domain"] != "ramses_extras":
            continue
        opts = entry.setdefault("options", {})
        data = entry.setdefault("data", {})
        for store in (opts, data):
            enabled = store.setdefault("enabled_features", {})
            enabled["humidity_control"] = enable
            enabled["sensor_control"] = enable
            matrix = store.setdefault("device_feature_matrix", {}).setdefault(
                "32:150000", {}
            )
            matrix["humidity_control"] = enable
            matrix["sensor_control"] = enable
        root = opts.setdefault("ramses_extras", {})
        root.setdefault("enabled_features", {})["humidity_control"] = enable
        root.setdefault("enabled_features", {})["sensor_control"] = enable
        devices = (
            root.setdefault("features", {})
            .setdefault("sensor_control", {})
            .setdefault("devices", {})
        )
        if enable:
            devices["32:150000"] = {
                "sources": {},
                "aggregation": "max",
                "area_sensors": [
                    {
                        "area_id": "bathroom",
                        "enabled": True,
                        "temperature_entity": _BATH_TEMP,
                        "humidity_entity": _BATH_HUM,
                        "trigger_on_high_humidity": True,
                        "spike_rise_percent": 90.0,
                        "spike_window_minutes": 5,
                        "check_interval_minutes": 1,
                        # Long, slow overrun — outlives the kitchen's
                        "overrun_minutes": 2,
                        "overrun_speed": "low",
                    },
                    {
                        "area_id": "kitchen",
                        "enabled": True,
                        "temperature_entity": _KITCH_TEMP,
                        "humidity_entity": _KITCH_HUM,
                        "trigger_on_high_humidity": True,
                        "spike_rise_percent": 90.0,
                        "spike_window_minutes": 5,
                        "check_interval_minutes": 1,
                        # Short, faster overrun — expires first
                        "overrun_minutes": 1,
                        "overrun_speed": "medium",
                    },
                ],
            }
        else:
            devices.pop("32:150000", None)
    with open(tmp_path, "w") as fh:
        json.dump(doc, fh)
    for _attempt in range(2):
        subprocess.run(
            [
                "docker",
                "cp",
                tmp_path,
                f"{inst.name}:/config/.storage/core.config_entries",
            ],
            check=True,
            timeout=30,
        )
        with open(f"{inst.storage_path}/core.config_entries") as fh:
            written = json.load(fh)
        for entry in written["data"]["entries"]:
            if entry["domain"] != "ramses_extras":
                continue
            if (
                entry.get("data", {})
                .get("enabled_features", {})
                .get("humidity_control")
                is enable
            ):
                return
    raise RuntimeError(f"enabled_features write did not persist (enable={enable})")


def _restart_container(ctx: RecipeContext, *, stop_first: bool = False) -> None:
    """Restart ha-sim and wait for HA + ramses_cc + extras to be ready."""
    inst = get_current_instance()
    ctx.log_monitor.capture_before_restart()
    if stop_first:
        subprocess.run(["docker", "stop", inst.name], check=True, timeout=60)
        _write_extras_options(enable=True)
        subprocess.run(["docker", "start", inst.name], check=True, timeout=60)
    else:
        subprocess.run(["docker", "restart", inst.name], check=True, timeout=60)
    ctx.log_monitor.reset_baseline()

    t0 = time.monotonic()
    while time.monotonic() - t0 < 150:
        try:
            ctx.refresh_token()
        except Exception:  # noqa: BLE001 — API still restarting
            pass
        if is_ha_running(ctx.token):
            break
        time.sleep(2)

    wait_for_ramses_cc_loaded(timeout=90, msg="for ramses_cc after restart")
    wait_for_ramses_extras_ready(timeout=120)


def _restore(ctx: RecipeContext) -> None:
    """Restore the original extras options (stop → revert → start)."""
    inst = get_current_instance()
    try:
        call_service(
            ctx.token,
            "switch",
            "turn_off",
            {"entity_id": _DEHUMIDIFY_SWITCH},
        )
    except Exception:  # noqa: BLE001 — best-effort cleanup
        pass
    ctx.log_monitor.capture_before_restart()
    subprocess.run(["docker", "stop", inst.name], check=True, timeout=60)
    _write_extras_options(enable=False)
    subprocess.run(["docker", "start", inst.name], check=True, timeout=60)
    ctx.log_monitor.reset_baseline()
    wait_for_ramses_cc_loaded(timeout=90, msg="for ramses_cc after restore")


class R148MultiAreaOverrun(Recipe):
    id = "R148"
    seq = 1480
    title = "per-area overruns step down independently (arbiter resolution)"
    tags = ("humidity", "humidity_control", "overrun", "multi_area")

    async def run(self, ctx: RecipeContext) -> None:
        """Verify the post-boost overrun timer end to end."""
        ctx.log_section("Recipe 148: multi-area overrun")

        ctx.refresh_token()
        _restart_container(ctx, stop_first=True)
        ctx.refresh_token()

        try:
            await load_profile_yaml(ctx.token, minimal_hvac_yaml(), speed=0.01)
        except RuntimeError as err:
            ctx.check("HVAC profile loads", False, str(err)[:120])
            _restore(ctx)
            return
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        try:
            await ws_send(
                ctx.token,
                {
                    "type": ("ramses_extras/device_simulator/activate_profile_device"),
                    "device_id": FAN,
                },
            )
        except RuntimeError:
            pass
        wait_for_schema_populated(timeout=20)

        wait_for(
            lambda: (
                _get_state(ctx.token, _DEHUMIDIFY_SWITCH) is not None
                and _get_state(ctx.token, _DEHUMIDIFYING) is not None
            ),
            timeout=90,
            interval=3,
            msg="for humidity_control entities",
            floor=60.0,
        )
        entities_ready = (
            _get_state(ctx.token, _DEHUMIDIFY_SWITCH) is not None
            and _get_state(ctx.token, _DEHUMIDIFYING) is not None
        )
        ctx.check(
            "humidity_control entities created",
            entities_ready,
            f"missing {_DEHUMIDIFY_SWITCH}/{_DEHUMIDIFYING}",
        )
        if not entities_ready:
            _restore(ctx)
            return

        try:
            # --- the overrun entities must exist, but stay at defaults ---
            # (minutes 0): in this recipe all overrun behaviour must come
            # from the per-area configuration alone.
            states_url = f"{get_current_instance().ha_url}/api/states"
            req = urllib.request.Request(
                states_url, headers={"Authorization": f"Bearer {ctx.token}"}
            )
            all_states = json.loads(urllib.request.urlopen(req, timeout=15).read())
            minutes_eid = next(
                (
                    s["entity_id"]
                    for s in all_states
                    if s["entity_id"].startswith("number.overrun_minutes")
                ),
                None,
            )
            ctx.check(
                "overrun entities created",
                minutes_eid is not None,
                f"minutes={minutes_eid}",
            )
            if minutes_eid is None:
                return

            # --- seed sensors: indoor wetter than outdoor (no veto) ------
            _set_entity_state(ctx.token, _FAN_IN_TEMP, "21.0")
            _set_entity_state(ctx.token, _FAN_IN_HUM, "50.0")
            _set_entity_state(ctx.token, _FAN_OUT_TEMP, "10.0")
            _set_entity_state(ctx.token, _FAN_OUT_HUM, "60.0")
            for temp_eid, hum_eid in (
                (_BATH_TEMP, _BATH_HUM),
                (_KITCH_TEMP, _KITCH_HUM),
            ):
                _set_entity_state(
                    ctx.token,
                    temp_eid,
                    "22.0",
                    {"device_class": "temperature", "unit_of_measurement": "\u00b0C"},
                )
                _set_entity_state(
                    ctx.token,
                    hum_eid,
                    "50.0",
                    {"device_class": "humidity", "unit_of_measurement": "%"},
                )

            wait_for(
                lambda: (
                    (
                        _get_state(
                            ctx.token, "sensor.indoor_absolute_humidity_32_150000"
                        )
                        or {}
                    ).get("state")
                    not in (None, "unavailable", "unknown")
                ),
                timeout=30,
                interval=2,
                msg="for indoor_abs to compute",
                floor=5.0,
            )

            call_service(
                ctx.token,
                "switch",
                "turn_on",
                {"entity_id": _DEHUMIDIFY_SWITCH},
            )
            time.sleep(3)

            # --- trigger the boost in BOTH areas --------------------------
            hgi_id = get_current_instance().hgi_id
            tx_baseline_high = container_log_timestamp()
            for hum_eid in (_BATH_HUM, _KITCH_HUM):
                _set_entity_state(
                    ctx.token,
                    hum_eid,
                    "80.0",
                    {"device_class": "humidity", "unit_of_measurement": "%"},
                )
            time.sleep(3)

            nudge = {"v": 50.0}

            def _nudge_and_on() -> bool:
                nudge["v"] = 50.1 if nudge["v"] == 50.0 else 50.0
                _set_entity_state(ctx.token, _FAN_IN_HUM, str(nudge["v"]))
                return (_get_state(ctx.token, _DEHUMIDIFYING) or {}).get(
                    "state"
                ) == "on"

            boosted = wait_for(
                _nudge_and_on,
                timeout=120,
                interval=3,
                msg="for dehumidifying on high RH in both areas",
                floor=30.0,
            )
            ctx.check(
                "dehumidify boost activates with both areas humid",
                boosted,
                f"state={(_get_state(ctx.token, _DEHUMIDIFYING) or {}).get('state')}",
            )
            if not boosted:
                return

            high_sent = wait_for(
                lambda: any(
                    f" I --- {hgi_id} 32:150000 --:------ 22F1 003 000307" in line
                    for line in log_lines_since("packet_log.log*", tx_baseline_high)
                ),
                timeout=60,
                interval=3,
                msg="for fan_high 22F1 packet",
                floor=10.0,
            )
            ctx.check(
                "fan_high 22F1 command sent during boost",
                high_sent,
                "no 22F1 000307 in packet log",
            )

            # --- recover both areas: two overruns must start --------------
            tx_baseline_overrun = container_log_timestamp()
            for hum_eid in (_BATH_HUM, _KITCH_HUM):
                _set_entity_state(
                    ctx.token,
                    hum_eid,
                    "50.0",
                    {"device_class": "humidity", "unit_of_measurement": "%"},
                )
            time.sleep(3)

            def _nudge_and_overrun() -> bool:
                nudge["v"] = 50.1 if nudge["v"] == 50.0 else 50.0
                _set_entity_state(ctx.token, _FAN_IN_HUM, str(nudge["v"]))
                state = _get_state(ctx.token, _DEHUMIDIFYING) or {}
                return (
                    state.get("state") == "on"
                    and state.get("attributes", {}).get("control_mode") == "overrun"
                )

            in_overrun = wait_for(
                _nudge_and_overrun,
                timeout=120,
                interval=3,
                msg="for control_mode overrun after RH recovery",
                floor=30.0,
            )
            state_now = _get_state(ctx.token, _DEHUMIDIFYING) or {}
            ctx.check(
                "binary sensor stays on with control_mode=overrun after recovery",
                in_overrun,
                f"state={state_now.get('state')} "
                f"mode={state_now.get('attributes', {}).get('control_mode')}",
            )
            if not in_overrun:
                return

            # The kitchen overrun (medium) is the fastest — it must win first
            state_attrs = (_get_state(ctx.token, _DEHUMIDIFYING) or {}).get(
                "attributes", {}
            )
            ctx.check(
                "overrun_speed starts at fan_medium (highest concurrent speed)",
                state_attrs.get("overrun_speed") == "fan_medium",
                f"overrun_speed={state_attrs.get('overrun_speed')}",
            )

            # --- kitchen timer expires after ~1 min: step down to low -----
            def _stepped_down() -> bool:
                nudge["v"] = 50.1 if nudge["v"] == 50.0 else 50.0
                _set_entity_state(ctx.token, _FAN_IN_HUM, str(nudge["v"]))
                state = _get_state(ctx.token, _DEHUMIDIFYING) or {}
                attrs = state.get("attributes", {})
                # Bathroom overrun still runs — sensor stays on at low speed
                return (
                    state.get("state") == "on"
                    and attrs.get("control_mode") == "overrun"
                    and attrs.get("overrun_speed") == "fan_low"
                )

            # The kitchen timer fires a physical 60s after the overrun
            # started, and detection+checks consume a few seconds of that —
            # the floor must cover the full minute plus margin or the wait
            # times out just before the expiry write lands.
            stepped = wait_for(
                _stepped_down,
                timeout=150,
                interval=4,
                msg="for step-down to fan_low when the kitchen overrun expires",
                floor=75.0,
            )
            state_now = _get_state(ctx.token, _DEHUMIDIFYING) or {}
            detail = (
                f"state={state_now.get('state')} attrs="
                f"{state_now.get('attributes', {}).get('overrun_speed')}"
            )
            if not stepped:
                detail += f" || diag: {_dump_dehumidify_states(ctx.token)}"
            ctx.check(
                "fan steps down to fan_low when kitchen overrun expires",
                stepped,
                detail,
            )

            # --- bathroom timer expires after ~2 min: overrun ends ---------
            def _overrun_ended() -> bool:
                nudge["v"] = 50.1 if nudge["v"] == 50.0 else 50.0
                _set_entity_state(ctx.token, _FAN_IN_HUM, str(nudge["v"]))
                return (_get_state(ctx.token, _DEHUMIDIFYING) or {}).get(
                    "state"
                ) == "off"

            ended = wait_for(
                _overrun_ended,
                timeout=180,
                interval=4,
                msg="for the bathroom overrun timer to expire",
                floor=80.0,
            )
            ctx.check(
                "dehumidifying turns off when the last overrun expires",
                ended,
                f"state={(_get_state(ctx.token, _DEHUMIDIFYING) or {}).get('state')}",
            )

            # --- ordered packet evidence: medium -> low -> auto ------------
            sequence: list[str] = []
            for line in log_lines_since("packet_log.log*", tx_baseline_overrun):
                marker = f" I --- {hgi_id} 32:150000 --:------ 22F1 003 "
                if marker in line:
                    sequence.append(line.split(marker, 1)[1][:6])

            def _first(payload: str) -> int | None:
                try:
                    return sequence.index(payload)
                except ValueError:
                    return None

            order_ok = (
                _first("000207") is not None
                and _first("000107") is not None
                and _first("000407") is not None
                and _first("000207") < _first("000107") < _first("000407")  # type: ignore[operator]
            )
            ctx.check(
                "22F1 packets step down in order: medium -> low -> auto",
                order_ok,
                f"sequence={sequence}",
            )

        finally:
            _restore(ctx)
