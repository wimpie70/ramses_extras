"""Home Assistant services exposed by the default feature.

The default feature is always enabled, and hosts common services used by cards
and other features (e.g. sending fan commands and managing 2411 parameters).
"""

from __future__ import annotations

import ast
import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

import probatio
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from ...const import DOMAIN
from ...framework.helpers import ramses_cc_api
from ...framework.helpers.fan_speed_arbiter import get_fan_speed_arbiter
from ...framework.helpers.override_release import (
    REVERT_EXTRAS_AUTO,
    REVERT_MODES,
    async_resume_feature_control,
    boost_release_delay,
    clear_source_zone_demands,
    get_override_release_manager,
)
from ...framework.helpers.ramses_commands import RamsesCommands, get_ramses_commands
from ...framework.helpers.zone_coordinator import get_zone_coordinator
from ...framework.helpers.zone_demand import DemandSource, get_zone_demand_registry

_LOGGER = logging.getLogger(__name__)

SVC_SEND_FAN_COMMAND = "send_fan_command"
SVC_SET_FAN_PARAMETER = "set_fan_parameter"
SVC_UPDATE_FAN_PARAMS = "update_fan_params"
SVC_GET_QUEUE_STATISTICS = "get_queue_statistics"
SVC_SET_ZONE_DEMAND = "set_zone_demand"
SVC_CLEAR_ZONE_DEMAND = "clear_zone_demand"
SVC_SET_ZONE_VETO = "set_zone_veto"
SVC_CLEAR_ZONE_VETO = "clear_zone_veto"
SVC_RUN_ZONE_ACTUATION = "run_zone_actuation"
SVC_CALIBRATE_ALL_VALVES = "calibrate_all_valves"
SVC_FORCE_ZONE_VENTILATION = "force_zone_ventilation"


async def async_setup_services(hass: HomeAssistant) -> None:
    async def _async_clear_feature_fan_demands(device_id: str) -> None:
        arbiter = get_fan_speed_arbiter(hass)
        for feature_id in ("humidity_control", "co2_control"):
            arbiter.clear_demand_state(device_id, feature_id=feature_id)

    def _normalize_id(value: object) -> str | None:
        if not isinstance(value, str):
            return None
        normalized = value.replace("_", ":").strip()
        return normalized if normalized else None

    def _observed_command_from_packet(code: object, payload: object) -> str | None:
        """Extract fan command from RAMSES packet.

        Handles both raw hex payload strings and pre-parsed dict payloads.
        """
        if not isinstance(code, str):
            return None

        normalized_code = code.strip().upper()

        # Handle dict payloads (from ramses_cc parsed messages)
        if isinstance(payload, dict):
            # For 22F1/22F3, look for fan_mode or similar keys
            if normalized_code == "22F1":
                fan_mode = (
                    payload.get("fan_mode")
                    or payload.get("FAN_MODE")
                    or payload.get("mode")
                    or payload.get("MODE")
                )
                mode_idx = payload.get("_mode_idx") or payload.get("_MODE_IDX")
                if fan_mode is not None:
                    fan_mode_s = str(fan_mode).strip().lower()
                    mode_by_name = {
                        "low": "fan_low",
                        "medium": "fan_medium",
                        "mid": "fan_medium",
                        "high": "fan_high",
                        "auto": "fan_auto",
                        "away": "fan_away",
                    }
                    result = mode_by_name.get(fan_mode_s)
                    if result:
                        return result

                    mode_by_idx = {
                        "01": "fan_low",
                        "02": "fan_medium",
                        "03": "fan_high",
                        "04": "fan_auto",
                        "00": "fan_away",
                    }
                    result = mode_by_idx.get(str(fan_mode).strip())
                    if result:
                        return result

                if mode_idx is not None:
                    mode_by_idx = {
                        "01": "fan_low",
                        "02": "fan_medium",
                        "03": "fan_high",
                        "04": "fan_auto",
                        "00": "fan_away",
                    }
                    result = mode_by_idx.get(str(mode_idx).strip())
                    if result:
                        return result
                # Also check for speed-related keys
                speed = (
                    payload.get("speed")
                    or payload.get("SPEED")
                    or payload.get("fan_speed")
                    or payload.get("FAN_SPEED")
                )
                if speed:
                    speed_map = {
                        "low": "fan_low",
                        "medium": "fan_medium",
                        "high": "fan_high",
                        "auto": "fan_auto",
                        "away": "fan_away",
                    }
                    result = speed_map.get(str(speed).lower())
                    if result:
                        return result
            if normalized_code == "22F3":
                minutes = payload.get("minutes") or payload.get("MINUTES")
                if isinstance(minutes, (int, float)) and minutes > 0:
                    return f"fan_timer_{int(minutes)}min"
            return None

        # Handle list payloads (for fan codes like 12A0, 31DA)
        if isinstance(payload, list):
            if payload and isinstance(payload[0], dict):
                return _observed_command_from_packet(code, payload[0])
            return None

        # Handle string payloads (raw hex)
        if not isinstance(payload, str):
            return None

        normalized_payload = payload.strip().upper()

        if normalized_payload.startswith("{") and normalized_payload.endswith("}"):
            try:
                parsed = ast.literal_eval(payload)
            except Exception:
                parsed = None
            if isinstance(parsed, dict):
                return _observed_command_from_packet(code, parsed)

        if normalized_code == "22F1":
            # Payload format: 00 0X YY where X=speed (1-4), YY varies (04 or 07 seen)
            if len(normalized_payload) >= 6:
                speed_byte = normalized_payload[3:5]
                result = {
                    "01": "fan_low",
                    "02": "fan_medium",
                    "03": "fan_high",
                    "04": "fan_auto",
                    "00": "fan_away",
                }.get(speed_byte)
                if result:
                    return result
            # Fallback to full payload match for backward compatibility
            result = {
                "000107": "fan_low",
                "000207": "fan_medium",
                "000307": "fan_high",
                "000407": "fan_auto",
                "000007": "fan_away",
                "000104": "fan_low",
                "000204": "fan_medium",
                "000304": "fan_high",
                "000404": "fan_auto",
                "000004": "fan_away",
            }.get(normalized_payload)
            if result:
                return result
            return None

        if normalized_code == "22F3":
            result = {
                "00120F03040404": "fan_timer_15min",
                "00121E03040404": "fan_timer_30min",
                "00123C03040404": "fan_timer_60min",
            }.get(normalized_payload)
            if result:
                return result
            # Generic decode (ramses_rf HvacVentilationControlPayload):
            # byte1 = flags, byte2 = duration; flag 0x40 means the
            # duration is in hours rather than minutes.  Remote models
            # differ in the flags byte (e.g. 0x12 vs 0x02), so decode
            # instead of exact-matching whole payloads.
            if len(normalized_payload) >= 6:
                try:
                    flags = int(normalized_payload[2:4], 16)
                    minutes = int(normalized_payload[4:6], 16)
                except ValueError:
                    return None
                if flags & 0x40:
                    minutes *= 60
                if minutes > 0:
                    return f"fan_timer_{minutes}min"

        return None

    async def _async_apply_observed_remote_command(
        device_id: str,
        command: str,
        source_id: str,
        zone_id: str | None,
    ) -> None:
        _LOGGER.info(
            "REM command processing: device=%s command=%s rem=%s zone=%s",
            device_id,
            command,
            source_id,
            zone_id,
        )
        arbiter = get_fan_speed_arbiter(hass)
        demand_registry = get_zone_demand_registry(hass)
        release_mgr = get_override_release_manager(hass)

        def _get_binding_override_config() -> dict[str, Any]:
            """Return timeout/revert settings for this REM's binding."""
            config: dict[str, Any] = {
                "manual_timeout": 60,
                "revert_mode": REVERT_EXTRAS_AUTO,
                "revert_boost": REVERT_EXTRAS_AUTO,
            }
            from ...framework.helpers.remote_binding import (
                get_remote_binding_registry,
            )

            registry = get_remote_binding_registry(hass)
            config_manager = registry._get_config_manager()
            if config_manager is None:
                return config

            bindings = config_manager.get_fan_remote_bindings(device_id)
            normalized_source = source_id.replace("_", ":").strip()
            for binding in bindings:
                binding_rem_id = (
                    str(binding.get("rem_id") or "").replace("_", ":").strip()
                )
                if binding_rem_id != normalized_source:
                    continue
                timeout = binding.get("manual_timeout")
                # 0 = no timeout (persist until other demand)
                if isinstance(timeout, int) and timeout >= 0:
                    config["manual_timeout"] = timeout
                else:
                    # Legacy: check for override_timeout
                    legacy_timeout = binding.get("override_timeout")
                    if isinstance(legacy_timeout, int) and legacy_timeout > 0:
                        config["manual_timeout"] = legacy_timeout
                for key in ("revert_mode", "revert_boost"):
                    value = binding.get(key)
                    if value in REVERT_MODES:
                        config[key] = value
                break
            return config

        async def _async_apply_rem_zone_demand(
            target_zone_id: str, demand_command: str
        ) -> None:
            """Set a REM zone demand and run zone actuation."""
            _LOGGER.info(
                "Setting zone demand for REM: %s:%s = True",
                device_id,
                target_zone_id,
            )
            demand_registry.set_demand(
                device_id,
                target_zone_id,
                DemandSource.REM,
                True,
                metadata={"rem_id": source_id, "command": demand_command},
            )
            coordinator = get_zone_coordinator(hass, device_id)
            from ...framework.helpers.zones import get_zone_registry

            zone_registry = get_zone_registry(hass)
            zone_cfg = zone_registry.get_zone(device_id, target_zone_id)
            _LOGGER.info(
                "Zone config lookup: %s:%s -> %s",
                device_id,
                target_zone_id,
                zone_cfg,
            )
            if isinstance(zone_cfg, dict):
                zone_type = str(
                    zone_cfg.get("type") or zone_cfg.get("source_type") or ""
                ).strip()
                inlet_entity = zone_cfg.get("inlet_valve_entity")
                outlet_entity = zone_cfg.get("outlet_valve_entity")
                min_position = zone_cfg.get("min_position")
                max_position = zone_cfg.get("max_position")
                actuation_priority = zone_cfg.get("actuation_priority")

                _LOGGER.info(
                    "Configuring zone %s: type=%s inlet=%s outlet=%s min=%s max=%s",
                    target_zone_id,
                    zone_type,
                    inlet_entity,
                    outlet_entity,
                    min_position,
                    max_position,
                )

                coordinator.configure_zone(
                    zone_id=target_zone_id,
                    zone_type=zone_type or None,
                    inlet_valve_entity=str(inlet_entity).strip()
                    if isinstance(inlet_entity, str) and inlet_entity.strip()
                    else None,
                    outlet_valve_entity=str(outlet_entity).strip()
                    if isinstance(outlet_entity, str) and outlet_entity.strip()
                    else None,
                    min_position=int(min_position)
                    if isinstance(min_position, int)
                    else None,
                    max_position=int(max_position)
                    if isinstance(max_position, int)
                    else None,
                    is_controllable=True,
                    actuation_priority=int(actuation_priority)
                    if isinstance(actuation_priority, int)
                    else None,
                )
            else:
                _LOGGER.warning(
                    "Zone %s:%s not found in registry, using bare config",
                    device_id,
                    target_zone_id,
                )
                coordinator.configure_zone(target_zone_id)
            _LOGGER.debug("Running zone actuation cycle for %s", device_id)
            await coordinator.async_run_zone_actuation_cycle()

        if command == "fan_auto":
            release_mgr.cancel_release(device_id)
            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.clear_manual_override_state(device_id)
            await arbiter.async_commit_state(device_id, apply=False)
            clear_source_zone_demands(hass, device_id, DemandSource.REM)
            coordinator = get_zone_coordinator(hass, device_id)
            await coordinator.async_run_zone_actuation_cycle()
            await async_resume_feature_control(hass, device_id)
            return

        if command in {"fan_low", "fan_medium", "fan_high", "fan_boost"}:
            binding_cfg = _get_binding_override_config()
            timeout = binding_cfg["manual_timeout"]
            _LOGGER.info(
                "Applying REM speed command: %s for %s (zone=%s, timeout=%ss)",
                command,
                device_id,
                zone_id,
                timeout,
            )
            if timeout:
                release_mgr.schedule_release(
                    device_id,
                    timeout,
                    revert_mode=binding_cfg["revert_mode"],
                )
            else:
                release_mgr.cancel_release(device_id)
            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.set_manual_override_state(
                device_id,
                source_id=source_id,
                requested_speed=command,
                reason="manual_remote_command",
                metadata={"origin": "remote"},
            )
            await arbiter.async_commit_state(device_id, apply=False)

            clear_source_zone_demands(hass, device_id, DemandSource.REM)
            if zone_id:
                await _async_apply_rem_zone_demand(zone_id, command)
            else:
                _LOGGER.warning("No zone_id bound for REM command on %s", device_id)
            return

        if command == "fan_away":
            release_mgr.cancel_release(device_id)
            arbiter.set_extras_control_enabled(device_id, False)
            arbiter.clear_manual_override_state(device_id)
            await arbiter.async_commit_state(device_id, apply=False)
            clear_source_zone_demands(hass, device_id, DemandSource.REM)
            return

        if command.startswith("fan_timer_"):
            binding_cfg = _get_binding_override_config()
            delay = boost_release_delay(command)
            _LOGGER.info(
                "Applying REM timed boost: %s for %s (zone=%s, release=%ss)",
                command,
                device_id,
                zone_id,
                delay,
            )
            if delay is not None:
                release_mgr.schedule_release(
                    device_id,
                    delay,
                    revert_mode=binding_cfg["revert_boost"],
                )
            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.set_manual_override_state(
                device_id,
                source_id=source_id,
                requested_speed="fan_high",
                reason="manual_remote_boost",
                metadata={"origin": "remote", "boost": command},
            )
            await arbiter.async_commit_state(device_id, apply=False)
            clear_source_zone_demands(hass, device_id, DemandSource.REM)
            if zone_id:
                await _async_apply_rem_zone_demand(zone_id, command)
            return

    async def _async_handle_observed_remote_packet(
        src: object,
        dst: object,
        code: object,
        payload: object,
        verb: object = None,
    ) -> None:
        try:
            await _async_handle_observed_remote_packet_inner(
                src, dst, code, payload, verb
            )
        except Exception as e:
            _LOGGER.exception("Error handling observed remote packet: %s", e)

    async def _async_handle_observed_remote_packet_inner(
        src: object,
        dst: object,
        code: object,
        payload: object,
        verb: object = None,
    ) -> None:
        if isinstance(verb, str) and verb.strip().upper() == "RQ":
            return

        normalized_src = _normalize_id(src)
        normalized_dst = _normalize_id(dst)
        command = _observed_command_from_packet(code, payload)
        if not normalized_src or not normalized_dst or not command:
            return

        # Ignore echoes of commands we sent ourselves: outbound packets use
        # a spoofed bound-REM source address, so without this check our own
        # sends come back looking like external remote presses and would
        # register spurious manual overrides / disable extras control.
        commands = get_ramses_commands(hass)
        if commands.was_command_recently_sent(normalized_dst, command):
            return

        from ...framework.helpers.remote_binding import get_remote_binding_registry

        registry = get_remote_binding_registry(hass)

        # Get all REMs bound to this FAN for multi-remote support
        all_bound_rems = registry.get_all_rem_ids_for_fan(normalized_dst)

        # Record activity for diagnostics
        is_matched = normalized_src in all_bound_rems if all_bound_rems else False
        registry.record_remote_activity(
            rem_id=normalized_src,
            fan_id=normalized_dst,
            command=command,
            matched=is_matched,
        )

        domain_data = hass.data.setdefault(DOMAIN, {})
        recent = domain_data.setdefault("_fan_remote_last_seen", {})
        key = (normalized_dst, command)
        now = time.monotonic()
        last_seen = recent.get(key, 0.0)
        if now - last_seen < 1.5:
            return
        recent[key] = now

        # An echo of our own send can arrive with ANY source address (our
        # outbound packets spoof a bound REM) and may slip past the short
        # self-sent dedup when the echo is handled while the send is still
        # in flight.  The arbiter records every applied command just before
        # dispatch, so a matching recent application means this packet is
        # ours — dropping it prevents a spurious manual_override with no
        # release timer (issue 290).
        if command in {"fan_low", "fan_medium", "fan_high", "fan_auto"}:
            arbiter = get_fan_speed_arbiter(hass)
            if arbiter.was_recently_applied(normalized_dst, command):
                return

        if not is_matched:
            # The command did not come from a bound REM, but it can still
            # be user-initiated (remote.send_command, the HA fan entity,
            # an unbound remote).  Register it as a manual override so
            # extras automations do not immediately undo it (issue 216).
            await _async_maybe_apply_external_fan_command(
                normalized_src, normalized_dst, command
            )
            return

        bound_zone_id: str | None = None
        for binding in registry.get_bindings_for_fan(normalized_dst):
            if (
                str(binding.get("rem_id") or "").replace("_", ":").strip()
                != normalized_src
            ):
                continue
            zone_candidate = str(binding.get("zone_id") or "").strip()
            if zone_candidate:
                bound_zone_id = zone_candidate
            break

        await _async_apply_observed_remote_command(
            normalized_dst,
            command,
            normalized_src,
            bound_zone_id,
        )

    async def _async_maybe_apply_external_fan_command(
        src_id: str,
        device_id: str,
        command: str,
    ) -> None:
        """Treat an externally-originated fan command as a manual override.

        Packets reaching this point were not sent by a bound REM.  They can
        still be user-initiated: remote.send_command spoofs, the HA fan
        entity, unbound remotes, or other systems on the RF network.  Without
        a manual override, temp_control/humidity_control would re-send their
        own demand on the next evaluation and undo the user's command
        (issue 216).

        Echoes of our own speed commands are filtered out upstream in
        ``_async_handle_observed_remote_packet_inner`` (self-sent dedup
        plus the arbiter's recently-applied window).  Gateway-sourced
        packets (18:*) carrying non-speed commands are dropped here, and
        our own direct sends that are not tracked by the arbiter
        (fan_away, fan_timer_*) are additionally excluded, since their
        originating service call already updated the control state.
        """
        if device_id.startswith("18:"):
            return  # dst is a gateway, not a controllable FAN

        # Respect explicitly-disabled bindings: an REM the user disabled
        # in remote_binding must not create manual overrides either.
        from ...framework.helpers.remote_binding import get_remote_binding_registry

        manager = get_remote_binding_registry(hass)._get_config_manager()
        if manager is not None:
            for binding in manager.get_fan_remote_bindings(device_id):
                rem_id = str(binding.get("rem_id") or "").replace("_", ":").strip()
                if rem_id == src_id and not binding.get("enabled", True):
                    return

        arbiter = get_fan_speed_arbiter(hass)

        if src_id.startswith("18:") and command not in {
            "fan_low",
            "fan_medium",
            "fan_high",
            "fan_auto",
        }:
            # Gateway-sourced packet with a non-speed command — not a
            # user-initiated fan speed change.  Speed-command echoes of
            # our own sends are filtered upstream in
            # _async_handle_observed_remote_packet_inner.
            return

        _LOGGER.info(
            "External fan command observed: %s -> %s (%s); "
            "registering as manual override",
            src_id,
            device_id,
            command,
        )

        release_mgr = get_override_release_manager(hass)

        if command == "fan_auto":
            release_mgr.cancel_release(device_id)
            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.clear_manual_override_state(device_id)
            await arbiter.async_commit_state(device_id, apply=False)
            await async_resume_feature_control(hass, device_id)
            return

        if command in {"fan_low", "fan_medium", "fan_high", "fan_boost"}:
            release_mgr.cancel_release(device_id)
            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.set_manual_override_state(
                device_id,
                source_id=src_id,
                requested_speed=command,
                reason="manual_external_command",
                metadata={"origin": "external"},
            )
            await arbiter.async_commit_state(device_id, apply=False)
            return

        if command == "fan_away":
            release_mgr.cancel_release(device_id)
            arbiter.set_extras_control_enabled(device_id, False)
            arbiter.clear_manual_override_state(device_id)
            await arbiter.async_commit_state(device_id, apply=False)
            return

        if command.startswith("fan_timer_"):
            delay = boost_release_delay(command)
            if delay is not None:
                release_mgr.schedule_release(
                    device_id, delay, revert_mode=REVERT_EXTRAS_AUTO
                )
            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.set_manual_override_state(
                device_id,
                source_id=src_id,
                requested_speed="fan_high",
                reason="manual_external_boost",
                metadata={"origin": "external", "boost": command},
            )
            await arbiter.async_commit_state(device_id, apply=False)
            return

    def _schedule_observed_remote_packet(
        src: object,
        dst: object,
        code: object,
        payload: object,
        verb: object,
    ) -> None:
        def _create_task() -> None:
            hass.async_create_task(
                _async_handle_observed_remote_packet(src, dst, code, payload, verb)
            )

        # ramses_cc callbacks can run on a worker thread.
        # Schedule task creation safely on HA's event-loop thread.
        hass.loop.call_soon_threadsafe(_create_task)

    def _handle_remote_msg(msg: object, *args: object, **kwargs: object) -> None:
        # PacketDTO uses addr1/addr2 (str); Message uses src/dst (Address.id)
        src = getattr(msg, "addr1", None)
        if src is None:
            src = getattr(getattr(msg, "src", None), "id", None)
        dst = getattr(msg, "addr2", None)
        if dst is None:
            dst = getattr(getattr(msg, "dst", None), "id", None)
        code = getattr(msg, "code", None)
        payload = getattr(msg, "payload", None)
        verb = getattr(msg, "verb", None)
        _schedule_observed_remote_packet(
            src,
            dst,
            str(code) if code is not None else None,
            payload,
            str(verb) if verb is not None else None,
        )

    async def _async_attach_remote_listener(
        domain_data: dict[str, Any],
        commands: RamsesCommands,
        attempt: int = 0,
    ) -> None:
        """Attach the remote packet listener to the ramses_cc client.

        The coordinator's ``client`` is only created once its gateway
        has started, which can take tens of seconds during HA startup.
        A single-shot attach silently leaves physical remotes unable to
        overrule extras control for the whole session (issue 232), so
        retry until the handler is attached, the entry is unloaded, or
        the attempt budget runs out.
        """
        unsubs: list[Callable[[], None]] = domain_data.setdefault(
            "_fan_remote_listener_unsubs", []
        )
        if unsubs:
            return

        coordinator = await commands._get_ramses_cc_coordinator()
        client = getattr(coordinator, "client", None)
        if callable(getattr(client, "add_msg_handler", None)):
            try:
                msg_unsub = ramses_cc_api.add_msg_handler(
                    coordinator, _handle_remote_msg
                )
            except Exception as err:
                _LOGGER.debug("Remote listener attach failed: %s", err)
            else:
                if callable(msg_unsub):
                    unsubs.append(msg_unsub)
                    _LOGGER.info(
                        "Remote fan listener attached to ramses_cc (attempt %d)",
                        attempt + 1,
                    )
                    return

        if hass.data.get(DOMAIN) is not domain_data:
            return  # entry unloaded/reloaded: this domain_data is stale

        if attempt >= 120:
            # Give up after ~2 minutes; clear the flag so a later
            # services re-registration may try again.
            domain_data["_fan_remote_listener_started"] = False
            _LOGGER.warning(
                "Remote fan listener could not attach to ramses_cc "
                "after %d attempts; remote presses will not overrule "
                "extras control until services are re-registered",
                attempt + 1,
            )
            return

        def _retry() -> None:
            hass.async_create_task(
                _async_attach_remote_listener(domain_data, commands, attempt + 1)
            )

        hass.loop.call_later(1, _retry)

    async def _async_disable_temp_control(device_id: str, command: str) -> None:
        """Turn off the temp_control switch on an explicit manual takeover.

        The bypass buttons (fan_bypass_open / fan_bypass_close) and fan_away
        are explicit manual overrides: temp_control's whole job is to drive
        the bypass based on indoor/outdoor/supply temps, so when the user
        takes over the damper (or leaves the house) temp_control must stand
        down — otherwise it would re-send its own bypass command on the next
        re-evaluation and fight the user.

        For bypass commands this is the deterministic, explicit counterpart
        to temp_control's inferential "external bypass change" safety net
        (which exists for the case where the damper is moved by the physical
        button on the device or another integration, where no service call
        flows through here).

        Only turns the switch off if it currently exists and is on, so the
        common case of pressing a bypass button while temp_control is already
        off is a no-op.
        """
        switch_id = f"switch.temp_control_{device_id.replace(':', '_')}"
        switch_state = hass.states.get(switch_id)
        if switch_state is None or switch_state.state != "on":
            return
        try:
            await hass.services.async_call(
                "switch",
                "turn_off",
                {"entity_id": switch_id},
            )
            _LOGGER.info(
                "Manual %s for %s; turned temp_control off (switch %s)",
                command,
                device_id,
                switch_id,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning(
                "Failed to turn off temp_control switch %s after manual "
                "bypass command for %s: %s",
                switch_id,
                device_id,
                err,
            )

    async def _async_send_fan_command(call: ServiceCall) -> None:
        data = dict(call.data)
        device_id = data["device_id"]
        command = data["command"]
        arbiter = get_fan_speed_arbiter(hass)
        release_mgr = get_override_release_manager(hass)

        if command == "fan_auto":
            release_mgr.cancel_release(device_id)
            if arbiter.is_manual_override_active(device_id):
                arbiter.set_extras_control_enabled(device_id, True)
                arbiter.clear_manual_override_state(device_id)
                await arbiter.async_commit_state(device_id)
                await async_resume_feature_control(hass, device_id)
                return

            if arbiter.is_extras_control_enabled(device_id):
                arbiter.set_extras_control_enabled(device_id, False)
                arbiter.clear_manual_override_state(device_id)
                await arbiter.async_commit_state(device_id)
                return

            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.clear_manual_override_state(device_id)
            await arbiter.async_commit_state(device_id)
            await async_resume_feature_control(hass, device_id)
            return

        if command in {"fan_low", "fan_medium", "fan_high", "fan_boost"}:
            release_mgr.cancel_release(device_id)
            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.set_manual_override_state(
                device_id,
                source_id="default_service",
                requested_speed=command,
                reason="manual_card_command",
                metadata={"origin": "service"},
            )
            await _async_clear_feature_fan_demands(device_id)
            await arbiter.async_commit_state(device_id)
            return

        if command == "fan_away":
            release_mgr.cancel_release(device_id)
            arbiter.set_extras_control_enabled(device_id, False)
            arbiter.clear_manual_override_state(device_id)
            await arbiter.async_commit_state(device_id, apply=False)
            await _async_disable_temp_control(device_id, command)
            commands = get_ramses_commands(hass)
            await commands.send_command(device_id, command)
            return

        if command.startswith("fan_timer_"):
            arbiter.set_extras_control_enabled(device_id, True)
            arbiter.set_manual_override_state(
                device_id,
                source_id="default_service",
                requested_speed="fan_high",
                reason="manual_card_boost",
                metadata={"origin": "service", "boost": command},
            )
            await _async_clear_feature_fan_demands(device_id)
            await arbiter.async_commit_state(device_id, apply=False)
            delay = boost_release_delay(command)
            if delay is not None:
                release_mgr.schedule_release(
                    device_id, delay, revert_mode=REVERT_EXTRAS_AUTO
                )
            commands = get_ramses_commands(hass)
            await commands.send_command(device_id, command)
            return

        if command in {"fan_bypass_open", "fan_bypass_close"}:
            # Explicit manual bypass override from the card.  Stand
            # temp_control down so it doesn't fight the user's damper
            # position on its next re-evaluation.  fan_bypass_auto is
            # NOT handled here — it is the "give control back" gesture
            # and is covered by the resume path below.
            await _async_disable_temp_control(device_id, command)
            commands = get_ramses_commands(hass)
            await commands.send_command(device_id, command)
            return

        if command == "fan_bypass_auto":
            # "Give control back to the automation" gesture.  Resume
            # feature control so temp_control (and humidity/co2) can
            # re-evaluate and drive the bypass again.  This mirrors
            # fan_auto's behaviour for fan speed.
            await async_resume_feature_control(hass, device_id)
            commands = get_ramses_commands(hass)
            await commands.send_command(device_id, command)
            return

        commands = get_ramses_commands(hass)
        await commands.send_command(device_id, command)

    async def _async_set_fan_parameter(call: ServiceCall) -> None:
        data = dict(call.data)
        device_id = data["device_id"]
        param_id = str(data["param_id"]).upper()
        value = data["value"]
        from_id = data.get("from_id")

        commands = get_ramses_commands(hass)
        await commands.set_fan_param(
            device_id, param_id, value, from_id, context=call.context
        )

    async def _async_update_fan_params(call: ServiceCall) -> None:
        data = dict(call.data)
        device_id = data["device_id"]
        from_id = data.get("from_id")

        commands = get_ramses_commands(hass)
        await commands.update_fan_params(device_id, from_id, context=call.context)

    async def _async_get_queue_statistics(call: ServiceCall) -> None:
        commands = get_ramses_commands(hass)
        stats = commands.get_queue_statistics()
        hass.data.setdefault(DOMAIN, {})["queue_statistics"] = stats
        _LOGGER.debug("Queue statistics updated: %s", stats)

    domain_data = hass.data.setdefault(DOMAIN, {})
    if not domain_data.get("_fan_remote_listener_started"):
        domain_data["_fan_remote_listener_unsubs"] = []
        domain_data["_fan_remote_listener_started"] = True
        commands = get_ramses_commands(hass)
        await _async_attach_remote_listener(domain_data, commands)

    if not hass.services.has_service(DOMAIN, SVC_SEND_FAN_COMMAND):
        hass.services.async_register(
            DOMAIN,
            SVC_SEND_FAN_COMMAND,
            _async_send_fan_command,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                    probatio.Required("command"): cv.string,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_SET_FAN_PARAMETER):
        hass.services.async_register(
            DOMAIN,
            SVC_SET_FAN_PARAMETER,
            _async_set_fan_parameter,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                    probatio.Required("param_id"): cv.string,
                    probatio.Required("value"): cv.string,
                    probatio.Optional("from_id"): cv.string,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_UPDATE_FAN_PARAMS):
        hass.services.async_register(
            DOMAIN,
            SVC_UPDATE_FAN_PARAMS,
            _async_update_fan_params,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                    probatio.Optional("from_id"): cv.string,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_GET_QUEUE_STATISTICS):
        hass.services.async_register(
            DOMAIN,
            SVC_GET_QUEUE_STATISTICS,
            _async_get_queue_statistics,
            schema=probatio.Schema({}, extra=probatio.PREVENT_EXTRA),
        )

    # Zone testing services (Phase 5 hardware testing)
    if not hass.services.has_service(DOMAIN, SVC_SET_ZONE_DEMAND):

        async def _async_set_zone_demand(call: ServiceCall) -> None:
            """Set manual zone demand for testing."""
            fan_id = call.data["device_id"]
            zone_id = call.data["zone_id"]
            has_demand = call.data.get("has_demand", True)

            demand_registry = get_zone_demand_registry(hass)
            demand_registry.set_demand(
                fan_id=fan_id,
                zone_id=zone_id,
                source=DemandSource.MANUAL,
                has_demand=has_demand,
            )
            _LOGGER.info(
                "Manual zone demand set: %s:%s = %s", fan_id, zone_id, has_demand
            )

        hass.services.async_register(
            DOMAIN,
            SVC_SET_ZONE_DEMAND,
            _async_set_zone_demand,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                    probatio.Required("zone_id"): cv.string,
                    probatio.Optional("has_demand", default=True): cv.boolean,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_CLEAR_ZONE_DEMAND):

        async def _async_clear_zone_demand(call: ServiceCall) -> None:
            """Clear manual zone demand for testing."""
            fan_id = call.data["device_id"]
            zone_id = call.data.get("zone_id")

            demand_registry = get_zone_demand_registry(hass)
            if zone_id:
                demand_registry.clear_demand(fan_id, zone_id, DemandSource.MANUAL)
            else:
                # Clear all manual demands for this FAN
                zones = demand_registry.get_all_demands_for_fan(fan_id)
                for zid in zones:
                    demand_registry.clear_demand(fan_id, zid, DemandSource.MANUAL)
            _LOGGER.info("Manual zone demand cleared: %s:%s", fan_id, zone_id or "all")

        hass.services.async_register(
            DOMAIN,
            SVC_CLEAR_ZONE_DEMAND,
            _async_clear_zone_demand,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                    probatio.Optional("zone_id"): cv.string,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_SET_ZONE_VETO):

        async def _async_set_zone_veto(call: ServiceCall) -> None:
            """Set a manual zone veto (inhibit) for testing."""
            fan_id = call.data["device_id"]
            zone_id = call.data["zone_id"]
            vetoed = call.data.get("vetoed", True)

            demand_registry = get_zone_demand_registry(hass)
            demand_registry.set_veto(
                fan_id=fan_id,
                zone_id=zone_id,
                source=DemandSource.MANUAL,
                vetoed=vetoed,
            )
            _LOGGER.info("Manual zone veto set: %s:%s = %s", fan_id, zone_id, vetoed)

        hass.services.async_register(
            DOMAIN,
            SVC_SET_ZONE_VETO,
            _async_set_zone_veto,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                    probatio.Required("zone_id"): cv.string,
                    probatio.Optional("vetoed", default=True): cv.boolean,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_CLEAR_ZONE_VETO):

        async def _async_clear_zone_veto(call: ServiceCall) -> None:
            """Clear manual zone veto for testing."""
            fan_id = call.data["device_id"]
            zone_id = call.data.get("zone_id")

            demand_registry = get_zone_demand_registry(hass)
            if zone_id:
                demand_registry.clear_veto(fan_id, zone_id, DemandSource.MANUAL)
            else:
                # Clear all manual vetoes for this FAN
                zones = demand_registry.get_all_vetoes_for_fan(fan_id)
                for zid in zones:
                    demand_registry.clear_veto(fan_id, zid, DemandSource.MANUAL)
            _LOGGER.info("Manual zone veto cleared: %s:%s", fan_id, zone_id or "all")

        hass.services.async_register(
            DOMAIN,
            SVC_CLEAR_ZONE_VETO,
            _async_clear_zone_veto,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                    probatio.Optional("zone_id"): cv.string,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_RUN_ZONE_ACTUATION):

        async def _async_run_zone_actuation(call: ServiceCall) -> None:
            """Run zone actuation cycle for testing."""
            fan_id = call.data["device_id"]

            coordinator = get_zone_coordinator(hass, fan_id)
            results = await coordinator.async_run_zone_actuation_cycle()

            _LOGGER.debug("Zone actuation cycle completed for %s: %s", fan_id, results)

            # Return results via event for UI feedback
            hass.bus.fire(
                "ramses_extras_zone_actuation_completed",
                {"fan_id": fan_id, "results": results},
            )

        hass.services.async_register(
            DOMAIN,
            SVC_RUN_ZONE_ACTUATION,
            _async_run_zone_actuation,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_CALIBRATE_ALL_VALVES):

        async def _async_calibrate_all_valves(call: ServiceCall) -> None:
            """Calibrate all zone valves sequentially.

            1. Set FAN to low mode
            2. Save current valve positions
            3. Calibrate each valve one by one with delays (gets IP from device)
            4. Restore original valve positions
            """
            fan_id = call.data["device_id"]

            # Get coordinator
            coordinator = get_zone_coordinator(hass, fan_id)

            # Get all zones for this FAN from the coordinator
            zones = coordinator.zone_ids
            _LOGGER.info(
                "Starting valve calibration for %s with %s zones", fan_id, len(zones)
            )

            # Fire event to indicate calibration started
            hass.bus.fire(
                "ramses_extras_valve_calibration_started",
                {"fan_id": fan_id, "zone_count": len(zones)},
            )

            # Step 1: Set FAN to low mode
            _LOGGER.info("Setting FAN %s to low mode for calibration", fan_id)
            commands = get_ramses_commands(hass)
            await commands.send_command(fan_id, "fan_low")
            await asyncio.sleep(2)

            # Step 2: Save current valve positions
            original_positions: dict[str, dict[str, int | None]] = {}
            for zone_id in zones:
                zone_config = coordinator.get_zone_config(zone_id)
                if not zone_config or not zone_config.is_controllable:
                    continue

                inlet_entity = zone_config.inlet_valve_entity
                outlet_entity = zone_config.outlet_valve_entity

                inlet_pos = None
                outlet_pos = None

                if inlet_entity:
                    state = hass.states.get(inlet_entity)
                    if state:
                        # Try different attribute names Shelly might use
                        for attr in ["current_position", "position"]:
                            val = state.attributes.get(attr)
                            if val is not None:
                                inlet_pos = int(val)
                                break
                        _LOGGER.info(
                            "Saved inlet %s position: %s (state=%s, attrs=%s)",
                            inlet_entity,
                            inlet_pos,
                            state.state,
                            dict(state.attributes),
                        )

                if outlet_entity:
                    state = hass.states.get(outlet_entity)
                    if state:
                        for attr in ["current_position", "position"]:
                            val = state.attributes.get(attr)
                            if val is not None:
                                outlet_pos = int(val)
                                break
                        _LOGGER.info(
                            "Saved outlet %s position: %s (state=%s)",
                            outlet_entity,
                            outlet_pos,
                            state.state,
                        )

                original_positions[zone_id] = {
                    "inlet": inlet_pos,
                    "outlet": outlet_pos,
                }
                _LOGGER.info(
                    "Saved positions for zone %s: inlet=%s, outlet=%s",
                    zone_id,
                    inlet_pos,
                    outlet_pos,
                )

            # Helper to check if Shelly is online
            async def _is_shelly_available(ip: str, timeout: int = 5) -> bool:
                """Check if Shelly device is reachable via HTTP."""
                import aiohttp

                try:
                    async with aiohttp.ClientSession() as session:
                        async with session.get(
                            f"http://{ip}/rpc/Shelly.GetStatus",
                            timeout=aiohttp.ClientTimeout(total=timeout),
                        ):
                            return True
                except Exception:
                    return False

            # Helper to get IP from entity's device
            async def _get_shelly_ip(entity_id: str | None) -> str | None:
                """Get IP address from Shelly device entity."""
                if not entity_id:
                    return None

                state = hass.states.get(entity_id)
                if not state:
                    return None

                ip = state.attributes.get("ip_address") or state.attributes.get("ip")
                if ip:
                    return str(ip)

                try:
                    from homeassistant.helpers import device_registry as dr
                    from homeassistant.helpers import entity_registry as er

                    entity_reg = er.async_get(hass)
                    entity_entry = entity_reg.async_get(entity_id)

                    if entity_entry and entity_entry.device_id:
                        device_reg = dr.async_get(hass)
                        device = device_reg.async_get(entity_entry.device_id)

                        if device and device.connections:
                            for conn_type, conn_id in device.connections:
                                if conn_type == "ip":
                                    return str(conn_id)

                        if device and device.configuration_url:
                            import re

                            match = re.search(
                                r"https?://([^/]+)", device.configuration_url
                            )
                            if match:
                                return match.group(1)
                except Exception as err:
                    _LOGGER.debug("Could not get device IP for %s: %s", entity_id, err)

                return None

            # Step 3: Calibrate each valve sequentially
            calibration_results = {}
            for zone_id in zones:
                zone_config = coordinator.get_zone_config(zone_id)
                if not zone_config or not zone_config.is_controllable:
                    continue

                _LOGGER.debug("Calibrating zone %s:%s", fan_id, zone_id)

                inlet_entity = zone_config.inlet_valve_entity
                outlet_entity = zone_config.outlet_valve_entity

                inlet_ip = await _get_shelly_ip(inlet_entity)
                outlet_ip = await _get_shelly_ip(outlet_entity)

                if inlet_entity and not inlet_ip:
                    _LOGGER.warning("Could not determine IP for inlet %s", inlet_entity)
                    calibration_results[f"{zone_id}_inlet"] = "ip_not_found"

                if outlet_entity and not outlet_ip:
                    _LOGGER.warning(
                        "Could not determine IP for outlet %s", outlet_entity
                    )
                    calibration_results[f"{zone_id}_outlet"] = "ip_not_found"

                # Check availability before attempting calibration
                inlet_available = inlet_ip and await _is_shelly_available(inlet_ip)
                outlet_available = outlet_ip and await _is_shelly_available(outlet_ip)

                if inlet_ip and not inlet_available:
                    _LOGGER.warning(
                        "Inlet Shelly at %s is offline, skipping calibration", inlet_ip
                    )
                    calibration_results[f"{zone_id}_inlet"] = "device_offline"

                if outlet_ip and not outlet_available:
                    _LOGGER.warning(
                        "Outlet Shelly at %s is offline, skipping calibration",
                        outlet_ip,
                    )
                    calibration_results[f"{zone_id}_outlet"] = "device_offline"

                # Calibrate inlet valve
                if inlet_available:
                    try:
                        _LOGGER.debug("Calibrating inlet valve at %s", inlet_ip)
                        await hass.services.async_call(
                            "rest_command",
                            "shelly_calibrate_cover_0",
                            {"ip": inlet_ip},
                            blocking=False,
                        )
                        await asyncio.sleep(5)
                        calibration_results[f"{zone_id}_inlet"] = "ok"
                    except Exception as err:
                        _LOGGER.warning(
                            "Failed to calibrate inlet %s: %s", inlet_ip, err
                        )
                        calibration_results[f"{zone_id}_inlet"] = str(err)

                # Calibrate outlet valve
                if outlet_available:
                    try:
                        _LOGGER.debug("Calibrating outlet valve at %s", outlet_ip)
                        await hass.services.async_call(
                            "rest_command",
                            "shelly_calibrate_cover_0",
                            {"ip": outlet_ip},
                            blocking=False,
                        )
                        await asyncio.sleep(5)
                        calibration_results[f"{zone_id}_outlet"] = "ok"
                    except Exception as err:
                        _LOGGER.warning(
                            "Failed to calibrate outlet %s: %s", outlet_ip, err
                        )
                        calibration_results[f"{zone_id}_outlet"] = str(err)

            # Step 4: Wait for calibration to complete (Shelly can take 60+ seconds)
            _LOGGER.info(
                "Waiting 90 seconds for calibration to complete "
                "before restoring positions..."
            )
            await asyncio.sleep(90)

            # Fire completion event when calibration is expected to be complete.
            # Valve restoration happens after this and should not show as "calibrating".
            hass.bus.fire(
                "ramses_extras_valve_calibration_completed",
                {"fan_id": fan_id, "results": calibration_results},
            )
            _LOGGER.info(
                "Valve calibration completed for %s: %s", fan_id, calibration_results
            )

            # Step 5: Restore original valve positions
            _LOGGER.info(
                "Restoring original valve positions after calibration: %s",
                original_positions,
            )

            async def _restore_position(
                entity_id: str, position: int, attempts: int = 5
            ) -> bool:
                for attempt in range(attempts):
                    try:
                        await asyncio.sleep(2)  # Small delay before each attempt
                        _LOGGER.info(
                            "Restoring %s to position %s (attempt %s/%s)",
                            entity_id,
                            position,
                            attempt + 1,
                            attempts,
                        )
                        await hass.services.async_call(
                            "cover",
                            "set_cover_position",
                            {"entity_id": entity_id, "position": position},
                            blocking=True,
                        )
                        # Wait and verify the position was set
                        await asyncio.sleep(3)
                        valve_state = hass.states.get(entity_id)
                        current_pos = (
                            valve_state.attributes.get("current_position")
                            if valve_state
                            else None
                        )
                        if current_pos is None:
                            current_pos = (
                                valve_state.attributes.get("position")
                                if valve_state
                                else None
                            )
                        _LOGGER.info(
                            "Valve %s position after restore: %s (target: %s)",
                            entity_id,
                            current_pos,
                            position,
                        )
                        return True
                    except Exception as err:
                        _LOGGER.warning(
                            "Failed to restore %s (attempt %s/%s): %s",
                            entity_id,
                            attempt + 1,
                            attempts,
                            err,
                        )
                        if attempt < attempts - 1:
                            await asyncio.sleep(5)  # Wait before retry
                return False

            for zone_id, positions in original_positions.items():
                zone_config = coordinator.get_zone_config(zone_id)
                if not zone_config:
                    continue

                inlet_entity = zone_config.inlet_valve_entity
                outlet_entity = zone_config.outlet_valve_entity

                if inlet_entity and positions["inlet"] is not None:
                    success = await _restore_position(inlet_entity, positions["inlet"])
                    if not success:
                        _LOGGER.error(
                            "Failed to restore inlet valve %s after all attempts",
                            inlet_entity,
                        )
                    await asyncio.sleep(2)  # Delay between valves

                if outlet_entity and positions["outlet"] is not None:
                    success = await _restore_position(
                        outlet_entity, positions["outlet"]
                    )
                    if not success:
                        _LOGGER.error(
                            "Failed to restore outlet valve %s after all attempts",
                            outlet_entity,
                        )
                    await asyncio.sleep(2)  # Delay between zones

            _LOGGER.info("Valve position restoration completed for %s", fan_id)

        hass.services.async_register(
            DOMAIN,
            SVC_CALIBRATE_ALL_VALVES,
            _async_calibrate_all_valves,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )

    if not hass.services.has_service(DOMAIN, SVC_FORCE_ZONE_VENTILATION):

        async def _async_force_zone_ventilation(call: ServiceCall) -> None:
            """Force zone ventilation on/off by directly setting valve positions.

            This bypasses the demand/actuation cycle and directly controls the valves.
            """
            fan_id = call.data["device_id"]
            zone_id = call.data["zone_id"]
            state = call.data[
                "state"
            ]  # "on" or "off" (can also use "open" or "closed")

            # Normalize state
            state_norm = str(state).lower().strip()
            is_ventilation_on = state_norm in ("on", "open", "true", "yes", "1")

            coordinator = get_zone_coordinator(hass, fan_id)
            zone_config = coordinator.get_zone_config(zone_id)

            if not zone_config:
                _LOGGER.warning("Zone %s:%s not found", fan_id, zone_id)
                return

            if not zone_config.is_controllable:
                _LOGGER.warning("Zone %s:%s is not controllable", fan_id, zone_id)
                return

            inlet_entity = zone_config.inlet_valve_entity
            outlet_entity = zone_config.outlet_valve_entity

            if is_ventilation_on:
                target_position = int(zone_config.max_position)
            elif state_norm in ("min", "close", "closed", "off", "false", "no", "0"):
                target_position = int(zone_config.min_position)
            else:
                target_position = int(zone_config.min_position)

            _LOGGER.info(
                "Forcing zone %s:%s ventilation %s (position=%s)",
                fan_id,
                zone_id,
                "ON" if is_ventilation_on else "OFF",
                target_position,
            )

            results = {}

            # Set inlet valve
            if inlet_entity:
                try:
                    await hass.services.async_call(
                        "cover",
                        "set_cover_position",
                        {"entity_id": inlet_entity, "position": target_position},
                        blocking=True,
                    )
                    results["inlet"] = "ok"
                    _LOGGER.debug("Set inlet %s to %s", inlet_entity, target_position)
                except Exception as err:
                    results["inlet"] = str(err)
                    _LOGGER.warning("Failed to set inlet %s: %s", inlet_entity, err)

            # Set outlet valve
            if outlet_entity:
                try:
                    await hass.services.async_call(
                        "cover",
                        "set_cover_position",
                        {"entity_id": outlet_entity, "position": target_position},
                        blocking=True,
                    )
                    results["outlet"] = "ok"
                    _LOGGER.debug("Set outlet %s to %s", outlet_entity, target_position)
                except Exception as err:
                    results["outlet"] = str(err)
                    _LOGGER.warning("Failed to set outlet %s: %s", outlet_entity, err)

            # Fire event for UI feedback
            hass.bus.fire(
                "ramses_extras_zone_ventilation_forced",
                {
                    "fan_id": fan_id,
                    "zone_id": zone_id,
                    "state": "on" if is_ventilation_on else "off",
                    "position": target_position,
                    "results": results,
                },
            )

            _LOGGER.info(
                "Zone %s:%s ventilation forced %s: %s",
                fan_id,
                zone_id,
                "ON" if is_ventilation_on else "OFF",
                results,
            )

        hass.services.async_register(
            DOMAIN,
            SVC_FORCE_ZONE_VENTILATION,
            _async_force_zone_ventilation,
            schema=probatio.Schema(
                {
                    probatio.Required("device_id"): cv.string,
                    probatio.Required("zone_id"): cv.string,
                    probatio.Required(
                        "state"
                    ): cv.string,  # "on", "off", "open", "closed"
                },
                extra=probatio.PREVENT_EXTRA,
            ),
        )
