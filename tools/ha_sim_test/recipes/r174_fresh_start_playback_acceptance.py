"""Recipe R174: fresh-start playback discovery + accept ordering (peter_nash).

End-to-end validation of the real-world onboarding flow the panel is
built for — a fresh schema, a foreign system discovered passively from
a packet-log playback, and the accept ordering the panel gates on:

- Starts from the ``fresh_start_allow_unknown_devices_fast_heartbeat``
  profile: empty schema, fast heartbeat scaling, auto-answer on.
- Replays the peter_nash controller conversation
  (``heat_ctl_01_216136_packet_log(1)``) at 2x speed with a fixed 0.1s
  inter-message gap and the recorded answers intact — the same settings
  as the manual validation run.
- The passive scan discovers the recording's devices: the controller
  ``01:216136``, its TRVs, the DHW sensor, the OTB and the gateway.
- ``discovery/devices`` accept-gate payload starts with neither
  ``hgi`` nor ``controller`` accepted, and flips as the accepts land
  in order: gateway first, then the controller, then zone devices.
- Accepted devices carry ``_owner: me`` in the schema; accepting the
  controller establishes it as ``main_tcs``.
- The child-id invariant holds throughout: no ``01:216136_04`` style
  review-note ids leak into ``discovery/devices``.

The recipe is tagged ``slow`` — a full run takes on the order of ten
minutes because the scan engine is deliberately patient — so it does
not run in the default suite.  Run it explicitly::

    python -m tools.ha_sim_test R174

Note: the positive ``zones/use_name`` path is not covered here — zone
name mismatches do not appear naturally in this flow (the topology
sync copies the controller's names verbatim), and engineering one
needs a schema rename behind ramses_cc's back, which is brittle.
The negative path (refusal without a mismatch) is covered in R167.
"""

from __future__ import annotations

import asyncio
import subprocess

from ..base import Recipe, RecipeContext
from ..const import HGI
from ..helpers import (
    call_service,
    get_current_instance,
    get_schema,
    wait_for,
    wait_for_async,
    wait_for_transport_ready,
    ws_send,
)
from .r167_ramses_rf_ui_feature_lifecycle import (
    _config_entry,
    _enabled_features,
    _ha_post,
    _set_features,
)

_FEATURE_DIR = (
    "/config/custom_components/ramses_extras/features/ramses_rf_ui/__init__.py"
)
_WS_DISCOVERY = "ramses_extras/ramses_rf_ui/discovery/devices"
_WS_OWNER = "ramses_extras/ramses_rf_ui/devices/owner"
_WS_LOAD_PROFILE = "ramses_extras/device_simulator/load_profile"
_WS_START_SCENARIO = "ramses_extras/device_simulator/start_scenario"
_WS_STOP_SCENARIO = "ramses_extras/device_simulator/stop_scenario"

_CTL = "01:216136"  # peter_nash controller
_CONVERSATION = "heat_ctl_01_216136_packet_log(1)"
# A TRV of the recording — used for the zone-device accept checks.
_TRV = "04:056673"


def _clear_schema_via_options_flow(token: str, entry_id: str) -> None:
    """Empty the ramses_cc schema through its own options flow.

    The fresh_start profile load deliberately preserves an existing
    schema (enforce_known_list=False needs it for the known_list), so
    a truly empty schema needs the same action the manual flow used:
    the ``clear_cache`` step of the ramses_cc options flow with all
    three boxes ticked.  The flow unloads the entry, wipes schema +
    packets + discovery state, sets CONF_FRESH_START and re-setups.
    """
    flow = _ha_post(
        token,
        "/api/config/config_entries/options/flow",
        {"handler": entry_id},
    )
    flow_id = flow["flow_id"]
    step = _ha_post(
        token,
        f"/api/config/config_entries/options/flow/{flow_id}",
        {"next_step_id": "clear_cache"},
    )
    if step.get("step_id") != "clear_cache":
        raise RuntimeError(f"expected 'clear_cache' step, got {step}")
    result = _ha_post(
        token,
        f"/api/config/config_entries/options/flow/{flow_id}",
        {"clear_schema": True, "clear_packets": True, "clear_discovery": True},
    )
    # The flow aborts with 'cache_cleared' once the wipe is queued.
    if result.get("type") not in ("abort", "create_entry", "menu"):
        raise RuntimeError(f"clear_cache did not finish: {result}")


class R174FreshStartPlaybackAcceptance(Recipe):
    id = "R174"
    seq = 1740
    title = "Fresh-start playback discovery + accept ordering (peter_nash)"
    tags = ("ramses_rf_ui", "playback", "discovery", "accept-gate", "slow")

    async def _ws(self, ctx: RecipeContext, msg: dict) -> dict:
        """ws_send with an auto-refreshed token (reloads drop tokens)."""
        return await ws_send(ctx.token, msg, refresh_token=lambda: ctx.refresh_token())

    async def _discovery(self, ctx: RecipeContext) -> dict:
        try:
            return await self._ws(ctx, {"type": _WS_DISCOVERY})
        except RuntimeError:
            return {}

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 174: fresh-start playback + accept ordering")
        inst = get_current_instance()

        # --- 1. Preconditions: feature deployed + enabled -------------------
        deployed = (
            subprocess.run(
                ["docker", "exec", inst.name, "test", "-f", _FEATURE_DIR],
                capture_output=True,
            ).returncode
            == 0
        )
        ctx.check(
            "ramses_rf_ui feature deployed on ha-sim",
            deployed,
            "deploy the PR 358 checkout to custom_components first",
        )
        if not deployed:
            return

        extras_entry = _config_entry(inst.name, "ramses_extras")
        if extras_entry is None:
            ctx.check("ramses_extras config entry found", False, "no entry")
            return
        original_features = _enabled_features(extras_entry)
        was_enabled = "ramses_rf_ui" in original_features
        if not was_enabled:
            print("  Enabling ramses_rf_ui via the options flow...")
            try:
                _set_features(
                    ctx.token,
                    extras_entry["entry_id"],
                    sorted(original_features | {"ramses_rf_ui"}),
                )
            except RuntimeError as e:
                ctx.check("options flow enables ramses_rf_ui", False, str(e)[:150])
                return
            ctx.refresh_token()

            # Enabling reloads the extras entry — wait for the panel.
            async def _panel_up() -> bool:
                try:
                    panels = await self._ws(ctx, {"type": "get_panels"})
                except RuntimeError:
                    return False
                return "ramses-rf" in panels

            await wait_for_async(
                _panel_up, timeout=120, floor=60, msg="for extras reload + panel"
            )

        # --- 2. Fresh start: empty schema, fast heartbeat -------------------
        print("  Loading fresh_start_allow_unknown_devices_fast_heartbeat...")
        try:
            await self._ws(
                ctx,
                {
                    "type": _WS_LOAD_PROFILE,
                    "profile": "fresh_start_allow_unknown_devices_fast_heartbeat",
                    "speed": 0.01,
                    "preload_schema": False,
                    "reload_ramses_cc": True,
                    "enable_auto_answer": True,
                },
            )
        except RuntimeError as e:
            ctx.check("fresh_start profile loads", False, str(e)[:150])
            return
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()

        # The profile load preserves an existing schema by design — empty
        # it through the same clear-cache action the manual flow used.
        cc_entry = _config_entry(inst.name, "ramses_cc")
        if cc_entry is None:
            ctx.check("ramses_cc config entry found", False, "no entry")
            return
        print("  Clearing schema via the ramses_cc options flow...")
        try:
            _clear_schema_via_options_flow(ctx.token, cc_entry["entry_id"])
        except RuntimeError as e:
            ctx.check("clear_cache empties the schema", False, str(e)[:150])
            return
        ctx.wait_for_ramses_cc_reload(timeout=60)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        schema = get_schema()
        ctx.check(
            "discovery starts from an empty schema",
            _CTL not in schema
            and not any(k.startswith("04:") for k in schema if isinstance(k, str)),
            f"schema keys={sorted(k for k in schema if isinstance(k, str))[:8]}",
        )

        # --- 3. Baseline accept gate: nothing accepted yet -------------------
        async def _scan_up() -> bool:
            return bool((await self._discovery(ctx)).get("scan_enabled"))

        scan_up = await wait_for_async(
            _scan_up, timeout=60, floor=20, msg="for the passive scan"
        )
        ctx.check("passive device scan enabled", scan_up, "scan_enabled never true")
        if not scan_up:
            return

        discovery = await self._discovery(ctx)
        accepted = discovery.get("accepted") or {}
        ctx.check(
            "accept gate starts with nothing accepted",
            accepted.get("hgi") is False and accepted.get("controller") is False,
            f"accepted={accepted}",
        )

        # --- 4. Start the playback ------------------------------------------
        # A crashed earlier run can leave a playback active — stop it
        # best-effort or the exclusive start below conflicts.
        try:
            await self._ws(
                ctx,
                {"type": _WS_STOP_SCENARIO, "scenario": "device_playback"},
            )
        except RuntimeError:
            pass

        # The start-scenario handler awaits the whole playback inline —
        # the answer only comes back when the replay ends.  Hold the
        # websocket open in a background task (exactly what the panel's
        # persistent connection does in the manual flow) and verify the
        # start via the running-scenarios status instead.
        print(f"  Starting playback of {_CONVERSATION} @ 2.0x, gap 0.1s...")
        playback_task = asyncio.create_task(
            self._ws(
                ctx,
                {
                    "type": _WS_START_SCENARIO,
                    "scenario": "device_playback",
                    "params": {
                        "conversation": _CONVERSATION,
                        "speed": 2.0,
                        "inter_message_delay": 0.1,
                        # Recorded answers play back as captured — the scan
                        # sees the foreign system exactly as it was.
                    },
                },
            )
        )

        async def _playback_running() -> bool:
            try:
                status = await self._ws(ctx, {"type": "device_simulator/status"})
            except RuntimeError:
                return False
            return "device_playback" in (status.get("running_scenarios") or [])

        # floor=45: scenario registration is wall-clock server work
        # (measured ~30s on current master), not sim-time — the fast
        # heartbeat profile's wait scaling must not compress it away.
        playback_started = await wait_for_async(
            _playback_running,
            timeout=90,
            floor=45,
            msg="for playback to appear in running scenarios",
        )
        ctx.check(
            "playback starts",
            playback_started,
            "device_playback not in running_scenarios",
        )
        if not playback_started:
            playback_task.cancel()
            return

        # --- 5. Wait for the scan to discover the foreign system ------------
        async def _scan_has(*device_ids: str) -> bool:
            devices = (await self._discovery(ctx)).get("devices") or []
            seen = {str(d.get("device_id")) for d in devices}
            return all(d in seen for d in device_ids)

        async def _scan_has_hgi_and_ctl() -> bool:
            devices = (await self._discovery(ctx)).get("devices") or []
            seen = {str(d.get("device_id")) for d in devices}
            return any(d.startswith("18:") for d in seen) and _CTL in seen

        print("  Waiting for the scan to discover a gateway + the controller...")
        found_core = await wait_for_async(
            _scan_has_hgi_and_ctl,
            timeout=420,
            interval=10,
            floor=120,
            msg="for scan discovery of HGI + controller",
        )
        discovery = await self._discovery(ctx)
        seen = sorted(str(d.get("device_id")) for d in discovery.get("devices") or [])
        ctx.check(
            "scan discovers the playback gateway and controller",
            found_core,
            f"seen={seen}",
        )
        if not found_core:
            return

        # --- 6. Accept in order: HGI → controller → zone devices -------------
        async def _accept(device_id: str) -> bool:
            try:
                call_service(
                    ctx.token,
                    "ramses_cc",
                    "accept_discovered_device",
                    {"device_id": device_id, "owner": "me"},
                )
            except RuntimeError as e:
                print(f"  accept {device_id} failed: {str(e)[:100]}")
                return False
            # Mirror the panel flow: the accept service stores the owner as
            # _alias, not _owner (ramses-rf/ramses_cc issue 1485), so the
            # panel sets _owner explicitly right after accepting.  Retry —
            # the accept's schema merge must reach the config entry options
            # before devices/owner can find the device.
            for attempt in range(6):
                try:
                    await self._ws(
                        ctx,
                        {"type": _WS_OWNER, "device_id": device_id, "owner": "me"},
                    )
                    return True
                except RuntimeError as e:
                    if attempt == 5:
                        print(f"  devices/owner for {device_id} failed: {str(e)[:100]}")
                        return False
                    await asyncio.sleep(2)
            return False

        async def _gate() -> dict:
            return (await self._discovery(ctx)).get("accepted") or {}

        async def _scan_entry(device_id: str) -> dict:
            devices = (await self._discovery(ctx)).get("devices") or []
            return next((d for d in devices if d.get("device_id") == device_id), {})

        devices = (await self._discovery(ctx)).get("devices") or []
        hgi_id = next(
            (
                str(d.get("device_id"))
                for d in sorted(devices, key=lambda x: str(x.get("device_id")))
                if str(d.get("device_id", "")).startswith("18:")
            ),
            HGI,
        )
        print(f"  Accepting the gateway {hgi_id}...")
        hgi_accepted = await _accept(hgi_id)
        ctx.check("gateway accept call succeeds", hgi_accepted, "service error")
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)
        if hgi_accepted:

            async def _hgi_flipped() -> bool:
                return (await _gate()).get("hgi") is True

            flipped = await wait_for_async(
                _hgi_flipped, timeout=30, msg="for the hgi gate flip"
            )
            gate = await _gate()
            ctx.check(
                "accept gate: hgi accepted, controller not yet",
                flipped and gate.get("controller") is not True,
                f"accepted={gate}",
            )

        print(f"  Accepting the controller {_CTL}...")
        ctl_accepted = await _accept(_CTL)
        ctx.check("controller accept call succeeds", ctl_accepted, "service error")
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)
        if ctl_accepted:

            async def _ctl_flipped() -> bool:
                return (await _gate()).get("controller") is True

            flipped = await wait_for_async(
                _ctl_flipped, timeout=30, msg="for the controller gate flip"
            )
            gate = await _gate()
            ctx.check(
                "accept gate: controller accepted after the gateway",
                flipped,
                f"accepted={gate}",
            )

            async def _ctl_owner_me() -> bool:
                return (await _scan_entry(_CTL)).get("schema_owner") == "me"

            owner_ok = await wait_for_async(
                _ctl_owner_me, timeout=30, msg="for controller owner in schema"
            )
            ctx.check(
                "controller accepted with _owner me",
                owner_ok,
                f"scan_entry={await _scan_entry(_CTL)}",
            )
            wait_for(
                lambda: get_schema().get("main_tcs") == _CTL,
                timeout=30,
                msg="for main_tcs in the stored schema",
            )
            schema = get_schema()
            ctx.check(
                "controller becomes main_tcs",
                schema.get("main_tcs") == _CTL,
                f"main_tcs={schema.get('main_tcs')}",
            )

        # Wait for at least one TRV to be discovered before accepting it.
        print(f"  Waiting for the scan to discover {_TRV}...")
        found_trv = await wait_for_async(
            lambda: _scan_has(_TRV),
            timeout=300,
            interval=10,
            floor=60,
            msg="for scan discovery of a playback TRV",
        )
        ctx.check("scan discovers a playback TRV", found_trv, f"seen={seen}")
        if found_trv:
            print(f"  Accepting {_TRV}...")
            trv_accepted = await _accept(_TRV)
            ctx.check("TRV accept call succeeds", trv_accepted, "service error")
            ctx.wait_for_ramses_cc_reload(timeout=30)
            ctx.refresh_token()
            if trv_accepted:
                # The scan entry reflects the accept: in_schema + owner.
                async def _trv_marked() -> bool:
                    entry = await _scan_entry(_TRV)
                    return (
                        entry.get("in_schema") is True
                        and entry.get("schema_owner") == "me"
                    )

                marked = await wait_for_async(
                    _trv_marked, timeout=30, msg="for discovery to reflect accept"
                )
                ctx.check(
                    "TRV accepted with _owner me (in_schema in discovery)",
                    marked,
                    f"scan_entry={await _scan_entry(_TRV)}",
                )

        # --- 7. Child-id invariant holds throughout ---------------------------
        discovery = await self._discovery(ctx)
        child_ids = [
            d.get("device_id")
            for d in discovery.get("devices") or []
            if "_" in str(d.get("device_id"))
        ]
        ctx.check(
            "no child ids in discovery/devices after accepts",
            not child_ids,
            f"child_ids={child_ids}",
        )

        # --- 8. Teardown: stop playback, restore mixed profile ----------------
        ctx.log_section("Recipe 174: restore mixed profile")
        try:
            await self._ws(
                ctx,
                {"type": _WS_STOP_SCENARIO, "scenario": "device_playback"},
            )
        except RuntimeError:
            pass
        if not playback_task.done():
            playback_task.cancel()
        print("  Reloading mixed profile...")
        try:
            await self._ws(
                ctx,
                {
                    "type": _WS_LOAD_PROFILE,
                    "profile": "mixed",
                    "speed": 0.01,
                    "preload_schema": True,
                    "reload_ramses_cc": True,
                    "enable_auto_answer": True,
                },
            )
            ctx.wait_for_ramses_cc_reload(timeout=30)
            ctx.refresh_token()
        except RuntimeError as e:
            print(f"  Mixed profile reload failed: {str(e)[:100]}")

        if not was_enabled:
            print("  Restoring ramses_rf_ui enabled state (off)...")
            try:
                _set_features(
                    ctx.token,
                    extras_entry["entry_id"],
                    sorted(original_features),
                )
            except RuntimeError as e:
                print(f"  feature restore failed: {str(e)[:100]}")
