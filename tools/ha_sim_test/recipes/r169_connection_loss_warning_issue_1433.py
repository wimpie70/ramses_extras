"""Recipe R169: Connection-loss warning semantics (ramses_cc issue 1433).

ramses_cc issue 1433 — every intentional reload/restart of the RAMSES
RF integration logged ``WARNING: Connection to RAMSES RF gateway
lost``, even though nothing was wrong.  Users reasonably read a
warning as a real problem (and swapped cables and USB ports because of
it).  The fix separates intentional shutdown from unexpected transport
loss:

- intentional shutdown/reload logs ``closed ... (intentional shutdown
  or reload)`` at INFO level — never the "lost" warning;
- unexpected transport loss is silent while the library's internal
  reconnect can still succeed, escalates to the warning only past a
  grace period, and brief interruptions (hiccups) are counted and
  logged on recovery.

This recipe verifies the visible half end-to-end: reload the config
entry and inspect the HA log.  The hiccup/grace logic is unit-tested
in ramses_cc (tests_new/test_coordinator.py) — driving it here would
require killing the MQTT broker or serial transport, which the shared
simulator cannot do without disturbing other recipes.

Note: this recipe requires the fixed ramses_cc (issue 1433 branch or
master after merge) deployed on ha-sim.  Against the released version
the "no warning" check fails — that is the intended negative control.
"""

from __future__ import annotations

from ..base import Recipe, RecipeContext
from ..helpers import (
    _get_ramses_cc_entry_id,
    call_service,
    container_log_timestamp,
    is_ramses_cc_loaded,
    log_lines_since,
    wait_for,
)

_WARN = "Connection to RAMSES RF gateway lost"
_CLOSED = "intentional shutdown or reload"
_ESTABLISHED = "Connection to RAMSES RF gateway established"


class R169ConnectionLossWarningIssue1433(Recipe):
    id = "R169"
    seq = 1690
    title = "Connection-loss warning semantics (ramses_cc issue 1433)"
    tags = ("logging",)

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 169: Connection-loss warning semantics (issue 1433)")

        if not is_ramses_cc_loaded():
            ctx.check("ramses_cc loaded at recipe start", False, "not loaded")
            return
        ctx.check("ramses_cc loaded at recipe start", True)

        entry_id = _get_ramses_cc_entry_id()
        ctx.check("ramses_cc config entry id found", entry_id is not None)
        if not entry_id:
            return

        baseline = container_log_timestamp()
        ctx.check("container log baseline timestamp", bool(baseline), baseline)
        if not baseline:
            return

        # The exact reproduction from the issue: reload the integration.
        print(f"  Reloading ramses_cc config entry {entry_id}...")
        try:
            call_service(
                ctx.token,
                "homeassistant",
                "reload_config_entry",
                {"entry_id": entry_id},
            )
        except Exception as e:
            print(f"  Reload service call failed (continuing): {str(e)[:80]}")
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        ctx.wait(5, "for log lines to settle", floor=3.0)

        lines = log_lines_since("home-assistant.log*", baseline)
        conn_lines = [ln for ln in lines if "Connection to RAMSES RF gateway" in ln]
        for line in conn_lines:
            print(f"    {line.strip()[:150]}")

        warned = any(_WARN in ln for ln in lines)
        ctx.check(
            "no spurious 'Connection lost' warning on reload",
            not warned,
            "warning found" if warned else "",
        )

        closed = any(_CLOSED in ln for ln in lines)
        ctx.check(
            "intentional shutdown logged at info level",
            closed,
        )

        established = any(_ESTABLISHED in ln for ln in lines)
        ctx.check(
            "connection re-established after reload",
            established,
        )

        # The integration must actually be healthy afterwards — entities
        # responding again is the proof the reload completed.
        loaded_again = wait_for(
            is_ramses_cc_loaded,
            timeout=20,
            interval=2,
        )
        ctx.check("ramses_cc loaded after reload", loaded_again)
