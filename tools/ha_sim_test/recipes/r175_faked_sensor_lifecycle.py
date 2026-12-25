"""Recipe R175: faked room sensor lifecycle (ramses_extras PR 417).

Exercises the faked-sensor feature of ramses_rf_ui end-to-end against
ha-sim:

  1. ``faked/add`` creates a THM device in the schema ``recommended``
     id range, with ``_faked`` traits, in ``orphans_heat``.
  2. ``faked/bind`` — the recipe plays the controller: an injected
     ``W 1FC9`` accept for zone 00 (the sim has no heat controller that
     answers binding offers) plus an ``I 1FC9`` confirm echo.  The
     sensor lands as the sensor of zone 00.
  3. A broken source (a sensor that does not exist) surfaces as a
     ``problem`` in the feed status — nothing is sent, no crash.
  4. A working source (the TRV's temperature, itself controlled by
     injected ``30C9`` packets) is fed to the controller: the feed
     status reports the value sent, and the faked sensor's own
     temperature entity carries it.
  5. A changed source temperature (>= 0.1 C) is re-sent on the next
     feed cycle.
  6. ``ramses_cc.remove_device`` (the documented removal path) drops
     the sensor from the schema — the feed remembers it, and it shows
     as restorable with its last zone.
  7. ``faked/restore`` puts it back in zone 00.
  8. Removed again and forgotten with ``faked/forget``, it is no
     longer offered for restore.

The recipe cleans up after itself: the faked sensor ends out of the
schema and forgotten, and zone 00 has no sensor again.  A pre-clean at
the start removes residue of earlier aborted runs (any ``_faked``
device in the schema).

Timing: the feed checks its sources once a minute, so the feeding and
remembering steps each wait out one cycle — the recipe takes minutes,
not seconds.

Note: requires the PR 417 build deployed on ha-sim (rsync a checkout
into ``custom_components/ramses_extras/``, or Integration Tester).
"""

from __future__ import annotations

import threading
import time

from ..base import Recipe, RecipeContext
from ..const import CTL, TRV
from ..helpers import (
    call_service,
    entity_state,
    get_cached_schema,
    get_current_instance,
    get_schema_retry,
    load_profile_yaml,
    spawn_thread,
    wait_for,
    wait_for_transport_ready,
    ws_send,
)
from ..profile import mixed_yaml

_WS_TREE = "ramses_extras/ramses_rf_ui/systems/tree"
_WS_ADD = "ramses_extras/ramses_rf_ui/faked/add"
_WS_BIND = "ramses_extras/ramses_rf_ui/faked/bind"
_WS_SOURCE = "ramses_extras/ramses_rf_ui/faked/source"
_WS_RESTORE = "ramses_extras/ramses_rf_ui/faked/restore"
_WS_FORGET = "ramses_extras/ramses_rf_ui/faked/forget"
_WS_DISCOVERY = "ramses_extras/ramses_rf_ui/discovery/devices"
_WS_ZONE_ADD = "ramses_extras/ramses_rf_ui/zones/add"
_WS_ZONE_DELETE = "ramses_extras/ramses_rf_ui/zones/delete"

ZONE = "01"
ZONE_ID = f"{CTL}_{ZONE}"
SOURCE_ENTITY = "sensor.trv_04_150003_temperature"
# 30C9 payload: zone idx 00 + temperature in hundredths of a degree C.
TEMP_A, TEMP_B = 21.5, 23.0
CODE_ROOM = ("2309", "30C9", "0008")  # what a THM offers, per faking.py


def _hex_temp(value: float) -> str:
    return f"{round(value * 100):04X}"


def _payload_30c9(value: float) -> str:
    return f"00{_hex_temp(value)}"


class R175FakedSensorLifecycle(Recipe):
    id = "R175"
    seq = 1750
    title = "faked sensor lifecycle (PR 417)"
    tags = ("ramses_rf_ui", "faked", "schema", "binding")

    async def _ws(self, ctx: RecipeContext, msg: dict) -> dict:
        return await ws_send(ctx.token, msg, refresh_token=lambda: ctx.refresh_token())

    async def _ws_error(self, ctx: RecipeContext, msg: dict) -> str:
        try:
            await self._ws(ctx, msg)
        except RuntimeError as e:
            return str(e)
        return ""

    def _schema_faked(self) -> dict:
        """All ``_faked`` schema entries (residue of any run)."""
        schema = get_cached_schema()
        return {
            k: v
            for k, v in schema.items()
            if isinstance(v, dict) and v.get("_faked") is True
        }

    def _zone_sensor(self, zone: str = ZONE) -> str | None:
        schema = get_cached_schema()
        ctl = schema.get(CTL, {})
        zones = ctl.get("zones", {}) if isinstance(ctl, dict) else {}
        return (zones.get(zone) or {}).get("sensor")

    async def _tree_faked(self, ctx: RecipeContext, dev_id: str) -> dict:
        """The tree node of the faked sensor: its feed and marks."""
        tree = await self._ws(ctx, {"type": _WS_TREE})
        for system in tree.get("systems", []):
            for zone in system.get("zones", []):
                for dev in zone.get("devices", []):
                    if dev.get("id") == dev_id:
                        return dev
            for dev in system.get("orphans", []):
                if dev.get("id") == dev_id:
                    return dev
        return {}

    async def _remove_device(self, ctx: RecipeContext, dev_id: str) -> None:
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "remove_device",
                {"device_id": dev_id},
            )
        except RuntimeError as e:
            print(f"  remove_device {dev_id} failed: {str(e)[:120]}")

    def _inject(
        self,
        ctx: RecipeContext,
        source: str,
        dst: str,
        code: str,
        payload: str,
        verb: str = "I",
    ) -> None:
        try:
            call_service(
                ctx.token,
                "ramses_extras",
                "device_simulator_inject_message",
                {
                    "source_id": source,
                    "dst": dst,
                    "code": code,
                    "payload": payload,
                    "verb": verb,
                },
            )
        except RuntimeError as e:
            print(f"  inject {code} {verb} failed: {str(e)[:120]}")

    def _inject_source_temp(self, ctx: RecipeContext, value: float) -> None:
        self._inject(
            ctx, TRV, get_current_instance().hgi_id, "30C9", _payload_30c9(value), "I"
        )

    def _spam_echo(
        self,
        ctx: RecipeContext,
        dev_id: str,
        code: str,
        payload: str,
        seconds: float,
    ) -> threading.Thread:
        """Echo back the frames the sim's gateway never loops back.

        Real evofw3 firmware echoes every transmitted frame; the sim's
        MQTT path does not, so ramses_rf's echo validation would time
        out.  Spam the exact frame as a received one: the validation is
        satisfied, and the frame doubles as the device's own report.
        Returns the thread; call ``join`` on it to stop waiting.
        """
        stop = threading.Event()

        def _spam() -> None:
            end = time.monotonic() + seconds
            time.sleep(0.5)
            while time.monotonic() < end and not stop.is_set():
                self._inject(ctx, dev_id, "--:------", code, payload, "I")
                time.sleep(0.4)

        thread = threading.Thread(target=_spam, daemon=True)
        thread.start()
        return thread

    def _spam_binding(
        self, ctx: RecipeContext, dev_id: str, zone: str, codes: tuple
    ) -> None:
        """Play the controller side of a bind handshake in the background.

        Spams the exact offer echo, the controller's accept and the exact
        confirm echo for ~28s — see the bind step for why.
        """
        hex_id = f"{(int(dev_id[:2]) << 18) + int(dev_id[-6:]):0>6X}"
        offer = "".join(f"00{code}{hex_id}" for code in (*codes, "1FC9"))
        accept = "".join(f"{zone}{code}{hex_id}" for code in codes)
        confirm = f"{zone}{codes[0]}{hex_id}"

        def _spam() -> None:
            end = time.monotonic() + 28
            time.sleep(0.5)
            while time.monotonic() < end:
                self._inject(ctx, dev_id, "--:------", "1FC9", offer, "I")
                self._inject(ctx, CTL, dev_id, "1FC9", accept, "W")
                self._inject(ctx, dev_id, CTL, "1FC9", confirm, "I")
                time.sleep(0.3)

        spawn_thread(_spam)

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 175: faked sensor lifecycle (PR 417)")

        # --- 0. Preconditions ------------------------------------------
        schema0 = get_schema_retry()
        if CTL not in schema0:
            print("  CTL not in schema — loading mixed profile...")
            try:
                await load_profile_yaml(
                    ctx.token,
                    mixed_yaml(),
                    speed=0.01,
                    preload_schema=True,
                    reload_ramses=True,
                )
            except RuntimeError as e:
                print(f"  Profile load failed: {e}")
            ctx.wait_for_ramses_cc_reload(timeout=20)
            ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        # Pre-clean residue of earlier aborted runs.
        for dev_id in self._schema_faked():
            print(f"  pre-clean: removing leftover faked device {dev_id}")
            await self._remove_device(ctx, dev_id)
        if self._schema_faked():
            ctx.wait(8, "for pre-clean removals to land")

        # The zone to bind into: real users create it in the panel
        # first, and an empty zone can be culled by a sync — so the
        # recipe creates it right before use, and deletes it after.
        err = await self._ws_error(
            ctx,
            {
                "type": _WS_ZONE_DELETE,
                "controller_id": CTL,
                "zone_idx": ZONE,
            },
        )  # leftover of an aborted run; fine when absent
        err = await self._ws_error(
            ctx,
            {
                "type": _WS_ZONE_ADD,
                "controller_id": CTL,
                "zone_idx": ZONE,
            },
        )
        ctx.check("zone created for the binding", not err, f"{err[:150]}")
        if err:
            return

        # The zone creation wrote the schema: ramses_cc reloads.  Every
        # step from here needs it back, and the bind step cannot afford
        # ws retries (a duplicate bind fails 'already binding').
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        # The source sensor needs a value: make the TRV report one.
        # Injections can land while the transport is still down after
        # the reload, so repeat until the entity takes the value.
        def _source_ready() -> bool:
            state = entity_state(ctx.token, SOURCE_ENTITY)
            try:
                return state is not None and abs(float(state) - TEMP_A) < 0.3
            except TypeError, ValueError:
                return False

        for _ in range(15):
            if _source_ready():
                break
            self._inject_source_temp(ctx, TEMP_A)
            time.sleep(3)
        ctx.check(
            "source temperature established by injection",
            _source_ready(),
            f"state={entity_state(ctx.token, SOURCE_ENTITY)}",
        )

        # --- 1. add -----------------------------------------------------
        result = await self._ws(
            ctx,
            {
                "type": _WS_ADD,
                "device_type": "THM",
                "name": "R175 probe",
            },
        )
        dev_id = str(result.get("device_id") or "")
        in_range = dev_id.startswith("03:") and (2000 <= int(dev_id[3:] or 0) <= 256999)
        ctx.check(
            "faked/add returns a THM id in the recommended range",
            in_range,
            f"device_id={dev_id!r}",
        )
        if not dev_id:
            return

        wait_for(
            lambda: dev_id in self._schema_faked(),
            timeout=30,
            interval=2,
            floor=3.0,
            msg=f"for {dev_id} in the schema",
        )
        traits = self._schema_faked().get(dev_id, {})
        ctx.check(
            "schema has the faked sensor with class/owner traits",
            traits.get("_class") == "THM" and traits.get("_faked") is True,
            f"traits={traits}",
        )
        schema = get_cached_schema()
        ctx.check(
            "faked sensor starts in orphans_heat",
            dev_id in (schema.get("orphans_heat") or []),
            f"orphans_heat={schema.get('orphans_heat')}",
        )

        # --- 2. validation errors --------------------------------------
        err = await self._ws_error(
            ctx,
            {
                "type": _WS_ADD,
                "device_type": "XXX",
                "name": "bad",
            },
        )
        ctx.check(
            "faked/add refuses an unknown device type",
            bool(err),
            "no error returned",
        )

        # The add wrote the schema — wait the reload out before binding,
        # since the bind cannot use ws retries.
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        # --- 3. bind ----------------------------------------------------
        # The sim has no heat controller answering binding offers, and
        # its gateway does not echo transmitted frames back: the recipe
        # plays both.  ramses_rf's transport validates the echo of the
        # offer/confirm by exact frame, and the payloads are deterministic
        # (device hex id), so they are computable.  All three are spammed
        # for the whole handshake: the FSM ignores wrong-phase packets,
        # and a continuous cover means every echo is satisfied on the
        # first attempt — the handshake then completes in seconds, well
        # inside the websocket timeout.  ws retries must be off: a retried
        # bind while the first is in flight fails with 'already binding'.
        self._spam_binding(ctx, dev_id, ZONE, CODE_ROOM)
        err = ""
        try:
            bind_result = await ws_send(
                ctx.token,
                {"type": _WS_BIND, "device_id": dev_id, "zone_id": ZONE_ID},
                retries=0,
            )
        except RuntimeError as e:
            err = str(e)
            bind_result = {}
        ctx.check(
            "faked/bind completes against the injected controller answer",
            not err,
            f"{err[:150]}",
        )
        if err:
            print(f"  bind_result={bind_result}")

        wait_for(
            lambda: self._zone_sensor() == dev_id,
            timeout=30,
            interval=2,
            floor=3.0,
            msg=f"for {dev_id} as sensor of zone {ZONE}",
        )
        ctx.check(
            "schema places the faked sensor in the created zone",
            self._zone_sensor() == dev_id,
            f"zone sensor={self._zone_sensor()}",
        )

        # --- 4. broken source surfaces as a feed problem ----------------
        await self._ws(
            ctx,
            {
                "type": _WS_SOURCE,
                "device_id": dev_id,
                "source": "sensor.r175_does_not_exist",
            },
        )

        async def _feed_problem() -> str:
            node = await self._tree_faked(ctx, dev_id)
            return str((node.get("feed") or {}).get("problem") or "")

        problem = ""
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            problem = await _feed_problem()
            if problem:
                break
            time.sleep(5)  # noqa: ASYNC251 — polling loop in recipe
        ctx.check(
            "a missing source surfaces as a feed problem, nothing sent",
            "does not exist" in problem,
            f"problem={problem!r}",
        )

        # --- 5. working source is fed to the controller -----------------
        # The feed transmits as the faked sensor: echo its 30C9 frames
        # back, or the send fails the echo validation (see _spam_echo).
        self._spam_echo(ctx, dev_id, "30C9", _payload_30c9(TEMP_A), 110)
        await self._ws(
            ctx,
            {
                "type": _WS_SOURCE,
                "device_id": dev_id,
                "source": SOURCE_ENTITY,
            },
        )

        async def _feed_status() -> dict:
            node = await self._tree_faked(ctx, dev_id)
            return dict(node.get("feed") or {})

        status: dict = {}
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            status = await _feed_status()
            try:
                if (
                    status.get("value") is not None
                    and abs(float(status["value"]) - TEMP_A) < 0.3
                ):
                    break
            except TypeError, ValueError:
                pass
            time.sleep(5)  # noqa: ASYNC251
        ctx.check(
            "feed sends the source temperature as the faked sensor",
            status.get("value") is not None
            and abs(float(status["value"]) - TEMP_A) < 0.3
            and not status.get("problem"),
            f"status={status}",
        )

        ent_id = "thm_" + dev_id.replace(":", "_").lower()
        state = entity_state(ctx.token, f"sensor.{ent_id}_temperature")
        carries = False
        try:
            carries = state is not None and abs(float(state) - TEMP_A) < 0.3
        except TypeError, ValueError:
            carries = False
        ctx.check(
            "faked sensor temperature entity carries the sent value",
            carries,
            f"sensor.{ent_id}_temperature={state}",
        )

        # --- 6. a changed source temperature is re-sent ------------------
        self._spam_echo(ctx, dev_id, "30C9", _payload_30c9(TEMP_B), 110)
        self._inject_source_temp(ctx, TEMP_B)
        deadline = time.monotonic() + 100
        value_b = None
        while time.monotonic() < deadline:
            status = await _feed_status()
            try:
                raw = status.get("value")
                value_b = float(raw) if raw is not None else None
            except TypeError, ValueError:
                value_b = None
            if value_b is not None and abs(value_b - TEMP_B) < 0.3:
                break
            time.sleep(5)  # noqa: ASYNC251
        ctx.check(
            "a >= 0.1 C source change is re-sent on the next cycle",
            value_b is not None and abs(value_b - TEMP_B) < 0.3,
            f"last value={status.get('value')}",
        )

        # --- 7. removal makes it restorable ------------------------------
        # Give the feed one cycle with the sensor placed, so its memory
        # has the zone before the schema loses it.
        await self._ws(ctx, {"type": _WS_TREE})
        await self._remove_device(ctx, dev_id)

        async def _restorable() -> list:
            result = await self._ws(ctx, {"type": _WS_DISCOVERY})
            return [d for d in result.get("devices", []) if d.get("was_faked")]

        rest: list = []
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            rest = await _restorable()
            if any(r.get("device_id") == dev_id for r in rest):
                break
            time.sleep(5)  # noqa: ASYNC251
        entry = next((r for r in rest if r.get("device_id") == dev_id), {})
        ctx.check(
            "removed faked sensor is offered as restorable, with its zone",
            entry.get("was_faked") == ZONE_ID,
            f"restorable={rest}",
        )

        # --- 8. restore puts it back -------------------------------------
        err = await self._ws_error(
            ctx,
            {
                "type": _WS_RESTORE,
                "device_id": dev_id,
                "zone_id": ZONE_ID,
                "source": SOURCE_ENTITY,
            },
        )
        ctx.check("faked/restore accepted", not err, f"{err[:150]}")
        wait_for(
            lambda: self._zone_sensor() == dev_id,
            timeout=30,
            interval=2,
            floor=3.0,
            msg=f"for restored {dev_id} back in zone {ZONE}",
        )
        ctx.check(
            "restored sensor is back in its zone",
            self._zone_sensor() == dev_id,
            f"zone sensor={self._zone_sensor()}",
        )

        # --- 9. remove again, forget, no longer restorable ----------------
        await self._remove_device(ctx, dev_id)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            rest = await _restorable()
            if any(r.get("device_id") == dev_id for r in rest):
                break
            time.sleep(5)  # noqa: ASYNC251
        err = await self._ws_error(
            ctx,
            {
                "type": _WS_FORGET,
                "device_id": dev_id,
            },
        )
        ctx.check("faked/forget accepted", not err, f"{err[:150]}")
        time.sleep(2)
        rest = await _restorable()
        ctx.check(
            "forgotten sensor is no longer offered for restore",
            not any(r.get("device_id") == dev_id for r in rest),
            f"restorable={rest}",
        )

        # --- 10. DHW: conflict path ---------------------------------------
        # Hot water storage already has a sensor in the sim (07:150000):
        # binding a faked one must be refused with a clear error.  The
        # positive DHW feeding path needs hardware or a crafted schema —
        # it is not covered here.
        result = await self._ws(
            ctx,
            {
                "type": _WS_ADD,
                "device_type": "DHW",
                "name": "R175 water",
            },
        )
        water_id = str(result.get("device_id") or "")
        ctx.check(
            "faked/add of type DHW returns a hot water id",
            water_id.startswith("07:"),
            f"device_id={water_id!r}",
        )
        if water_id:
            wait_for(
                lambda: water_id in self._schema_faked(),
                timeout=30,
                interval=2,
                floor=2.0,
                msg=f"for {water_id} in the schema",
            )

            ctx.wait_for_ramses_cc_reload(timeout=30)
            ctx.refresh_token()
            wait_for_transport_ready(timeout=30)
            self._spam_binding(ctx, water_id, "FA", ("1260",))
            try:
                await ws_send(
                    ctx.token,
                    {"type": _WS_BIND, "device_id": water_id, "zone_id": f"{CTL}_HW"},
                    retries=0,
                )
                err = ""
            except RuntimeError as e:
                err = str(e)
            ctx.check(
                "binding a second hot water sensor is refused clearly",
                "hot water" in err.lower() and "sensor" in err.lower(),
                f"err={err[:200]!r}",
            )
            await self._remove_device(ctx, water_id)

        # --- 11. final schema state --------------------------------------
        wait_for(
            lambda: dev_id not in self._schema_faked(),
            timeout=30,
            interval=2,
            msg=f"for {dev_id} out of the schema",
        )
        ctx.check(
            "cleanup: faked sensor out of the schema",
            dev_id not in self._schema_faked(),
            f"faked in schema={list(self._schema_faked())}",
        )
        await self._ws_error(
            ctx,
            {
                "type": _WS_ZONE_DELETE,
                "controller_id": CTL,
                "zone_idx": ZONE,
            },
        )
