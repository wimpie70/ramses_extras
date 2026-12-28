"""Recipe R179: Meltem M-WRG strategy end-to-end (ramses_rf issue 1407).

Verifies the complete Meltem slice stack (rf PRs 1441-1446) against the
live integration:

1. Unit-level, in-container: model-based auto-selection, W 22F4 mode
   frames, free-airflow frames, bound-remote/protected-param surface.
2. Full-stack write path: a climate.set_fan_mode call on a Meltem FAN
   must emit a **W 22F4** frame (not I 22F1) with the correct mode
   block, sourced from the **bound REM** (37:) rather than the gateway
   (18:) — the unit ignores 18:-sourced writes.
3. Status decode: an injected 22F4 block from the unit is decoded
   without errors.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime
from typing import Any, cast

from ..base import Recipe, RecipeContext
from ..const import CTL, FAN, REM
from ..helpers import (
    call_service,
    container_log_timestamp,
    docker_exec_python,
    get_entities,
    load_profile_yaml,
    log_lines_since,
    wait_for,
    wait_for_schema_populated,
    wait_for_transport_ready,
    ws_send,
)
from ..profile import MIXED_SCHEMA, _build_yaml, get_mixed_kl
from .r178_discarded_survives_reload import R178DiscardedSurvivesReload

# captured real-unit blocks (alexz707, issue 1407)
LOW_BLOCK = "0060E400000000000000200000"
HIGH_BLOCK = "0060E600000000000000200000"


class R179MeltemStrategyEndToEnd(Recipe):
    id = "R179"
    seq = 1790
    title = "Meltem M-WRG strategy end-to-end (rf issue 1407)"
    tags = ("fan", "meltem", "strategy", "22F4", "airflow")

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 179: Meltem strategy end-to-end")

        # ---- phase 1: unit-level surface, in-container -----------------
        result = docker_exec_python(
            """
import json
from ramses_rf.address import Address
from ramses_rf.commands.builders import build_dto
from ramses_rf.commands.core import Command
from ramses_rf.enums import Action
from ramses_rf.strategies import best_hvac_strategy, MeltemStrategy

auto = best_hvac_strategy("32:150000", model="VMD-22RES22")
strategy = MeltemStrategy()
mode_dto = build_dto(
    Command(
        src=Address("37:170000"),
        dst=Address("32:150000"),
        action=Action.SET_FAN_MODE,
        data={"fan_mode": "low", "strategy": strategy},
    )
)
airflow_dto = build_dto(
    Command(
        src=Address("37:170000"),
        dst=Address("32:150000"),
        action=Action.SET_FAN_AIRFLOW,
        data={"supply_flow": 50, "extract_flow": 10, "strategy": strategy},
    )
)
print(json.dumps({
    "auto_scheme": auto.scheme,
    "mode_verb": str(mode_dto.verb).strip(),
    "mode_code": str(mode_dto.code),
    "mode_payload": mode_dto.payload,
    "airflow_payload": airflow_dto.payload,
    "requires_bound_remote": strategy.requires_bound_remote,
    "protected": sorted(strategy.protected_params),
}))
"""
        )
        ctx.check(
            "10E0 model auto-selects the meltem strategy",
            result.get("auto_scheme") == "meltem",
            f"result={result}",
        )
        ctx.check(
            "Mode command builds W 22F4 with the low block",
            result.get("mode_verb") == "W"
            and result.get("mode_code") == "22F4"
            and result.get("mode_payload") == LOW_BLOCK,
            f"result={result}",
        )
        ctx.check(
            "Free-airflow frame matches the captured supply_only block",
            result.get("airflow_payload") == "0080CDC9000000000000200000",
            f"result={result}",
        )
        ctx.check(
            "Bound-remote requirement and protected factory-reset param",
            result.get("requires_bound_remote") is True
            and result.get("protected") == ["5D"],
            f"result={result}",
        )

        # ---- phase 2: full-stack write path ----------------------------
        ctx.refresh_token()

        schema = deepcopy(MIXED_SCHEMA)
        schema[FAN] = {
            **schema[FAN],
            "_bound": [REM],
            "_class": "FAN",
            "_scheme": "meltem",
            "remotes": [REM],
        }
        schema[REM] = {
            **schema[REM],
            "_bound": FAN,
            "_class": "REM",
            "_faked": True,
        }

        try:
            await load_profile_yaml(
                ctx.token,
                _build_yaml(get_mixed_kl(), schema),
                speed=0.01,
            )
        except RuntimeError as err:
            ctx.check("Meltem HVAC profile loads", False, str(err)[:120])
            return
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        for device_id in (FAN, REM, CTL):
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

        fan_suffix = FAN.replace(":", "_")

        def _find_fan_climate() -> dict[str, Any] | None:
            for entity in get_entities(ctx.token):
                entity_id = entity.get("entity_id", "")
                if entity_id.startswith("climate.") and fan_suffix in entity_id:
                    return cast(dict[str, Any], entity)
            return None

        wait_for(
            _find_fan_climate,
            timeout=30,
            interval=2,
            msg="for FAN climate entity",
            floor=10.0,
        )
        fan_climate = _find_fan_climate()
        ctx.check(
            "FAN climate entity exists",
            fan_climate is not None,
            f"FAN={FAN}",
        )
        if fan_climate is None:
            return

        # the meltem write: W 22F4 low block, sourced from the bound REM —
        # a frame the real unit would actually accept
        expected = f"{REM} {FAN} --:------ 22F4 013 {LOW_BLOCK}"

        sent = False
        for attempt in range(1, 4):
            baseline_ts = container_log_timestamp()

            call_service(
                ctx.token,
                "climate",
                "set_fan_mode",
                {
                    "entity_id": fan_climate["entity_id"],
                    "fan_mode": "low",
                },
            )

            def _meltem_packet_sent(ts: str = baseline_ts) -> bool:
                return any(
                    expected in line for line in log_lines_since("packet_log.log*", ts)
                )

            sent = wait_for(
                _meltem_packet_sent,
                timeout=30,
                interval=2,
                msg=f"for W 22F4 mode command (attempt {attempt}/3)",
                floor=10.0,
            )
            if sent:
                break
        ctx.check(
            "set_fan_mode emits W 22F4 low block sourced from the bound REM",
            sent,
            f"expected packet fragment={expected}",
        )

        # ---- phase 3: status decode of an injected 22F4 block ----------
        injector = R178DiscardedSurvivesReload()
        baseline_ts = container_log_timestamp()
        injector._publish_raw_rx(  # noqa: SLF001 — reuse the MQTT injector
            ctx,
            f"-55  I --- {FAN} --:------ {FAN} 22F4 013 {HIGH_BLOCK}",
        )

        def _no_decode_errors(ts: str = baseline_ts) -> bool:
            bad = ("Traceback", "ValueError", "KeyError")
            lines = log_lines_since("home-assistant.log*", ts)
            return len(lines) > 0 and not any(b in line for line in lines for b in bad)

        ctx.wait(4, "for status frame processing", floor=3.0)
        clean = _no_decode_errors()
        ctx.check(
            "Injected 22F4 status block decodes without errors",
            clean,
            "no Traceback/ValueError/KeyError since injection",
        )
