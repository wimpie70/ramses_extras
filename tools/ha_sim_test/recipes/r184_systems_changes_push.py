"""Recipe R184: systems/changes pushes config-entry changes end-to-end.

The panel cannot see the ramses_cc config entry change — without the
``ramses_extras/ramses_rf_ui/systems/changes`` subscription it finds a
new schema only on its refresh timer.  This recipe is the end-to-end
regression for the push path (issue 484, slice 1):

- the subscription is accepted, and quiet time pushes nothing;
- a schema edit by hand (``zones/assign`` moving a TRV) makes ramses_cc
  reload, and pushes exactly ``{"changed": ["schema"]}`` once that
  reload has settled — not before, so a read right after the push is
  already the new state;
- moving the device back pushes again, so a subscriber is told about
  every change, not only the first.

The classification of a change into schema/options is unit-tested in
``tests/features/ramses_rf_ui/test_websocket_commands.py``; what only a
live sim proves is that the push survives the reload it announces and
arrives after it.  The TRV ends where it started.

With a ramses_cc that has a change event entity (slice 2), what does not
touch the config entry is pushed as ``discovery``: a device the scan newly
hears, and discarding it.  Such pushes can also come on their own, so the
schema checks look past them.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from ..base import Recipe, RecipeContext
from ..const import CTL, TRV
from ..helpers import (
    WsSubscription,
    call_service,
    get_entities,
    get_schema,
    is_ramses_cc_loaded,
    load_profile_yaml,
    wait_for_async,
    ws_send,
)
from ..profile import mixed_yaml

_WS_CHANGES = "ramses_extras/ramses_rf_ui/systems/changes"
_WS_TREE = "ramses_extras/ramses_rf_ui/systems/tree"
_WS_ASSIGN = "ramses_extras/ramses_rf_ui/zones/assign"


def _schema_events(events: list[dict]) -> list[dict]:
    """Return the pushes about the config entry, not discovery or gateways."""
    return [e for e in events if {"schema", "options"} & set(e.get("changed", []))]


def _zone_actuators(schema: dict, idx: str) -> list[str]:
    """Return the actuator ids of one zone of the sim controller."""
    zone = schema.get(CTL, {}).get("zones", {}).get(idx, {})
    return zone.get("actuators") or []


class R184SystemsChangesPush(Recipe):
    """systems/changes pushes schema changes once the reload settles."""

    id = "R184"
    seq = 1840
    title = "systems/changes pushes entry changes"

    async def _ws(self, ctx: RecipeContext, msg: dict) -> Any:
        """ws_send with an auto-refreshed token (reloads drop tokens)."""
        return await ws_send(ctx.token, msg, refresh_token=lambda: ctx.refresh_token())

    async def _move_trv(self, ctx: RecipeContext, zone_idx: str) -> None:
        """Move the sim TRV to a zone; raise (a failed check) on refusal."""
        await self._ws(
            ctx,
            {
                "type": _WS_ASSIGN,
                "device_id": TRV,
                "device_type": "TRV",
                "controller_id": CTL,
                "zone_idx": zone_idx,
            },
        )

    def _trv_zone_in_tree(self, tree: dict) -> str | None:
        """Return the zone index the systems tree places the TRV in."""
        for controller in tree.get("systems") or []:
            if controller.get("id") != CTL:
                continue
            for zone in controller.get("zones") or []:
                for device in zone.get("devices") or []:
                    if device.get("id") == TRV:
                        return str(zone.get("idx") or zone.get("id") or "").split("_")[
                            -1
                        ]
        return None

    async def _check_discovery_push(
        self, ctx: RecipeContext, sub: WsSubscription
    ) -> None:
        """A device the scan newly hears, then discards, is pushed."""
        states = await asyncio.to_thread(get_entities, ctx.token)
        if not any(
            "changed" in (s.get("attributes", {}).get("event_types") or [])
            for s in states
        ):
            print("  this ramses_cc has no change event: discovery not checked")
            return

        # Let what the moves above changed in discovery be told first.
        await asyncio.sleep(15)
        # An id that no run before this one has used.
        device_id = f"04:{180000 + int(time.time()) % 19999:06d}"
        steps = (
            (
                "a newly heard device",
                "ramses_extras",
                "device_simulator_inject_message",
                {
                    "source_id": device_id,
                    "dst": CTL,
                    "code": "30C9",
                    "payload": "000834",
                    "verb": " I",
                },
            ),
            (
                "discarding that device",
                "ramses_cc",
                "discard_discovered_device",
                {"device_id": device_id},
            ),
        )
        for label, domain, service, data in steps:
            seen = len(sub.events)
            try:
                await asyncio.to_thread(call_service, ctx.token, domain, service, data)
            except Exception as e:  # noqa: BLE001 - reported as a failed check
                ctx.check(f"{service} accepted", False, str(e)[:160])
                return
            ctx.check(f"{service} accepted", True)

            async def _told(seen: int = seen) -> bool:
                return any("discovery" in e["changed"] for e in sub.events[seen:])

            ctx.check(
                f"{label} is pushed as discovery",
                await wait_for_async(
                    _told, timeout=60, msg="for the discovery push", floor=45
                ),
                f"events={sub.events[seen:]}",
            )

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 184: systems/changes push")

        # --- 1. Baseline: the TRV sits in zone 03 of the mixed profile ---
        if TRV not in _zone_actuators(get_schema(), "03"):
            print("  mixed baseline missing or TRV moved — reloading mixed...")
            await load_profile_yaml(
                ctx.token,
                mixed_yaml(),
                refresh_token=lambda: ctx.refresh_token(),
            )

            async def _baseline_ready() -> bool:
                return TRV in _zone_actuators(get_schema(), "03")

            if not await wait_for_async(
                _baseline_ready, timeout=90, msg="for mixed baseline"
            ):
                ctx.check("mixed baseline with the TRV in zone 03", False)
                return
        ctx.check(
            "baseline: the TRV sits in zone 03",
            TRV in _zone_actuators(get_schema(), "03"),
            f"actuators={_zone_actuators(get_schema(), '03')}",
        )

        # --- 2. Subscribe; quiet time pushes nothing ----------------------
        sub = WsSubscription(ctx.token, _WS_CHANGES)
        try:
            try:
                await sub.start()
                ctx.check("systems/changes subscription accepted", True)
            except RuntimeError as e:
                ctx.check("systems/changes subscription accepted", False, str(e)[:120])
                return

            ctx.wait(5, "quiet time — no change, so no push")
            ctx.check(
                "quiet time pushes nothing",
                not _schema_events(sub.events),
                f"events={sub.events}",
            )

            # --- 3. A schema edit pushes exactly ["schema"] ----------------
            try:
                await self._move_trv(ctx, "04")
                moved = True
            except RuntimeError as e:
                ctx.check("zones/assign moves the TRV", False, str(e)[:120])
                moved = False
            if moved:
                ctx.check("zones/assign moves the TRV", True)

            # Watch the reload the write causes while the push is on
            # its way: when the entry is seen not loaded, the push can
            # only have come after it settled — a trivial settle (no
            # reload at all, or a push that does not wait) is caught.
            watching = True
            reload_seen = False

            async def _watch_reload() -> None:
                nonlocal reload_seen
                while watching:
                    if not await asyncio.to_thread(is_ramses_cc_loaded):
                        reload_seen = True
                    await asyncio.sleep(0.2)

            watcher = asyncio.ensure_future(_watch_reload())
            try:
                event = await sub.wait_event(
                    lambda e: "schema" in e.get("changed", []), timeout=60
                )
            finally:
                watching = False
                watcher.cancel()
                try:
                    await watcher
                except asyncio.CancelledError:
                    pass
            ctx.check(
                "the schema edit pushes an event",
                event is not None,
                f"events={sub.events} error={sub.error}",
            )
            ctx.check(
                "the write really causes a reload",
                reload_seen,
                "ramses_cc never left LOADED while the push was on its way",
            )
            ctx.check(
                "the change is exactly the schema",
                event is not None and event.get("changed") == ["schema"],
                f"event={event}",
            )

            # The push comes after the reload it announces: a read right
            # after it is the new state already, not the old one.
            if event is not None:
                tree = await self._ws(ctx, {"type": _WS_TREE})
                ctx.check(
                    "the tree is the new state when the push arrives",
                    self._trv_zone_in_tree(tree) == "04",
                    f"zone={self._trv_zone_in_tree(tree)}",
                )

            # --- 4. Moving back pushes again -------------------------------
            before = len(_schema_events(sub.events))
            try:
                await self._move_trv(ctx, "03")
            except RuntimeError as e:
                ctx.check("TRV restored to zone 03", False, str(e)[:120])

            async def _pushed_again() -> bool:
                return len(_schema_events(sub.events)) > before

            pushed_again = await wait_for_async(
                _pushed_again,
                timeout=60,
                msg="for the second push",
                floor=45,
            )
            ctx.check(
                "moving back pushes a second event",
                pushed_again,
                f"events={sub.events}",
            )
            ctx.check(
                "the second change is exactly the schema too",
                pushed_again
                and _schema_events(sub.events)[-1].get("changed") == ["schema"],
                f"events={sub.events}",
            )

            # And the sim ends clean: the TRV back in zone 03, in the
            # schema itself rather than only in the tree.
            if pushed_again:
                tree = await self._ws(ctx, {"type": _WS_TREE})
                ctx.check(
                    "the TRV ends back in zone 03",
                    self._trv_zone_in_tree(tree) == "03"
                    and TRV in _zone_actuators(get_schema(), "03"),
                    f"zone={self._trv_zone_in_tree(tree)}",
                )

            await self._check_discovery_push(ctx, sub)
        finally:
            await sub.stop()
