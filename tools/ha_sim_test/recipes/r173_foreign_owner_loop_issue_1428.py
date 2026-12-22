"""Recipe R173: Foreign-owner accept dead end and revival (issue 1428).

ramses_cc issue 1428: a device accepted with an owner that matches no
gateway (e.g. a display name mistaken for a label) is treated as foreign —
excluded from the gateway's known_list and hidden from discovery.  Nothing
explained why no entities appeared, and re-accepting never stuck.

This recipe drives the user-visible loop end to end:

1. A simulated TRV is discovered and accepted with a foreign owner.
   Expected: the service logs a foreign-owner WARNING, the schema entry
   carries the foreign ``_owner``, and NO entity is created even though
   the device keeps broadcasting (the core symptom of the issue).
2. The device is re-accepted with the installation's root owner — the
   documented recovery path.  Expected: the schema ``_owner`` is
   corrected and the entity IS created, proving the revival roundtrip.

The discovery-metadata flip to REMOVED happens on the 5-minute sync
checkpoint and is covered by unit tests instead; the entity-level
roundtrip asserted here does not depend on it.
"""

from __future__ import annotations

import time

from ..base import Recipe, RecipeContext
from ..helpers import (
    call_service,
    find_entity_for_device,
    get_docker_logs,
    get_entities,
    get_schema_retry,
    grep_ha_log,
    wait_for,
    wait_for_transport_ready,
    ws_send,
)


class R173ForeignOwnerLoopIssue1428(Recipe):
    id = "R173"
    seq = 1730
    title = "Foreign-owner accept dead end and revival (issue 1428)"

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 173: foreign-owner loop (issue 1428)")

        new_trv = "04:200073"
        foreign_owner = "neighbour"

        # --- Setup: fresh profile, discovery scan running ---------------
        print("  Loading fresh_start_allow_unknown_devices_fast_heartbeat...")
        try:
            await ws_send(
                ctx.token,
                {
                    "type": "ramses_extras/device_simulator/load_profile",
                    "profile": "fresh_start_allow_unknown_devices_fast_heartbeat",
                    "speed": 0.01,
                    "preload_schema": False,
                    "reload_ramses_cc": True,
                    "enable_auto_answer": True,
                },
            )
        except RuntimeError as e:
            print(f"  Profile load failed: {e}")

        ctx.wait_for_ramses_cc_reload(timeout=20)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        def _count_discovery_starts() -> int:
            return get_docker_logs().count(
                "DiscoveryManager: started (passive scan running)"
            )

        _starts_before = _count_discovery_starts()
        wait_for(
            lambda: _count_discovery_starts() > _starts_before,
            timeout=30,
            interval=2,
            msg="for DiscoveryManager to start",
            floor=15.0,
        )
        wait_for_transport_ready(timeout=30)

        # --- Discover the TRV -------------------------------------------
        print(f"  Injecting 1FC9 heartbeats from {new_trv}...")
        for i in range(3):
            try:
                call_service(
                    ctx.token,
                    "ramses_extras",
                    "device_simulator_inject_message",
                    {
                        "source_id": new_trv,
                        "code": "1FC9",
                        "payload": "0030C912E294",
                        "verb": "I",
                    },
                )
            except RuntimeError as e:
                print(f"  Inject {i} failed: {str(e)[:60]}")
            time.sleep(2)

        # --- Accept with a FOREIGN owner --------------------------------
        print(f"  Accepting {new_trv} with foreign owner {foreign_owner!r}...")
        accept_ok = False
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "accept_discovered_device",
                {"device_id": new_trv, "owner": foreign_owner},
            )
            accept_ok = True
        except RuntimeError as e:
            print(f"  accept failed: {str(e)[:80]}")

        ctx.check(
            "accept with foreign owner succeeds at service level",
            accept_ok,
            "accept_discovered_device raised",
        )
        if not accept_ok:
            return

        # 1. The foreign-owner warning must be logged (new in the fix)
        def _warning_logged() -> bool:
            lines = grep_ha_log("foreign", since_lines=400)
            return any(new_trv in line for line in lines)

        wait_for(
            _warning_logged,
            timeout=10,
            interval=1,
            msg="for foreign-owner warning in log",
            floor=2.0,
        )
        warning_lines = [
            line for line in grep_ha_log("foreign", since_lines=400) if new_trv in line
        ]
        ctx.check(
            "foreign-owner warning logged",
            bool(warning_lines),
            "no WARNING mentioning the device and foreign treatment",
        )

        # 2. Schema entry carries the foreign owner (the config-entry
        #    storage write is async — poll for it)
        def _schema_owner() -> str | None:
            return get_schema_retry().get(new_trv, {}).get("_owner")

        wait_for(
            lambda: _schema_owner() == foreign_owner,
            timeout=15,
            interval=2,
            msg="for schema _owner to land in storage",
            floor=3.0,
        )
        ctx.check(
            "schema entry has foreign _owner",
            _schema_owner() == foreign_owner,
            f"_owner={_schema_owner()!r}",
        )

        # 3. No entity is created — the core symptom — even though the
        #    device keeps broadcasting
        print("  Injecting temperature + waiting — entity must NOT appear...")
        try:
            call_service(
                ctx.token,
                "ramses_extras",
                "device_simulator_inject_message",
                {
                    "source_id": new_trv,
                    "code": "30C9",
                    "payload": "00210A",
                    "verb": "I",
                },
            )
        except RuntimeError:
            pass
        ctx.wait(8, "giving entity creation a chance to wrongly happen", floor=6.0)
        entities = get_entities(ctx.token)
        ctx.check(
            "no entity created for foreign-owned device",
            find_entity_for_device(entities, new_trv) is None,
            "entity exists despite foreign owner — gating broken",
        )

        # --- Recovery: re-accept with the root owner --------------------
        schema_now = get_schema_retry()
        root_owner = schema_now.get("_owner") or "me"
        print(f"  Re-accepting {new_trv} with root owner {root_owner!r}...")
        reaccept_ok = False
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "accept_discovered_device",
                {"device_id": new_trv, "owner": root_owner},
            )
            reaccept_ok = True
        except RuntimeError as e:
            print(f"  re-accept failed: {str(e)[:80]}")

        ctx.check(
            "re-accept with root owner succeeds",
            reaccept_ok,
            "re-accept raised",
        )
        if not reaccept_ok:
            return

        # 4. Schema owner corrected (storage write is async — poll)
        wait_for(
            lambda: _schema_owner() == root_owner,
            timeout=15,
            interval=2,
            msg="for corrected _owner to land in storage",
            floor=3.0,
        )
        ctx.check(
            "schema _owner corrected to root owner",
            _schema_owner() == root_owner,
            f"_owner={_schema_owner()!r}",
        )

        # 5. The entity now appears — the revival roundtrip
        print("  Injecting temperature again after correction...")
        try:
            call_service(
                ctx.token,
                "ramses_extras",
                "device_simulator_inject_message",
                {
                    "source_id": new_trv,
                    "code": "30C9",
                    "payload": "00210A",
                    "verb": "I",
                },
            )
        except RuntimeError:
            pass

        def _entity_created() -> bool:
            return find_entity_for_device(get_entities(ctx.token), new_trv) is not None

        wait_for(
            _entity_created,
            timeout=20,
            interval=2,
            msg="for entity creation after owner correction",
            floor=4.0,
        )
        ctx.check(
            "entity created after owner correction (revival roundtrip)",
            _entity_created(),
            "entity never appeared — revival broken",
        )

        # --- Cleanup: restore mixed profile for subsequent recipes ------
        print("  Reloading mixed profile...")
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
            ctx.wait_for_ramses_cc_reload(timeout=20)
        except RuntimeError as e:
            print(f"  Mixed profile reload failed: {e}")
