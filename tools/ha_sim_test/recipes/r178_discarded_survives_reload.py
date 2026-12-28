"""Recipe R178: discarded devices stay discarded across a reload (issue 1523).

Reproduces https://github.com/ramses-rf/ramses_cc/issues/1523:

1. A device is discovered as NEW.
2. It is discarded via ``ramses_cc.discard_discovered_device``.
3. The integration is reloaded.
4. Further traffic from the device must NOT re-list it as new — the
   unload-save filter dropped non-schema metadata wholesale before the
   fix, tombstones included.
5. And it must NOT be auto-placed into the schema by topology sync
   (the downstream defect of losing the NEW/DISCARDED status).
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
    get_ramses_storage,
    get_schema_retry,
    load_profile_yaml,
    wait_for_transport_ready,
)
from ..profile import _build_yaml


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


class R178DiscardedSurvivesReload(Recipe):
    id = "R178"
    seq = 1780
    title = "Discarded device stays discarded across reload (issue 1523)"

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

    def _inject(self, ctx: RecipeContext) -> None:
        self._publish_raw_rx(
            ctx, f"-55  I --- {self._dev} --:------ {CTL} 2309 003 020320"
        )

    def _status(self) -> str | None:
        devices = get_ramses_storage().get("discovery", {}).get("devices", {})
        return devices.get(self._dev, {}).get("status")

    def _force_save(self, ctx: RecipeContext) -> None:
        # force_update does not save discovery state.  The only
        # near-real-time trigger is the new-device debounce (2s), so
        # inject one frame from a throwaway device to fire a checkpoint.
        # The throwaway id must be unique per call — a known device does
        # not retrigger the callback.
        self._throwaway_seq = getattr(self, "_throwaway_seq", 0) + 1
        throwaway = f"04:1{int(time.time()) % 10000:04d}{self._throwaway_seq % 10}"
        self._publish_raw_rx(
            ctx, f"-55  I --- {throwaway} --:------ {CTL} 2309 003 020320"
        )
        ctx.wait(6, "for new-device debounced checkpoint", floor=5.0)
        ctx.wait_for_schema_stable(timeout=10, msg="for save cycle")

    async def run(self, ctx: RecipeContext) -> None:
        # Per-run device id: tombstones survive reloads by design, so a
        # rerun with a fixed id would find the device already discarded.
        self._dev = f"04:2{int(time.time()) % 100000:05d}"
        ctx.log_section("Recipe 178: discarded survives reload (issue 1523)")

        print("  Loading profile...")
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

        print(f"  Injecting frames from {self._dev}...")
        for _ in range(3):
            self._inject(ctx)
            time.sleep(2)
        ctx.wait(7, "for discovery checkpoint", floor=6.0)
        self._force_save(ctx)
        ctx.check(
            "device discovered as new",
            self._status() == "new",
            f"status={self._status()!r}",
        )

        print(f"  Discarding {self._dev}...")
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "discard_discovered_device",
                {"device_id": self._dev},
            )
        except RuntimeError as e:
            ctx.check("discard call succeeds", False, detail=str(e)[:150])
            return
        self._force_save(ctx)
        ctx.check(
            "status is discarded before reload",
            self._status() == "discarded",
            f"status={self._status()!r}",
        )

        # Reload the integration — the unload-save path is what dropped
        # the tombstone before the fix.
        from ..helpers import get_entities  # noqa: PLC0415

        entry_id = None
        for ent in get_entities(ctx.token):
            if ent.get("platform") == "ramses_cc":
                entry_id = ent.get("config_entry_id")
                break
        if not entry_id:
            # Fallback: ramses_cc entry id via the storage-independent path
            entry_id = getattr(ctx, "ramses_cc_entry_id", None)
        print("  Reloading ramses_cc config entry...")
        try:
            call_service(
                ctx.token,
                "homeassistant",
                "reload_config_entry",
                {"entry_id": entry_id} if entry_id else {},
            )
        except RuntimeError as e:
            print(f"  reload call note: {str(e)[:80]}")
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        print(f"  Re-injecting frames from {self._dev} after reload...")
        for _ in range(3):
            self._inject(ctx)
            time.sleep(2)
        ctx.wait(7, "for post-reload discovery checkpoint", floor=6.0)
        self._force_save(ctx)

        ctx.check(
            "status stays discarded after reload + traffic (issue 1523)",
            self._status() == "discarded",
            f"status={self._status()!r}",
        )

        schema_str = json.dumps(get_schema_retry())
        ctx.check(
            "device not auto-placed into schema by topology sync",
            self._dev not in schema_str,
            "device appeared in schema without being accepted",
        )
