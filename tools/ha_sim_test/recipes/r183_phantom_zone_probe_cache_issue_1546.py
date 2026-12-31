"""Recipe R183: phantom zone probe replies and cache restore (issue 1546).

End-to-end regression for https://github.com/ramses-rf/ramses_cc/issues/1546:

1. The controller answers probes for an unconfigured zone slot with
   null/default ``RP`` payloads (``30C9``/``2349``).  Those packets are
   saved in the packet cache.
2. A null/empty cache-schema entry for the same zone is seeded to model
   installations that already persisted the phantom zone.
3. After a cold restart, neither the cached schema entry nor the cached
   probe replies may recreate the zone child device/entities, and the
   next cache save must not write the empty zone back.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

from ..base import Recipe, RecipeContext
from ..const import CTL, HGI, TRV
from ..helpers import (
    _get_ramses_cc_entry_id,
    call_service,
    get_cached_schema,
    get_persistent_notifications,
    get_ramses_storage,
    load_profile_yaml,
    wait_for_async,
    wait_for_transport_ready,
    write_ramses_storage,
    ws_send,
)
from ..profile import _build_yaml

_ZONE = "07"
_ZONE_CHILD = f"{CTL}_{_ZONE}"
_NOTIFICATION_ID = "ramses_cc_schema_orphans"

# RP payloads for unconfigured zone slot 07: null temperature and the
# controller's default 20.0 C / auto-mode response seen in the issue log.
_P30C9_NULL = "077FFF"
_P2349_DEFAULT = "070DAC00FFFFFF"


def _profile_yaml() -> str:
    """Build a one-zone owner-tracked profile without zone 07."""
    kl = {
        HGI: {"class": "HGI"},
        CTL: {"class": "CTL"},
        TRV: {"class": "TRV"},
    }
    schema: dict[str, Any] = {
        "_owner": "me",
        "main_tcs": CTL,
        CTL: {
            "_class": "CTL",
            "_owner": "me",
            "zones": {
                "00": {
                    "_name": "Control zone",
                    "class": "radiator_valve",
                    "actuators": [TRV],
                },
            },
        },
        TRV: {"_class": "TRV", "_owner": "me"},
    }
    return _build_yaml(kl, schema)


def _cached_zones() -> dict[str, Any]:
    ctl = get_cached_schema().get(CTL, {})
    zones = ctl.get("zones", {}) if isinstance(ctl, dict) else {}
    return zones if isinstance(zones, dict) else {}


def _cached_probe_packet_count() -> int:
    """Count the injected 30C9/2349 probe replies in the packet cache."""
    packets = get_ramses_storage().get("client_state", {}).get("packets", {})
    count = 0
    for packet in packets.values():
        if not isinstance(packet, dict):
            continue
        blob = json.dumps(packet, sort_keys=True)
        if _P30C9_NULL in blob or _P2349_DEFAULT in blob:
            count += 1
    return count


def _read_ramses_storage_file(ctx: RecipeContext) -> dict[str, Any]:
    """Read ramses_cc storage from the host mount, including while stopped."""
    try:
        with open(f"{ctx.instance.storage_path}/ramses_cc") as file:
            data = json.load(file)
    except OSError, json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _inject_probe_replies(ctx: RecipeContext) -> None:
    """Inject the two controller RP replies for unused zone slot 07."""
    for code, payload in (
        ("30C9", _P30C9_NULL),
        ("2349", _P2349_DEFAULT),
    ):
        call_service(
            ctx.token,
            "ramses_extras",
            "device_simulator_inject_message",
            {
                "source_id": CTL,
                "dst": ctx.instance.hgi_id,
                "code": code,
                "payload": payload,
                "verb": "RP",
            },
        )


class R183PhantomZoneProbeCacheIssue1546(Recipe):
    id = "R183"
    seq = 1830
    title = "Phantom zone probe replies do not survive cache restore (issue 1546)"
    tags = ("zones", "cache", "restart", "probe", "issue_1546")

    async def _entity_registry_entries(
        self, ctx: RecipeContext
    ) -> list[dict[str, Any]]:
        resp: Any = await ws_send(ctx.token, {"type": "config/entity_registry/list"})
        entities = resp if isinstance(resp, list) else resp.get("entities", [])
        if not isinstance(entities, list):
            return []
        return [entry for entry in entities if isinstance(entry, dict)]

    async def _zone_entities(
        self, ctx: RecipeContext, zone_index: str
    ) -> list[dict[str, Any]]:
        prefix = f"{CTL}_{zone_index}"
        return [
            entry
            for entry in await self._entity_registry_entries(ctx)
            if str(entry.get("unique_id", "")).startswith(prefix)
        ]

    async def _registry_device(
        self, ctx: RecipeContext, ramses_id: str
    ) -> dict[str, Any] | None:
        """Return the HA device-registry entry for a ramses child id."""
        try:
            resp: Any = await ws_send(
                ctx.token, {"type": "config/device_registry/list"}
            )
            devices = resp if isinstance(resp, list) else resp.get("devices", [])
            if not isinstance(devices, list):
                return None
            for dev in devices:
                if not isinstance(dev, dict):
                    continue
                for ident in dev.get("identifiers", []):
                    if (
                        isinstance(ident, (list, tuple))
                        and len(ident) == 2
                        and ident[0] == "ramses_cc"
                        and ident[1] == ramses_id
                    ):
                        return dev
        except Exception as err:  # noqa: BLE001
            print(f"    _registry_device error: {err}")
        return None

    async def _remove_zone_entity_entries(
        self, ctx: RecipeContext, zone_index: str
    ) -> None:
        """Remove entity-registry entries for one zone child id."""
        prefix = f"{CTL}_{zone_index}"
        for entry in await self._entity_registry_entries(ctx):
            unique_id = str(entry.get("unique_id", ""))
            if not unique_id.startswith(prefix):
                continue
            if entity_id := entry.get("entity_id"):
                print(f"  Removing entity registry entry {entity_id}")
                try:
                    await ws_send(
                        ctx.token,
                        {
                            "type": "config/entity_registry/remove",
                            "entity_id": entity_id,
                        },
                    )
                except RuntimeError as err:
                    print(f"    entity registry removal failed: {err}")

    async def _remove_stale_zone_entries(self, ctx: RecipeContext) -> None:
        """Clear stale zone 00/07 registry entries from earlier failed runs."""
        await self._remove_zone_entity_entries(ctx, "00")
        await self._remove_zone_entity_entries(ctx, _ZONE)

        stale_device = await self._registry_device(ctx, _ZONE_CHILD)
        if stale_device is None:
            return

        print(f"  Removing stale device registry entry for {_ZONE_CHILD}...")
        # Either removal path may write a removed_children tombstone.  That is
        # fine here because the profile loaded below replaces the schema and
        # clears that test-only tombstone again.
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "remove_device",
                {"device_id": _ZONE_CHILD},
            )
        except RuntimeError as err:
            print(f"    remove_device cleanup failed: {str(err)[:120]}")
            entry_id = _get_ramses_cc_entry_id()
            if entry_id:
                try:
                    await ws_send(
                        ctx.token,
                        {
                            "type": "config/device_registry/remove_config_entry",
                            "config_entry_id": entry_id,
                            "device_id": stale_device["id"],
                        },
                    )
                except RuntimeError as ws_err:
                    print(f"    device registry cleanup failed: {ws_err}")

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 183: phantom zone probe/cache restore (issue 1546)")

        # Make notification assertions independent of earlier recipes/runs.
        try:
            call_service(
                ctx.token,
                "persistent_notification",
                "dismiss",
                {"notification_id": _NOTIFICATION_ID},
            )
        except RuntimeError:
            pass

        await self._remove_stale_zone_entries(ctx)

        print("  Loading one-zone owner-tracked profile (no zone 07)...")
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

        async def _zone00_registered() -> bool:
            return bool(await self._zone_entities(ctx, "00"))

        zone00_ready = await wait_for_async(
            _zone00_registered,
            timeout=45,
            interval=2.0,
            msg="for control zone 00 climate entity to register",
            floor=12.0,
        )
        zone00_entries = await self._zone_entities(ctx, "00")
        ctx.check(
            "control zone 00 is registered before probe injection",
            zone00_ready,
            f"entries={[e.get('entity_id') for e in zone00_entries]}",
        )
        if not zone00_ready:
            return

        print(f"  Injecting null/default RP probe replies for {_ZONE_CHILD}...")
        _inject_probe_replies(ctx)
        ctx.wait(3, "for probe replies to be ingested", floor=2.0)

        print("  Saving injected probe replies to the packet cache...")
        try:
            call_service(ctx.token, "ramses_cc", "sync_topology")
        except RuntimeError as err:
            print(f"  sync_topology failed: {err}")
        ctx.wait_for_schema_stable(timeout=15, msg="for initial cache save")

        probe_packets = _cached_probe_packet_count()
        ctx.check(
            "injected probe replies are present in packet cache",
            probe_packets >= 2,
            f"matching_cached_packets={probe_packets}",
        )
        if probe_packets < 2:
            return

        if not get_ramses_storage():
            ctx.check("ramses_cc storage exists before seeding", False, "empty")
            return

        # Remove the control zone's registry entry after the initial
        # discovery pass.  Its post-restart return then proves that HA
        # discovery ran again and had a full opportunity to register zone 07.
        print("  Removing control zone entity registry entries before restart...")
        await self._remove_zone_entity_entries(ctx, "00")

        print("  Stopping ha-sim to seed the null cache-only zone...")
        stop = subprocess.run(
            ["docker", "stop", ctx.instance.name],
            capture_output=True,
            timeout=30,
        )
        stopped = stop.returncode == 0
        ctx.check(
            "ha-sim stopped before cache edit",
            stopped,
            (stop.stderr or stop.stdout).decode(errors="replace")[:120],
        )
        if not stopped:
            return

        ctx.wait(2, "for container to stop", floor=2.0)
        # Re-read after the container has stopped: the helper's docker-exec
        # reader cannot run against a stopped container, and this also avoids
        # overwriting any cache write that landed just before shutdown.
        storage = _read_ramses_storage_file(ctx)
        if not storage:
            print("  ramses_cc storage missing after container stop")
            wrote = False
        else:
            cached_schema = storage.setdefault("client_state", {}).setdefault(
                "schema", {}
            )
            ctl_entry = cached_schema.setdefault(CTL, {})
            zones = ctl_entry.setdefault("zones", {})
            zones[_ZONE] = {
                "_name": None,
                "class": None,
                "sensor": None,
                "actuators": [],
            }
            wrote = write_ramses_storage(storage)
        print("  Starting ha-sim to restore the seeded cache...")
        start = subprocess.run(
            ["docker", "start", ctx.instance.name],
            capture_output=True,
            timeout=30,
        )
        started = start.returncode == 0
        ctx.check(
            "null cache-only zone written to .storage/ramses_cc",
            wrote,
            "write_ramses_storage returned False",
        )
        ctx.check(
            "ha-sim started after cache edit",
            started,
            (start.stderr or start.stdout).decode(errors="replace")[:120],
        )
        if not wrote or not started:
            return

        ha_ready = ctx.wait_for_ha_ready(timeout=30)
        ctx.check("HA ready after cache-seed restart", ha_ready)
        if not ha_ready:
            return
        ctx.refresh_token()
        cc_loaded = ctx.wait_for_ramses_cc_loaded(timeout=30)
        ctx.check("ramses_cc loaded after cache-seed restart", cc_loaded)
        if not cc_loaded:
            return
        wait_for_transport_ready(timeout=30)

        # Zone 00 must be recreated by the post-restart discovery pass.  Its
        # entity registry entry was removed before the restart, so its return
        # proves discovery ran again and could have registered zone 07.
        zone00_after = await wait_for_async(
            _zone00_registered,
            timeout=60,
            interval=2.0,
            msg="for control zone 00 to be rediscovered after restart",
            floor=15.0,
        )
        zone00_entries = await self._zone_entities(ctx, "00")
        ctx.check(
            "control zone 00 rediscovered after restart",
            zone00_after,
            f"entries={[e.get('entity_id') for e in zone00_entries]}",
        )
        if not zone00_after:
            return

        zone07_entries = await self._zone_entities(ctx, _ZONE)
        ctx.check(
            "cached probe replies do not create zone 07 entities",
            not zone07_entries,
            f"entries={[e.get('entity_id') for e in zone07_entries]}",
        )

        zone07_device = await self._registry_device(ctx, _ZONE_CHILD)
        ctx.check(
            "cache-only empty zone does not create a registry child",
            zone07_device is None,
            f"device={zone07_device.get('id') if zone07_device else 'none'}",
        )

        notifications = await get_persistent_notifications(ctx.token)
        notification_blob = json.dumps(notifications, sort_keys=True)
        ctx.check(
            "no schema-orphan notification for phantom zone 07",
            _ZONE_CHILD not in notification_blob,
            notification_blob[:240],
        )

        print("  Forcing a post-restart cache save...")
        try:
            call_service(ctx.token, "ramses_cc", "sync_topology")
        except RuntimeError as err:
            print(f"  post-restart sync_topology failed: {err}")
        ctx.wait_for_schema_stable(timeout=15, msg="for post-restart cache save")

        cached_zones = _cached_zones()
        ctx.check(
            "empty cache-only zone is not written back after restart",
            _ZONE not in cached_zones,
            f"cached_zones={sorted(cached_zones)}",
        )
