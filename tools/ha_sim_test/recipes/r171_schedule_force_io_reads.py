"""Recipe R171: force_io schedule reads for zones and DHW.

Verifies end-to-end that the ``force_io`` service option exposed by
ramses_cc reaches ramses_rf and causes every 0404 schedule fragment to be
read from the controller, even when the local schedule cache is already
synchronised:

1. multi-fragment zone and DHW schedules are written to the simulator;
2. ordinary cached reads do not emit any RQ 0404 fragment reads;
3. ``force_io: true`` reads emit fragment 1..n on the wire for both the
   zone and DHW schedule domains.

The wire-level fragment assertions are the important regression coverage:
a service-schema-only test cannot prove that the flag bypasses the
synchronised-cache early return in ramses_rf.

See: https://github.com/ramses-rf/ramses_rf/issues/1422
and: https://github.com/ramses-rf/ramses_cc/issues/1427
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from ..base import Recipe, RecipeContext
from ..helpers import (
    call_service,
    container_log_timestamp,
    get_entities,
    log_lines_since,
    wait_for_schema_populated,
    wait_for_transport_ready,
    ws_send,
)

_ZONE_IDX = "03"
_EXPECTED_FRAGMENTS = {1, 2, 3}
_DUPLICATE_FRAME_WINDOW_SECS = 0.05

# RQ fragment frames look like:
#   <ts> RQ --- 18:001234 01:150000 --:------ 0404 007 03200008000100
# The 7-byte payload is: zone/prefix/frag_len/frag_num/total_frags.
_RE_RQ_0404 = re.compile(
    r"RQ --- (?P<src>\S+) (?P<dst>\S+) --:------ 0404 007 "
    r"(?P<payload>[0-9A-F]{14})"
)
_RE_RQ_0006 = re.compile(
    r"RQ --- (?P<src>\S+) (?P<dst>\S+) --:------ 0006 001 "
    r"(?P<zone_idx>[0-9A-F]{2})"
)

_ZONE_SCHEDULE = [
    {
        "day_of_week": dow,
        "switchpoints": [
            {"time_of_day": "06:00", "heat_setpoint": 21.0},
            {"time_of_day": "10:00", "heat_setpoint": 18.0},
            {"time_of_day": "14:00", "heat_setpoint": 21.0},
            {"time_of_day": "22:00", "heat_setpoint": 16.0},
        ],
    }
    for dow in range(7)
]

_DHW_SCHEDULE = [
    {
        "day_of_week": dow,
        "switchpoints": [
            {"time_of_day": "06:00", "enabled": True},
            {"time_of_day": "10:00", "enabled": False},
            {"time_of_day": "14:00", "enabled": True},
            {"time_of_day": "22:00", "enabled": False},
        ],
    }
    for dow in range(7)
]


def _fragment_requests(
    lines: list[str], *, hgi: str, ctl: str, prefix_hex: str
) -> list[int]:
    """Return requested fragment numbers matching a schedule prefix."""
    result: list[int] = []
    for line in lines:
        match = _RE_RQ_0404.search(line)
        if not match:
            continue
        if match["src"] != hgi or match["dst"] != ctl:
            continue
        payload = match["payload"]
        if payload.startswith(prefix_hex):
            result.append(int(payload[10:12], 16))
    return result


def _version_request_bursts(lines: list[str], *, ctl: str, zone_idx: str) -> int:
    """Count logical schedule-version requests, collapsing echo duplicates."""
    timestamps: list[datetime] = []
    for line in lines:
        match = _RE_RQ_0006.search(line)
        if not match or match["dst"] != ctl or match["zone_idx"] != zone_idx:
            continue
        try:
            timestamps.append(datetime.fromisoformat(line.split(maxsplit=1)[0]))
        except ValueError:
            continue
    if not timestamps:
        return 0

    timestamps.sort()
    bursts = 1
    previous = timestamps[0]
    for timestamp in timestamps[1:]:
        if (timestamp - previous).total_seconds() > _DUPLICATE_FRAME_WINDOW_SECS:
            bursts += 1
        previous = timestamp
    return bursts


def _entity_has_switchpoints(token: str, entity_id: str) -> bool:
    """Return whether the entity's schedule attribute has switchpoints."""
    for entity in get_entities(token):
        if entity.get("entity_id") != entity_id:
            continue
        schedule = entity.get("attributes", {}).get("schedule")
        if not isinstance(schedule, list):
            return False
        return any(
            bool(day.get("switchpoints")) for day in schedule if isinstance(day, dict)
        )
    return False


class R171ScheduleForceIoReads(Recipe):
    id = "R171"
    seq = 1710
    title = "force_io schedule reads for zones and DHW"
    tags = ("climate", "dhw", "schedule", "0404", "tx")

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 171: force_io schedule reads (zones + DHW)")

        print("  Loading mixed profile...")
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
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)
        wait_for_schema_populated(timeout=30)

        entities = get_entities(ctx.token)
        zone_entity = self._find_zone_climate(entities)
        wh_entities = [
            e for e in entities if e["entity_id"].startswith("water_heater.")
        ]
        ctx.check(
            f"climate entity for zone {_ZONE_IDX} exists",
            zone_entity is not None,
            "matching zone climate entity not found",
        )
        ctx.check(
            "water_heater entity exists",
            bool(wh_entities),
            "no water_heater entity found",
        )
        if zone_entity is None or not wh_entities:
            return

        zone = zone_entity["entity_id"]
        dhw = wh_entities[0]["entity_id"]
        hgi = ctx.instance.hgi_id
        ctl = ctx.instance.ctl

        zone_written = self._write_schedule(
            ctx,
            service="set_zone_schedule",
            entity_id=zone,
            schedule=_ZONE_SCHEDULE,
            label="zone",
        )
        dhw_written = self._write_schedule(
            ctx,
            service="set_dhw_schedule",
            entity_id=dhw,
            schedule=_DHW_SCHEDULE,
            label="DHW",
        )
        if not (zone_written and dhw_written):
            return

        self._exercise_reads(
            ctx,
            service="get_zone_schedule",
            entity_id=zone,
            prefix_hex=f"{_ZONE_IDX}200008",
            label="zone",
            hgi=hgi,
            ctl=ctl,
        )
        self._exercise_reads(
            ctx,
            service="get_dhw_schedule",
            entity_id=dhw,
            prefix_hex="00230008",
            label="DHW",
            hgi=hgi,
            ctl=ctl,
        )

        print("  R171 complete")

    @staticmethod
    def _find_zone_climate(
        entities: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """Find the evohome zone climate entity used by this recipe."""
        for entity in entities:
            if not entity["entity_id"].startswith("climate."):
                continue
            attrs = entity.get("attributes", {})
            if attrs.get("restored"):
                continue
            if attrs.get("zone_index") == _ZONE_IDX:
                return entity
            if str(attrs.get("id", "")).endswith(f"_{_ZONE_IDX}"):
                return entity
        return None

    def _write_schedule(
        self,
        ctx: RecipeContext,
        *,
        service: str,
        entity_id: str,
        schedule: list[dict[str, Any]],
        label: str,
    ) -> bool:
        """Write a multi-fragment schedule and report the outcome."""
        print(f"  Writing multi-fragment {label} schedule to {entity_id}...")
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                service,
                {"entity_id": entity_id, "schedule": schedule},
                timeout=45,
            )
        except Exception as err:  # noqa: BLE001
            print(f"  {service} raised: {str(err)[:120]}")
            ctx.check(
                f"{label} schedule write succeeded",
                False,
                f"{service} raised — cannot test readback",
            )
            return False
        ctx.wait(2.0, f"for {label} write verdict processing", floor=1.0)
        ctx.check(f"{label} schedule write succeeded", True)
        return True

    def _exercise_reads(
        self,
        ctx: RecipeContext,
        *,
        service: str,
        entity_id: str,
        prefix_hex: str,
        label: str,
        hgi: str,
        ctl: str,
    ) -> None:
        """Compare cached and force_io reads on the wire for one domain."""
        print(f"  Reading {label} schedule without force_io...")
        ts_cached = container_log_timestamp()
        cached_ok = self._get_schedule(ctx, service, entity_id, force_io=False)
        ctx.wait(2.0, f"for cached {label} read wire frames", floor=1.0)
        cached_lines = log_lines_since("packet_log.log*", ts_cached)
        cached_frags = _fragment_requests(
            cached_lines, hgi=hgi, ctl=ctl, prefix_hex=prefix_hex
        )
        ctx.check(
            f"cached {label} read service call succeeded",
            cached_ok,
        )
        ctx.check(
            f"cached {label} read exposes switchpoints",
            _entity_has_switchpoints(ctx.token, entity_id),
            f"entity {entity_id} has no schedule switchpoints",
        )
        ctx.check(
            f"cached {label} read does not re-fetch fragments",
            not cached_frags,
            f"unexpected {label} RQ 0404 fragments: {cached_frags}",
        )

        print(f"  Reading {label} schedule with force_io=true...")
        ts_force = container_log_timestamp()
        force_ok = self._get_schedule(ctx, service, entity_id, force_io=True)
        ctx.wait(2.0, f"for force_io {label} read wire frames", floor=1.0)
        force_lines = log_lines_since("packet_log.log*", ts_force)
        force_frags = _fragment_requests(
            force_lines, hgi=hgi, ctl=ctl, prefix_hex=prefix_hex
        )
        version_bursts = _version_request_bursts(
            force_lines, ctl=ctl, zone_idx=prefix_hex[:2]
        )

        ctx.check(
            f"force_io {label} read service call succeeded",
            force_ok,
        )
        ctx.check(
            f"force_io {label} read exposes switchpoints",
            _entity_has_switchpoints(ctx.token, entity_id),
            f"entity {entity_id} has no schedule switchpoints",
        )
        ctx.check(
            f"force_io {label} read fetches fragments 1..3",
            set(force_frags) == _EXPECTED_FRAGMENTS,
            f"{label} fragment requests seen: {force_frags}",
        )
        ctx.check(
            f"force_io {label} read verifies the schedule version on the wire",
            version_bursts >= 2,
            f"only {version_bursts} RQ 0006 burst(s) seen",
        )

    @staticmethod
    def _get_schedule(
        ctx: RecipeContext, service: str, entity_id: str, *, force_io: bool
    ) -> bool:
        """Call a get schedule service, returning whether it succeeded."""
        data: dict[str, Any] = {"entity_id": entity_id}
        if force_io:
            data["force_io"] = True
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                service,
                data,
                timeout=45,
            )
        except Exception as err:  # noqa: BLE001
            print(f"  {service} raised: {str(err)[:120]}")
            return False
        return True
