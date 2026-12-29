"""Recipe R181: filter reset with unknown days (ramses_cc issue 1535)."""

from __future__ import annotations

from typing import Any, cast

from ..base import Recipe, RecipeContext
from ..const import FAN, REM
from ..helpers import (
    call_service,
    get_current_instance,
    get_entities,
    get_persistent_notifications,
    load_profile_yaml,
    wait_for,
    wait_for_schema_populated,
    wait_for_transport_ready,
    ws_send,
)
from ..profile import minimal_hvac_yaml

BEFORE_RESET = "0000FE00006F"
AFTER_RESET = "00FEFEC86F6F"
NOTIFICATION_ID = f"ramses_cc_filter_change_{FAN.replace(':', '_')}"
DEVICE_SIMULATOR_WS = "ramses_extras/device_simulator"
WS_ACTIVATE_DEVICE = DEVICE_SIMULATOR_WS + "/activate_profile_device"


class R181FilterResetUnknownDaysIssue1535(Recipe):
    """End-to-end regression for the Vasco T350 filter reset sequence."""

    id = "R181"
    seq = 1810
    title = "Filter reset clears stale zero days (issue 1535)"
    tags = ("fan", "filter", "10D0", "notification")

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 181: filter reset unknown days")

        try:
            await load_profile_yaml(ctx.token, minimal_hvac_yaml(), speed=0.01)
        except RuntimeError as err:
            ctx.check("minimal HVAC profile loads", False, str(err)[:120])
            return
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)

        for device_id in (FAN, REM):
            try:
                await ws_send(
                    ctx.token,
                    {
                        "type": WS_ACTIVATE_DEVICE,
                        "device_id": device_id,
                    },
                )
            except RuntimeError:
                pass
        wait_for_schema_populated(timeout=20)

        # Stop autonomous FAN heartbeats so they cannot overwrite the exact
        # 10D0 sequence being tested.  Manual injection is unaffected.
        try:
            await ws_send(
                ctx.token,
                {
                    "type": "ramses_extras/device_simulator/silence_devices",
                    "device_ids": [FAN],
                },
            )
        except RuntimeError:
            pass

        # Make the check independent of notifications left by earlier runs.
        try:
            call_service(
                ctx.token,
                "persistent_notification",
                "dismiss",
                {"notification_id": NOTIFICATION_ID},
            )
        except RuntimeError:
            pass

        normalized = FAN.replace(":", "_")

        def _find_sensor(*, percent: bool) -> dict[str, Any] | None:
            for entity in get_entities(ctx.token):
                entity_id = entity.get("entity_id", "")
                if not entity_id.startswith("sensor."):
                    continue
                if normalized not in entity_id:
                    continue
                if "filter_remaining" not in entity_id:
                    continue
                unit = entity.get("attributes", {}).get("unit_of_measurement")
                if (unit == "%") == percent:
                    return cast(dict[str, Any], entity)
            return None

        def _sensor_state(*, percent: bool) -> str | None:
            entity = _find_sensor(percent=percent)
            if entity is None:
                return None
            return cast(str | None, entity.get("state"))

        def _sensor_float(*, percent: bool) -> float | None:
            state = _sensor_state(percent=percent)
            try:
                return float(state) if state is not None else None
            except ValueError:
                return None

        wait_for(
            lambda: (
                _find_sensor(percent=False) is not None
                and _find_sensor(percent=True) is not None
            ),
            timeout=30,
            interval=1,
            msg="for filter remaining sensors",
            floor=5.0,
        )
        ctx.check(
            "filter remaining sensors exist",
            _find_sensor(percent=False) is not None
            and _find_sensor(percent=True) is not None,
            f"days={_sensor_state(percent=False)}, "
            f"percent={_sensor_state(percent=True)}",
        )
        if _find_sensor(percent=False) is None:
            return

        hgi_id = get_current_instance().hgi_id
        call_service(
            ctx.token,
            "ramses_extras",
            "device_simulator_inject_message",
            {
                "source_id": FAN,
                "dst": hgi_id,
                "verb": "RP",
                "code": "10D0",
                "payload": BEFORE_RESET,
            },
        )

        def _pre_zero_state() -> bool:
            days_zero = _sensor_float(percent=False) == 0
            percent_zero = _sensor_float(percent=True) == 0
            return days_zero and percent_zero

        pre_reset_state = wait_for(
            _pre_zero_state,
            timeout=20,
            interval=1,
            msg="for pre-reset zero filter state",
            floor=5.0,
        )
        ctx.check(
            "pre-reset payload hydrates zero days and percent",
            pre_reset_state,
            f"days={_sensor_state(percent=False)}, "
            f"percent={_sensor_state(percent=True)}",
        )

        notifications = await get_persistent_notifications(ctx.token)
        notification_present = any(
            n.get("notification_id") == NOTIFICATION_ID for n in notifications
        )
        ctx.check(
            "zero filter state creates the notification",
            notification_present,
            f"ids={[n.get('notification_id') for n in notifications]}",
        )

        call_service(
            ctx.token,
            "ramses_extras",
            "device_simulator_inject_message",
            {
                "source_id": FAN,
                "dst": REM,
                "verb": "I",
                "code": "10D0",
                "payload": AFTER_RESET,
            },
        )

        post_reset_state = wait_for(
            lambda: (
                _sensor_state(percent=False) == "unknown"
                and _sensor_float(percent=True) == 100
            ),
            timeout=20,
            interval=1,
            msg="for post-reset unknown days and 100 percent",
            floor=5.0,
        )
        ctx.check(
            "post-reset payload shows unknown days and 100 percent",
            post_reset_state,
            f"days={_sensor_state(percent=False)}, "
            f"percent={_sensor_state(percent=True)}",
        )

        notifications = await get_persistent_notifications(ctx.token)
        notification_present = any(
            n.get("notification_id") == NOTIFICATION_ID for n in notifications
        )
        ctx.check(
            "filter reset clears the notification",
            not notification_present,
            f"ids={[n.get('notification_id') for n in notifications]}",
        )
