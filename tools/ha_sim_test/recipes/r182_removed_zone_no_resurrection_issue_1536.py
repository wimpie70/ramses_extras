"""Recipe R182: removed zone must not resurrect after reload (issue 1536).

Reproduces https://github.com/ramses-rf/ramses_cc/issues/1536:

1. A zone exists, has entities, and its zone traffic is present in the
   packet cache.
2. The user removes the zone child with ``ramses_cc.remove_device``.
3. ramses_cc is reloaded.  Cached packets can recreate the zone object in
   ramses_rf even when the merged schema no longer contains the zone.
4. The persisted ``removed_children`` tombstone must prevent ramses_cc
   from recreating the HA device/entities, and a post-reload save must
   not write the zone back into the cached schema.
"""

from __future__ import annotations

import json
import time
from typing import Any

from ..base import Recipe, RecipeContext
from ..const import CTL, HGI, TRV
from ..helpers import (
    _get_ramses_cc_entry_id,
    call_service,
    get_cached_schema,
    get_ramses_storage,
    get_schema,
    load_profile_yaml,
    wait_for,
    wait_for_transport_ready,
    ws_send,
)
from ..profile import _build_yaml

_ZONE = "01"
_ZONE_CHILD = f"{CTL}_{_ZONE}"
_ZONE_PAYLOAD = "0107D0"  # zone 01, 20.0 C


def _profile_yaml() -> str:
    kl = {
        HGI: {"class": "HGI"},
        CTL: {"class": "CTL"},
        TRV: {"class": "TRV"},
    }
    schema = {
        "_owner": "me",
        "main_tcs": CTL,
        CTL: {
            "_class": "CTL",
            "_owner": "me",
            "zones": {
                _ZONE: {
                    "_name": "Removed zone",
                    "class": "radiator_valve",
                    "actuators": [TRV],
                },
            },
        },
        TRV: {"_class": "TRV", "_owner": "me"},
    }
    return _build_yaml(kl, schema)


def _config_zones() -> dict[str, Any]:
    ctl = get_schema().get(CTL, {})
    zones = ctl.get("zones", {}) if isinstance(ctl, dict) else {}
    return zones if isinstance(zones, dict) else {}


def _cached_zones() -> dict[str, Any]:
    ctl = get_cached_schema().get(CTL, {})
    zones = ctl.get("zones", {}) if isinstance(ctl, dict) else {}
    return zones if isinstance(zones, dict) else {}


def _cached_zone_packet_count() -> int:
    packets = get_ramses_storage().get("client_state", {}).get("packets", {})
    count = 0
    for packet in packets.values():
        if not isinstance(packet, dict) or packet.get("code") != "30C9":
            continue
        if _ZONE_PAYLOAD in json.dumps(packet, sort_keys=True):
            count += 1
    return count


class R182RemovedZoneNoResurrectionIssue1536(Recipe):
    id = "R182"
    seq = 1820
    title = "Removed zone stays removed across reload (issue 1536)"
    tags = ("zones", "remove_device", "cache", "reload", "issue_1536")

    def _inject_zone_temperature(self, ctx: RecipeContext) -> None:
        call_service(
            ctx.token,
            "ramses_extras",
            "device_simulator_inject_message",
            {
                "source_id": CTL,
                "code": "30C9",
                "payload": _ZONE_PAYLOAD,
                "verb": "I",
            },
        )

    async def _entity_registry_entries(
        self, ctx: RecipeContext
    ) -> list[dict[str, Any]]:
        resp: Any = await ws_send(ctx.token, {"type": "config/entity_registry/list"})
        entities = resp if isinstance(resp, list) else resp.get("entities", [])
        if not isinstance(entities, list):
            return []
        return [e for e in entities if isinstance(e, dict)]

    async def _zone_entities(self, ctx: RecipeContext) -> list[dict[str, Any]]:
        return [
            entry
            for entry in await self._entity_registry_entries(ctx)
            if str(entry.get("unique_id", "")).startswith(_ZONE_CHILD)
        ]

    async def _wait_zone_entities(
        self, ctx: RecipeContext, *, present: bool, tries: int = 30
    ) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for _ in range(tries):
            entries = await self._zone_entities(ctx)
            if bool(entries) == present:
                return entries
            time.sleep(1)
        return entries

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 182: removed zone stays removed (issue 1536)")

        print("  Loading one-zone owner-tracked profile...")
        try:
            await load_profile_yaml(
                ctx.token,
                _profile_yaml(),
                speed=0.01,
                preload_schema=True,
                reload_ramses=True,
            )
        except RuntimeError as err:
            ctx.check("profile loaded", False, str(err)[:200])
            return
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)
        ctx.wait_for_schema_stable(timeout=15)

        print("  Injecting zone temperature traffic and forcing a cache save...")
        self._inject_zone_temperature(ctx)
        ctx.wait(3, "for zone packet ingestion", floor=2.0)
        try:
            call_service(ctx.token, "ramses_cc", "sync_topology")
        except RuntimeError as err:
            print(f"  sync_topology failed: {err}")
        ctx.wait_for_schema_stable(timeout=15, msg="for initial cache save")

        ctx.check(
            "zone is present in cached schema before removal",
            _ZONE in _cached_zones(),
            f"cached_zones={sorted(_cached_zones())}",
        )
        cached_packets = _cached_zone_packet_count()
        ctx.check(
            "zone temperature packet is present in packet cache",
            cached_packets > 0,
            f"matching_cached_packets={cached_packets}",
        )

        pre_entries = await self._wait_zone_entities(ctx, present=True)
        ctx.check(
            "zone entities exist before removal",
            bool(pre_entries),
            f"entries={[e.get('entity_id') for e in pre_entries]}",
        )
        if not pre_entries:
            return

        print(f"  Removing zone child {_ZONE_CHILD}...")
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "remove_device",
                {"device_id": _ZONE_CHILD},
            )
        except RuntimeError as err:
            ctx.check("remove_device zone call", False, str(err)[:150])
            return

        removal_persisted = wait_for(
            lambda: (
                _ZONE not in _config_zones()
                and _ZONE_CHILD in get_schema().get("removed_children", [])
            ),
            timeout=30,
            interval=1,
            msg="for zone removal tombstone to persist",
            floor=5.0,
        )
        ctx.check(
            "zone removal and removed_children tombstone persist",
            removal_persisted,
            f"zones={sorted(_config_zones())} "
            f"removed_children={get_schema().get('removed_children')}",
        )

        post_remove_entries = await self._wait_zone_entities(
            ctx, present=False, tries=15
        )
        ctx.check(
            "zone entities removed before reload",
            not post_remove_entries,
            f"entries={[e.get('entity_id') for e in post_remove_entries]}",
        )

        entry_id = _get_ramses_cc_entry_id()
        if not entry_id:
            ctx.check("ramses_cc config entry found", False, "no entry_id")
            return
        print("  Reloading ramses_cc config entry...")
        call_service(
            ctx.token,
            "homeassistant",
            "reload_config_entry",
            {"entry_id": entry_id},
        )
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        # Cached packets are restored before the transport starts.  Give
        # discovery one explicit refresh opportunity, then inject the same
        # zone traffic as ongoing on-air evidence.  Neither path may recreate
        # the tombstoned child entities.
        try:
            call_service(ctx.token, "ramses_cc", "force_update")
        except RuntimeError:
            pass
        ctx.wait(5, "for post-reload discovery cycle", floor=4.0)
        self._inject_zone_temperature(ctx)
        try:
            call_service(ctx.token, "ramses_cc", "force_update")
        except RuntimeError:
            pass
        ctx.wait(5, "for post-injection discovery cycle", floor=4.0)

        resurrected_entries = await self._zone_entities(ctx)
        ctx.check(
            "zone entities do not resurrect after reload and zone traffic",
            not resurrected_entries,
            f"entries={[e.get('entity_id') for e in resurrected_entries]}",
        )

        print("  Forcing a post-reload cache save...")
        try:
            call_service(ctx.token, "ramses_cc", "sync_topology")
        except RuntimeError as err:
            print(f"  post-reload sync_topology failed: {err}")
        ctx.wait_for_schema_stable(timeout=15, msg="for post-reload cache save")

        ctx.check(
            "zone is not written back to config schema",
            _ZONE not in _config_zones(),
            f"config_zones={sorted(_config_zones())}",
        )
        ctx.check(
            "zone is not written back to cached schema",
            _ZONE not in _cached_zones(),
            f"cached_zones={sorted(_cached_zones())}",
        )
