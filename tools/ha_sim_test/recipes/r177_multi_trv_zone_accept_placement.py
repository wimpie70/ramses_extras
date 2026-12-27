"""Recipe R177: multi-TRV zone accept placement (issue 1521).

End-to-end verification of the accept-flow placement rules:

1. The first accepted TRV of a zone takes the empty sensor slot (stand-in
   zone sensor, mirroring the controller's own election — a sensorless
   zone suffers transient temperature overwrites, issue 1334).
2. A second TRV of the same zone goes to actuators — it must NOT overwrite
   the sibling in the scalar sensor slot (the original issue-1521 data
   loss).
3. A THM accepted into the zone takes the sensor slot, and the displaced
   stand-in TRV is rescued into the zone actuators rather than vanishing
   from the schema.

Requires the ramses_cc fix branch (ramses-rf/ramses_cc PR 1526) deployed
on ha-sim.
"""

from __future__ import annotations

import json
import time
from datetime import datetime

from ..base import Recipe, RecipeContext
from ..const import CTL, HGI, TRV
from ..helpers import (
    call_service,
    get_current_instance,
    get_schema_retry,
    load_profile_yaml,
    wait_for,
    wait_for_transport_ready,
)
from ..profile import _build_yaml

_TRV1 = "04:200101"
_TRV2 = "04:200102"
_THM = "22:200103"
_ZONE = "02"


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
                "00": {
                    "_name": "Woonkamer",
                    "class": "radiator_valve",
                    "actuators": [TRV],
                },
            },
        },
        TRV: {"_class": "TRV", "_owner": "me"},
    }
    return _build_yaml(kl, schema)


class R177MultiTrvZoneAcceptPlacement(Recipe):
    id = "R177"
    seq = 1770
    title = "Multi-TRV zone accept placement — sensor/actuator/rescue (issue 1521)"

    def _publish_raw_rx(self, ctx: RecipeContext, frame: str) -> None:
        hgi_id = get_current_instance().hgi_id
        topic = f"RAMSES/GATEWAY_SIM/{hgi_id}/rx"
        payload = json.dumps({"msg": frame, "ts": datetime.now().isoformat()})
        call_service(
            ctx.token,
            "mqtt",
            "publish",
            {"topic": topic, "payload": payload},
        )

    def _zone02(self) -> dict:
        return get_schema_retry().get(CTL, {}).get("zones", {}).get(_ZONE, {})

    def _inject(self, ctx: RecipeContext) -> None:
        # 2309 setpoint frames directed at our own controller — the scan
        # engine records bound_to=<CTL> and zone 02 from the payload idx.
        frames = [
            f"-55  I --- {_TRV1} --:------ {CTL} 2309 003 020320",
            f"-55  I --- {_TRV2} --:------ {CTL} 2309 003 020320",
            f"-55  I --- {_THM} --:------ {CTL} 2309 003 020320",
        ]
        for frame in frames:
            self._publish_raw_rx(ctx, frame)
            time.sleep(0.5)

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 177: multi-TRV zone accept placement (issue 1521)")

        print("  Loading 1-zone owner-tracked profile...")
        try:
            await load_profile_yaml(
                ctx.token,
                _profile_yaml(),
                speed=0.01,
                preload_schema=True,
                reload_ramses=True,
            )
        except RuntimeError as e:
            ctx.check("profile loaded", False, detail=str(e)[:200])
            return
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)
        ctx.wait_for_schema_stable(timeout=15)

        print("  Publishing zone-02 frames from two TRVs and a THM...")
        for _ in range(3):
            self._inject(ctx)
            time.sleep(2)

        # Let the real-time discovery checkpoint fire and topology settle.
        ctx.wait(7, "for real-time discovery checkpoint", floor=6.0)
        try:
            call_service(ctx.token, "ramses_cc", "sync_topology")
        except RuntimeError:
            pass
        ctx.wait_for_schema_stable(timeout=10, msg="sync cycle")

        schema = get_schema_retry()
        comments = schema.get("device_comments", {})
        for dev in (_TRV1, _TRV2, _THM):
            c = comments.get(dev, "")
            ctx.check(
                f"scan attributes {dev} to zone {_ZONE} bound to {CTL}",
                f"zone {_ZONE}" in c and f"bound to {CTL}" in c,
                f"comment={c!r}",
            )

        # ── Step 1: accept the first TRV — takes the empty sensor slot ──
        print(f"  Accepting first TRV {_TRV1}...")
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "accept_discovered_device",
                {"device_id": _TRV1},
            )
        except RuntimeError as e:
            ctx.check("first TRV accepted", False, detail=str(e)[:150])
            return
        ctx.wait_for_schema_stable(timeout=10, msg="after first accept")

        zone = self._zone02()
        ctx.check(
            "first TRV takes the empty zone sensor slot",
            zone.get("sensor") == _TRV1,
            f"zone02={zone}",
        )

        # ── Step 2: accept the second TRV — actuator, no overwrite ──────
        print(f"  Accepting second TRV {_TRV2}...")
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "accept_discovered_device",
                {"device_id": _TRV2},
            )
        except RuntimeError as e:
            ctx.check("second TRV accepted", False, detail=str(e)[:150])
            return
        ctx.wait_for_schema_stable(timeout=10, msg="after second accept")

        zone = self._zone02()
        ctx.check(
            "first TRV still the zone sensor (not overwritten — issue 1521)",
            zone.get("sensor") == _TRV1,
            f"zone02={zone}",
        )
        ctx.check(
            "second TRV placed in zone actuators",
            _TRV2 in zone.get("actuators", []),
            f"zone02={zone}",
        )

        # ── Step 3: accept the THM — displaces TRV1, rescued to actuators ──
        print(f"  Accepting THM {_THM}...")
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "accept_discovered_device",
                {"device_id": _THM},
            )
        except RuntimeError as e:
            ctx.check("THM accepted", False, detail=str(e)[:150])
            return
        ctx.wait_for_schema_stable(timeout=10, msg="after THM accept")

        zone = self._zone02()
        actuators = zone.get("actuators", [])
        ctx.check(
            "THM takes the zone sensor slot",
            zone.get("sensor") == _THM,
            f"zone02={zone}",
        )
        ctx.check(
            "displaced stand-in TRV rescued into actuators",
            _TRV1 in actuators,
            f"zone02={zone}",
        )
        ctx.check(
            "second TRV still in actuators",
            _TRV2 in actuators,
            f"zone02={zone}",
        )
        schema = get_schema_retry()
        ctx.check(
            "both TRVs still present somewhere in schema",
            _TRV1 in json.dumps(schema) and _TRV2 in json.dumps(schema),
            "a TRV vanished from the schema entirely",
        )
