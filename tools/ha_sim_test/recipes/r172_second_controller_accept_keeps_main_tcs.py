"""Recipe R172: accepting a second controller keeps ``main_tcs`` (issue 1500).

ramses_cc issue 1500: the CTL branch of ``generate_schema_entry`` always
emits ``main_tcs: <device_id>``, and the accept paths merge the fragment
with precedence — so accepting a second controller silently replaced an
existing ``main_tcs``, redirecting every controller-less accept to the
wrong system.

The recipe, on a schema without ``main_tcs``:

- accepts a first discovered controller ``01:200010`` — ``main_tcs``
  must be set to it (the none-exists case is unchanged);
- accepts a second discovered controller ``01:200011`` — ``main_tcs``
  must still be ``01:200010`` (the bug would overwrite it).

Both controllers are removed again at the end.  The scan engine
classifies an ``01:`` device as a CTL by prefix, so plain 1FC9
heartbeats suffice for discovery.

Timing note: accepting a controller reloads ramses_cc, which restarts
the discovery scan — evidence seen by the old scan is lost.  The second
controller's heartbeats are therefore injected only after the first
accept's reload has settled.
"""

from __future__ import annotations

import time

from ..base import Recipe, RecipeContext
from ..helpers import (
    call_service,
    get_docker_logs,
    get_schema_retry,
    wait_for,
    wait_for_discovered_device,
    wait_for_transport_ready,
    ws_send,
)

_CTL_1 = "01:200010"
_CTL_2 = "01:200011"


class R172SecondControllerAcceptKeepsMainTcs(Recipe):
    id = "R172"
    seq = 1720
    title = "accepting a second controller keeps main_tcs (issue 1500)"

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 172: second controller accept — main_tcs kept")

        # Fresh start: empty schema — no main_tcs at all.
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

        # Wait for the new DiscoveryScan before injecting (see R11).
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

        # Baseline: fresh_start should leave no main_tcs, but state can
        # leak across runs.  A main_tcs only counts as a baseline when it
        # is valid — pointing at a controller present in the schema; a
        # stale one is self-healing territory for the fix, not a baseline.
        schema0 = get_schema_retry()
        baseline = schema0.get("main_tcs")
        baseline_valid = isinstance(baseline, str) and isinstance(
            schema0.get(baseline), dict
        )
        print(f"  baseline main_tcs={baseline} (valid={baseline_valid})")
        # anchor: what main_tcs must read after each accept
        anchor = baseline if baseline_valid else _CTL_1

        # ── First controller: discovery + accept ─────────────────────
        print(f"  Injecting 1FC9 heartbeats from {_CTL_1}...")
        for i in range(3):
            try:
                call_service(
                    ctx.token,
                    "ramses_extras",
                    "device_simulator_inject_message",
                    {
                        "source_id": _CTL_1,
                        "code": "1FC9",
                        "payload": "0030C912E294",
                        "verb": "I",
                    },
                )
            except RuntimeError as e:
                print(f"  Inject {i} failed: {str(e)[:60]}")
            time.sleep(2)

        accepted_1 = wait_for_discovered_device(ctx.token, _CTL_1, timeout=30)
        ctx.check(
            f"first controller {_CTL_1} discovered and accepted",
            accepted_1,
            "accept_discovered_device never succeeded",
        )

        if accepted_1:
            ctx.wait_for_ramses_cc_reload(timeout=30)
            wait_for(
                lambda: _CTL_1 in get_schema_retry(max_tries=1),
                timeout=20,
                interval=2,
                msg="for the first controller to land in the schema",
                floor=3.0,
            )
            schema1 = get_schema_retry(max_tries=2)
            if baseline_valid:
                ctx.check(
                    "first accept keeps an existing valid main_tcs",
                    schema1.get("main_tcs") == baseline,
                    f"main_tcs={schema1.get('main_tcs')}, baseline={baseline}",
                )
            else:
                ctx.check(
                    "main_tcs set to the first controller",
                    schema1.get("main_tcs") == _CTL_1,
                    f"main_tcs={schema1.get('main_tcs')}",
                )

        # ── Second controller: discovery + accept ────────────────────
        # The accept above reloaded ramses_cc — the scan restarted, so
        # inject the second controller's heartbeats only now.
        wait_for_transport_ready(timeout=30)
        print(f"  Injecting 1FC9 heartbeats from {_CTL_2}...")
        for i in range(3):
            try:
                call_service(
                    ctx.token,
                    "ramses_extras",
                    "device_simulator_inject_message",
                    {
                        "source_id": _CTL_2,
                        "code": "1FC9",
                        "payload": "0030C912E294",
                        "verb": "I",
                    },
                )
            except RuntimeError as e:
                print(f"  Inject {i} failed: {str(e)[:60]}")
            time.sleep(2)

        accepted_2 = wait_for_discovered_device(ctx.token, _CTL_2, timeout=30)
        ctx.check(
            f"second controller {_CTL_2} discovered and accepted",
            accepted_2,
            "accept_discovered_device never succeeded",
        )

        if accepted_2:
            ctx.wait_for_ramses_cc_reload(timeout=30)
            # The schema save is debounced — poll until the second
            # controller itself has landed, then read main_tcs.
            wait_for(
                lambda: _CTL_2 in get_schema_retry(max_tries=1),
                timeout=20,
                interval=2,
                msg="for the second controller to land in the schema",
                floor=3.0,
            )
            schema2 = get_schema_retry(max_tries=2)
            ctx.check(
                "main_tcs unchanged after second accept",
                schema2.get("main_tcs") == anchor,
                f"main_tcs={schema2.get('main_tcs')}, expected={anchor} "
                "(issue 1500: an accept must not overwrite it)",
            )
            ctx.check(
                "second controller in the schema",
                _CTL_2 in schema2,
                f"keys={[k for k in schema2 if k.startswith('01:')]}",
            )

        # ── Cleanup: remove both controllers ─────────────────────────
        for ctl in (_CTL_2, _CTL_1):
            try:
                call_service(
                    ctx.token, "ramses_cc", "remove_device", {"device_id": ctl}
                )
                ctx.wait_for_ramses_cc_reload(timeout=20)
            except RuntimeError as e:
                print(f"  cleanup remove_device {ctl} failed: {str(e)[:60]}")
