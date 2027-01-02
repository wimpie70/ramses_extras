"""Recipe R185: bypass write rejection must not fall back to raw 22F7.

A Meltem M-WRG accepts writes only from a bound REM/DIS.  When no remote
is bound, the ramses_rf intent dispatcher deliberately rejects an
HGI-sourced bypass write.  ramses_extras must surface that failure as
terminal rather than treating it as a compatibility problem and retrying
through the raw packet path (ramses_extras issue 489).
"""

from __future__ import annotations

from copy import deepcopy

from ..base import Recipe, RecipeContext
from ..const import CTL, FAN, REM
from ..helpers import (
    call_service,
    container_log_timestamp,
    load_profile_yaml,
    log_lines_since,
    wait,
    wait_for_schema_populated,
    wait_for_transport_ready,
    ws_send,
)
from ..profile import MIXED_SCHEMA, _build_yaml, get_mixed_kl


class R185BypassRejectionNoRawFallback(Recipe):
    """End-to-end regression for terminal bypass policy rejection."""

    id = "R185"
    seq = 1850
    title = "bypass rejection does not fall back to raw 22F7 (issue 489)"
    tags = ("22F7", "fan", "bypass", "intent", "meltem")

    async def run(self, ctx: RecipeContext) -> None:
        """Verify a bound-remote rejection emits no raw bypass frame."""
        ctx.log_section("Recipe 185: bypass rejection no raw fallback")

        schema = deepcopy(MIXED_SCHEMA)
        fan = dict(schema[FAN])
        fan.pop("remotes", None)
        fan.pop("_bound", None)
        fan.update({"_class": "FAN", "_scheme": "meltem"})
        schema[FAN] = fan
        rem = dict(schema[REM])
        rem.pop("_bound", None)
        rem.update({"_class": "REM", "_faked": True})
        schema[REM] = rem

        try:
            await load_profile_yaml(
                ctx.token,
                _build_yaml(get_mixed_kl(), schema),
                speed=0.01,
            )
        except RuntimeError as err:
            ctx.check("unbound Meltem HVAC profile loads", False, str(err)[:120])
            return
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        for device_id in (FAN, CTL):
            try:
                await ws_send(
                    ctx.token,
                    {
                        "type": (
                            "ramses_extras/device_simulator/activate_profile_device"
                        ),
                        "device_id": device_id,
                    },
                )
            except RuntimeError:
                pass
        wait_for_schema_populated(timeout=20)

        baseline = container_log_timestamp()
        service_error = ""
        try:
            call_service(
                ctx.token,
                "ramses_extras",
                "send_fan_command",
                {"device_id": FAN, "command": "fan_bypass_open"},
                timeout=15,
            )
        except RuntimeError as err:
            service_error = str(err)

        wait(3, "for any incorrect raw fallback", floor=2.0)

        ha_lines = log_lines_since("home-assistant.log*", baseline)
        packet_lines = log_lines_since("packet_log.log*", baseline)
        terminal_lines = [
            line
            for line in ha_lines
            if "Intent-based bypass" in line
            and "not falling back to raw packet" in line
        ]
        fallback_lines = [
            line
            for line in ha_lines
            if "Intent-based bypass" in line
            and "falling back to raw packet" in line
            and "not falling back to raw packet" not in line
        ]
        bypass_packets = [line for line in packet_lines if " 22F7 " in line]

        rejection_visible = bool(terminal_lines) or "bound remote" in service_error
        ctx.check(
            "bound-remote rejection is terminal and visible",
            rejection_visible,
            f"terminal={len(terminal_lines)}, service_error={service_error[:120]}",
        )
        ctx.check(
            "rejection is not misclassified as compatibility fallback",
            not fallback_lines,
            f"fallback={len(fallback_lines)}",
        )
        ctx.check(
            "no HGI-sourced raw 22F7 packet is emitted",
            not bypass_packets,
            f"packets={len(bypass_packets)}",
        )
