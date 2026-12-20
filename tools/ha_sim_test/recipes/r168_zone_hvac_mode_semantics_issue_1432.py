"""Recipe R168: Zone HVAC mode semantics (ramses_cc issue 1432/1434).

ramses_cc issue 1432 — selecting ``heat``/``cool`` as a zone HVAC mode
used to create a permanent override at a hard-coded 25 °C, and a zone
following its schedule reported ``heat`` whilst ``auto`` was the mode
that actually returned it to the schedule.  The fix adopts the core HA
evohome semantics:

- schedule-following and overrides report ``heat`` (never ``auto``);
- only a *permanent* override at/below min_temp reports ``off`` — a
  schedule sitting at min_temp is not off (issue 1434);
- selecting ``heat``/``auto``/``cool`` returns the zone to its schedule
  and never invents a setpoint; re-applying the reported mode is a
  no-op; only ``off`` sends a command (frost hold);
- ``cool`` is not offered on heating-only systems (no 2D49);
- ``set_temperature`` equal to the current target (scene restore) is a
  no-op.

This recipe verifies the behaviour end-to-end against the simulator:
entity states after injecting 2349/2309 packets, and — critically —
what goes out on the RF wire (W 2349 frames in the packet log) after
each service call.  Wire-level proof matters because the original bug
pushed unintended permanent overrides onto real heating systems, which
mocked unit tests cannot observe.

2349 payload layout (7-byte): zz-XXXX-MM-DDDDDD — zone index, setpoint
(temp*100 as hex), mode byte (00=follow_schedule, 01=advanced,
02=permanent, 04=temporary), duration.  21.0 °C = 0834, 5.0 °C = 01F4,
25.0 °C = 09C4.

Note: this recipe requires the fixed ramses_cc (issue 1432 branch or
master after merge) deployed on ha-sim.  Against the released version
the wire-level checks fail — that is the intended negative control.
"""

from __future__ import annotations

import re

from ..base import Recipe, RecipeContext
from ..const import CTL
from ..helpers import (
    call_service,
    container_log_timestamp,
    get_entities,
    log_lines_since,
    wait_for,
    wait_for_schema_populated,
    wait_for_transport_ready,
    ws_send,
)

_ZONE_IDX = "03"
_SETPOINT = 21.0
_SETPOINT_HEX = "0834"  # 21.0 °C
_MIN_HEX = "01F4"  # 5.0 °C (default min_temp)
_MODE_FOLLOW = "00"
_MODE_PERMANENT = "02"

# A W 2349 frame for our zone in the packet log looks like:
#   <ts> W --- 18:001234 01:150000 --:------ 2349 007 03083400FFFFFF
_RE_W2349_ZONE = re.compile(
    r" W --- \S+ \S+ --:------ 2349 \d{3} (" + _ZONE_IDX + r"[0-9A-F]{12})"
)


def _w2349_mode_bytes(lines: list[str]) -> list[tuple[str, str]]:
    """Extract (payload, mode_byte) pairs from W 2349 zone frames."""
    out: list[tuple[str, str]] = []
    for line in lines:
        m = _RE_W2349_ZONE.search(line)
        if m:
            payload = m.group(1)
            out.append((payload, payload[6:8]))
    return out


class R168ZoneHvacModeSemanticsIssue1432(Recipe):
    id = "R168"
    seq = 1680
    title = "Zone HVAC mode semantics (ramses_cc issue 1432/1434)"
    tags = ("climate", "tx")

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 168: Zone HVAC mode semantics (issue 1432)")

        # 1. Load mixed profile (CTL 01:150000 with zones 03-08)
        print("  Loading mixed profile (CTL + zones 03-08)...")
        profile_loaded = False
        for attempt in range(3):
            try:
                await ws_send(
                    ctx.token,
                    {
                        "type": "ramses_extras/device_simulator/load_profile",
                        "profile": "mixed",
                        "speed": 0.01,
                        "preload_schema": True,
                        "reload_ramses_cc": True,
                        "enable_auto_answer": True,
                    },
                )
                print("  mixed profile loaded")
                profile_loaded = True
                break
            except RuntimeError as e:
                print(f"  Profile load attempt {attempt + 1} failed: {str(e)[:80]}")
                ctx.wait(5, "before retry", floor=3.0)
        if not profile_loaded:
            print("  Profile load failed after 3 attempts — continuing anyway")
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        try:
            await ws_send(
                ctx.token,
                {
                    "type": "ramses_extras/device_simulator/activate_profile_device",
                    "device_id": CTL,
                },
            )
            print("    CTL activated")
        except RuntimeError:
            pass
        wait_for_schema_populated(timeout=20)

        # 1b. Silence the CTL's periodic emitters and disable auto-answer
        #     so nothing overwrites the injected zone state (same reasoning
        #     as R36).  Re-enabled in cleanup.
        print(f"  Silencing CTL {CTL} emitters / disabling auto-answer...")
        try:
            await ws_send(
                ctx.token,
                {
                    "type": "ramses_extras/device_simulator/silence_devices",
                    "device_ids": [CTL],
                    "set_suppress": True,
                },
            )
        except RuntimeError as e:
            print(f"    Silence failed (continuing): {str(e)[:80]}")
        try:
            await ws_send(
                ctx.token,
                {
                    "type": "ramses_extras/device_simulator/set_auto_answer",
                    "enabled": False,
                },
            )
        except RuntimeError as e:
            print(f"    Disable auto-answer failed (continuing): {str(e)[:80]}")
        ctx.wait(3, "for emitter cancellation to take effect", floor=2.0)

        try:
            await self._run_checks(ctx)
        finally:
            # Cleanup: re-enable auto-answer and restore schedule@21
            try:
                await ws_send(
                    ctx.token,
                    {
                        "type": "ramses_extras/device_simulator/set_auto_answer",
                        "enabled": True,
                    },
                )
            except RuntimeError:
                pass
            self._inject_2349(ctx, _MODE_FOLLOW, _SETPOINT_HEX)
            try:
                call_service(ctx.token, "ramses_cc", "force_update")
            except RuntimeError:
                pass

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _inject(self, ctx: RecipeContext, code: str, payload: str) -> None:
        try:
            call_service(
                ctx.token,
                "ramses_extras",
                "device_simulator_inject_message",
                {
                    "source_id": CTL,
                    "code": code,
                    "payload": payload,
                    "verb": "I",
                },
            )
        except RuntimeError as e:
            print(f"    Inject {code} failed: {str(e)[:80]}")

    def _inject_2349(
        self, ctx: RecipeContext, mode_byte: str, setpoint_hex: str
    ) -> None:
        payload = f"{_ZONE_IDX}{setpoint_hex}{mode_byte}FFFFFF"
        print(f"  Injecting 2349 I (zone={_ZONE_IDX}, payload={payload})...")
        self._inject(ctx, "2349", payload)
        # 2309 as well: target_temperature reads temp_state.setpoint
        self._inject(ctx, "2309", f"{_ZONE_IDX}{setpoint_hex}")
        try:
            call_service(ctx.token, "ramses_cc", "force_update")
        except RuntimeError:
            pass
        ctx.wait(4, "for inject to process", floor=3.0)

    def _find_zone_climate(self, ctx: RecipeContext) -> dict | None:
        for e in get_entities(ctx.token):
            if not e["entity_id"].startswith("climate."):
                continue
            attrs = e.get("attributes", {})
            if attrs.get("restored"):
                continue
            if attrs.get("zone_index") == _ZONE_IDX:
                return e
            if attrs.get("id") == f"{CTL}_{_ZONE_IDX}":
                return e
        return None

    def _wait_climate(
        self, ctx: RecipeContext, msg: str, timeout: int = 60
    ) -> dict | None:
        """Poll for the zone climate entity, nudging hydration."""

        def _poll() -> bool:
            try:
                call_service(ctx.token, "ramses_cc", "force_update")
            except RuntimeError:
                pass
            return self._find_zone_climate(ctx) is not None

        wait_for(_poll, timeout=timeout, interval=3, msg=msg, floor=20.0)
        return self._find_zone_climate(ctx)

    def _zone_mode_attr(self, entity: dict | None) -> str | None:
        """Return the zone's native mode string from extra attributes."""
        if not entity:
            return None
        mode = entity.get("attributes", {}).get("mode")
        if isinstance(mode, dict):
            return mode.get("mode")
        return None

    # ------------------------------------------------------------------
    # checks
    # ------------------------------------------------------------------
    async def _run_checks(self, ctx: RecipeContext) -> None:
        # 2. Hydrate: system auto, zone 03 follow_schedule @ 21 °C
        print(f"  Injecting 2E04 I from CTL {CTL} (system_mode=auto)...")
        self._inject(ctx, "2E04", "00FFFFFFFFFFFF00")
        ctx.wait(2, "for 2E04 to process")
        self._inject_2349(ctx, _MODE_FOLLOW, _SETPOINT_HEX)

        climate_entity = self._wait_climate(ctx, "for climate entity to be created")
        cl_eid = climate_entity["entity_id"] if climate_entity else "None"
        ctx.check(
            "climate entity exists for zone 03",
            climate_entity is not None,
            f"entity_id={cl_eid}",
        )
        if climate_entity is None:
            return

        def _hydrated() -> bool:
            e = self._find_zone_climate(ctx)
            if not e:
                return False
            attrs = e.get("attributes", {})
            return (
                e.get("state") not in (None, "unknown", "unavailable")
                and attrs.get("temperature") == _SETPOINT
            )

        wait_for(
            _hydrated,
            timeout=60,
            interval=3,
            msg="for climate state to hydrate to follow_schedule@21",
            floor=20.0,
        )
        climate_entity = self._find_zone_climate(ctx)
        attrs = climate_entity.get("attributes", {}) if climate_entity else {}

        # Check: schedule-following zone reports heat (never auto/unknown)
        ctx.check(
            "schedule-following zone reports heat",
            climate_entity is not None and climate_entity.get("state") == "heat",
            f"state={climate_entity.get('state') if climate_entity else None!r}",
        )

        # Check: cool is not offered on a heating-only system (no 2D49)
        hvac_modes = attrs.get("hvac_modes") or []
        ctx.check(
            "cool not in hvac_modes on heating-only system",
            "cool" not in hvac_modes,
            f"hvac_modes={hvac_modes}",
        )

        # Check: zone mode attribute is follow_schedule
        ctx.check(
            "zone mode attribute is follow_schedule",
            self._zone_mode_attr(climate_entity) == "follow_schedule",
            f"mode={self._zone_mode_attr(climate_entity)!r}",
        )

        # 3. Scene-restore no-op: set_temperature with the current target
        #    must not create an override — nothing on the wire, mode attr
        #    stays follow_schedule
        print("  Calling set_temperature(21.0) — replaying current target...")
        baseline = container_log_timestamp()
        call_service(
            ctx.token,
            "climate",
            "set_temperature",
            {"entity_id": cl_eid, "temperature": _SETPOINT},
        )
        ctx.wait(12, "for any erroneous W 2349 to hit the wire", floor=10.0)
        tx_lines = log_lines_since("packet_log.log*", baseline)
        w_frames = _w2349_mode_bytes(tx_lines)
        ctx.check(
            "set_temperature(current target) sends nothing (no-op)",
            not w_frames,
            f"W 2349 frames for zone {_ZONE_IDX}: {w_frames}",
        )
        climate_entity = self._find_zone_climate(ctx)
        ctx.check(
            "zone still follow_schedule after set_temperature no-op",
            self._zone_mode_attr(climate_entity) == "follow_schedule",
            f"mode={self._zone_mode_attr(climate_entity)!r}",
        )

        # 4. set_hvac_mode(heat) while already heat is a no-op — nothing
        #    on the wire (the pre-fix code sent permanent_override@25 °C)
        print("  Calling set_hvac_mode(heat) while already heat...")
        baseline = container_log_timestamp()
        call_service(
            ctx.token,
            "climate",
            "set_hvac_mode",
            {"entity_id": cl_eid, "hvac_mode": "heat"},
        )
        ctx.wait(12, "for any erroneous W 2349 to hit the wire", floor=10.0)
        tx_lines = log_lines_since("packet_log.log*", baseline)
        w_frames = _w2349_mode_bytes(tx_lines)
        ctx.check(
            "set_hvac_mode(heat) when heat sends nothing (no-op)",
            not w_frames,
            f"W 2349 frames for zone {_ZONE_IDX}: {w_frames}",
        )
        # In particular: the pre-fix override used setpoint 25 °C (09C4)
        bad_25 = [p for p, _ in w_frames if "09C4" in p]
        ctx.check(
            "no permanent override at 25 °C anywhere",
            not bad_25,
            f"frames with 09C4: {bad_25}",
        )

        # 5. Issue 1434: a schedule sitting at min_temp reports heat,
        #    not off
        print("  Injecting follow_schedule @ min_temp (5.0 °C)...")
        self._inject_2349(ctx, _MODE_FOLLOW, _MIN_HEX)

        def _state_is_heat() -> bool:
            e = self._find_zone_climate(ctx)
            return e is not None and e.get("state") == "heat"

        wait_for(
            _state_is_heat,
            timeout=30,
            interval=2,
            msg="for climate state heat at min_temp schedule",
            floor=8.0,
        )
        climate_entity = self._find_zone_climate(ctx)
        ctx.check(
            "schedule at min_temp reports heat, not off (issue 1434)",
            climate_entity is not None and climate_entity.get("state") == "heat",
            f"state={climate_entity.get('state') if climate_entity else None!r}",
        )

        # 6. Frost hold: permanent override @ min_temp reports off
        print("  Injecting permanent_override @ 5.0 °C (frost hold)...")
        self._inject_2349(ctx, _MODE_PERMANENT, _MIN_HEX)

        def _state_is_off() -> bool:
            e = self._find_zone_climate(ctx)
            return e is not None and e.get("state") == "off"

        wait_for(
            _state_is_off,
            timeout=30,
            interval=2,
            msg="for climate state off in frost hold",
            floor=8.0,
        )
        climate_entity = self._find_zone_climate(ctx)
        ctx.check(
            "permanent override at min_temp reports off",
            climate_entity is not None and climate_entity.get("state") == "off",
            f"state={climate_entity.get('state') if climate_entity else None!r}",
        )

        # 7. heat from off: exactly one follow_schedule command on the
        #    wire — no invented setpoint, no permanent override.  The QoS
        #    queue may be blocked by timed-out polling RQs (auto-answer
        #    is off), so allow a generous window.
        print("  Calling set_hvac_mode(heat) from frost hold...")
        baseline = container_log_timestamp()
        call_service(
            ctx.token,
            "climate",
            "set_hvac_mode",
            {"entity_id": cl_eid, "hvac_mode": "heat"},
        )

        def _follow_sent() -> bool:
            lines = log_lines_since("packet_log.log*", baseline)
            frames = _w2349_mode_bytes(lines)
            return any(mode == _MODE_FOLLOW for _, mode in frames)

        sent = wait_for(
            _follow_sent,
            timeout=90,
            interval=3,
            msg="for W 2349 follow_schedule on the wire",
            floor=30.0,
        )
        tx_lines = log_lines_since("packet_log.log*", baseline)
        w_frames = _w2349_mode_bytes(tx_lines)
        ctx.check(
            "heat from off sends follow_schedule on the wire",
            bool(sent) and any(m == _MODE_FOLLOW for _, m in w_frames),
            f"W 2349 frames: {w_frames}",
        )
        override_frames = [p for p, m in w_frames if m != _MODE_FOLLOW]
        ctx.check(
            "no override frame sent for heat from off",
            not override_frames,
            f"override frames: {override_frames}",
        )
        bad_25 = [p for p, _ in w_frames if "09C4" in p]
        ctx.check(
            "no invented 25 °C setpoint on the wire",
            not bad_25,
            f"frames with 09C4: {bad_25}",
        )

        # 8. Restore schedule @ 21 for a clean end state; the zone should
        #    report heat again once the follow_schedule hydration lands
        print("  Restoring follow_schedule @ 21 °C...")
        self._inject_2349(ctx, _MODE_FOLLOW, _SETPOINT_HEX)

        def _back_to_heat() -> bool:
            e = self._find_zone_climate(ctx)
            return e is not None and e.get("state") == "heat"

        wait_for(
            _back_to_heat,
            timeout=30,
            interval=2,
            msg="for climate state heat after restore",
            floor=8.0,
        )
        climate_entity = self._find_zone_climate(ctx)
        ctx.check(
            "zone reports heat again after restore",
            climate_entity is not None and climate_entity.get("state") == "heat",
            f"state={climate_entity.get('state') if climate_entity else None!r}",
        )
