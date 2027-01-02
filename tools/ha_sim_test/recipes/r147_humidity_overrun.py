"""R147: humidity_control post-boost overrun end-to-end.

After a humidity boost ends on a neutral stop decision, the fan demand
must drop to the configured lower speed for the configured overrun
minutes instead of clearing immediately — the binary sensor stays on
with ``control_mode == "overrun"``, a 22F1 packet at the overrun speed
is emitted, and once the overrun timer expires the demand clears
(22F1 fan_auto) and the sensor turns off.

The bathroom area sensor carries per-area overrides
(``overrun_minutes``/``overrun_speed``) while the device-level entities
are set to different values — the fan_low packet proves the per-area
config wins over the device-level fallback.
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


def _write_extras_options(enable: bool) -> None:
    """Write humidity_control + sensor_control config into the sim's
    core.config_entries (container must be stopped)."""
    inst = get_current_instance()
    tmp_path = "/tmp/r147_core.config_entries.json"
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
                        # Per-area overrun overrides: the area config must
                        # win over the device-level entities (medium/1).
                        "overrun_minutes": 1,
                        "overrun_speed": "low",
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
    # The value is kept in the config entry: later recipes would get overruns.
    try:
        call_service(
            ctx.token,
            "number",
            "set_value",
            {"entity_id": "number.overrun_minutes_32_150000", "value": 0},
        )
    except Exception:  # noqa: BLE001 — best-effort cleanup
        pass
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


class R147HumidityOverrun(Recipe):
    id = "R147"
    seq = 1470
    title = "humidity_control post-boost overrun (fan at lower speed)"
    tags = ("humidity", "humidity_control", "overrun")

    async def run(self, ctx: RecipeContext) -> None:
        """Verify the post-boost overrun timer end to end."""
        ctx.log_section("Recipe 147: humidity overrun")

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
            # --- find the overrun entities -------------------------------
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
            speed_eid = next(
                (
                    s["entity_id"]
                    for s in all_states
                    if s["entity_id"].startswith("select.overrun_speed")
                ),
                None,
            )
            ctx.check(
                "overrun entities created",
                minutes_eid is not None and speed_eid is not None,
                f"minutes={minutes_eid} speed={speed_eid}",
            )
            if minutes_eid is None or speed_eid is None:
                return

            # Device-level fallback values — the bathroom area config
            # (low/1min) must override the medium speed configured here.
            call_service(
                ctx.token,
                "number",
                "set_value",
                {"entity_id": minutes_eid, "value": 1},
            )
            call_service(
                ctx.token,
                "select",
                "select_option",
                {"entity_id": speed_eid, "option": "medium"},
            )

            # --- seed sensors: indoor wetter than outdoor (no veto) ------
            _set_entity_state(ctx.token, _FAN_IN_TEMP, "21.0")
            _set_entity_state(ctx.token, _FAN_IN_HUM, "50.0")
            _set_entity_state(ctx.token, _FAN_OUT_TEMP, "10.0")
            _set_entity_state(ctx.token, _FAN_OUT_HUM, "60.0")
            _set_entity_state(
                ctx.token,
                _BATH_TEMP,
                "22.0",
                {"device_class": "temperature", "unit_of_measurement": "°C"},
            )
            _set_entity_state(
                ctx.token,
                _BATH_HUM,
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

            # --- trigger the boost ----------------------------------------
            # Take the TX baseline before the trigger: the 22F1 demand can
            # be emitted by the very evaluation this state change kicks off.
            hgi_id = get_current_instance().hgi_id
            tx_baseline_high = container_log_timestamp()
            _set_entity_state(
                ctx.token,
                _BATH_HUM,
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
                msg="for dehumidifying on high bathroom RH",
                floor=30.0,
            )
            ctx.check(
                "dehumidify boost activates on high bathroom RH",
                boosted,
                f"state={(_get_state(ctx.token, _DEHUMIDIFYING) or {}).get('state')}",
            )
            if not boosted:
                return

            # fan_high packet evidence (Orcon 22F1 high = payload 000307)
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

            # --- recover: boost must transition into overrun --------------
            tx_baseline_overrun = container_log_timestamp()
            _set_entity_state(
                ctx.token,
                _BATH_HUM,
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

            low_sent = wait_for(
                lambda: any(
                    f" I --- {hgi_id} 32:150000 --:------ 22F1 003 000107" in line
                    for line in log_lines_since("packet_log.log*", tx_baseline_overrun)
                ),
                timeout=60,
                interval=3,
                msg="for fan_low 22F1 packet",
                floor=5.0,
            )
            ctx.check(
                "fan_low 22F1 command sent during overrun (area override wins)",
                low_sent,
                "no 22F1 000107 in packet log",
            )

            # The binary sensor exposes the active overrun speed
            state_attrs = (_get_state(ctx.token, _DEHUMIDIFYING) or {}).get(
                "attributes", {}
            )
            ctx.check(
                "overrun_speed attribute reflects the per-area speed",
                state_attrs.get("overrun_speed") == "fan_low",
                f"overrun_speed={state_attrs.get('overrun_speed')}",
            )

            # --- wait out the 1-minute overrun timer ----------------------
            def _overrun_ended() -> bool:
                nudge["v"] = 50.1 if nudge["v"] == 50.0 else 50.0
                _set_entity_state(ctx.token, _FAN_IN_HUM, str(nudge["v"]))
                return (_get_state(ctx.token, _DEHUMIDIFYING) or {}).get(
                    "state"
                ) == "off"

            ended = wait_for(
                _overrun_ended,
                timeout=150,
                interval=4,
                msg="for overrun timer to expire",
                floor=65.0,
            )
            ctx.check(
                "dehumidifying turns off when the overrun timer expires",
                ended,
                f"state={(_get_state(ctx.token, _DEHUMIDIFYING) or {}).get('state')}",
            )

            auto_sent = any(
                f" I --- {hgi_id} 32:150000 --:------ 22F1 003 000407" in line
                for line in log_lines_since("packet_log.log*", tx_baseline_overrun)
            )
            ctx.check(
                "fan_auto 22F1 command sent after overrun ends",
                auto_sent,
                "no 22F1 000407 in packet log",
            )
        finally:
            _restore(ctx)
