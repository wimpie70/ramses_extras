# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The fan-scoped settings of the Temperature Control feature."""

from __future__ import annotations

from typing import Final, TypedDict

from ...framework.helpers.config.settings import Contribution, Section, Setting


class _NumberRange(TypedDict):
    """The numeric range of one temperature setting."""

    minimum: float
    maximum: float
    unit: str
    step: float


_DELTA: Final[_NumberRange] = {
    "minimum": 0.0,
    "maximum": 10.0,
    "unit": "°C",
    "step": 0.1,
}
_TEMPERATURE: Final[_NumberRange] = {
    "minimum": -10.0,
    "maximum": 30.0,
    "unit": "°C",
    "step": 0.5,
}

SECTION: Final = Section(
    step_id="feature_temp_control",
    group="ventilation",
    order=40,
    device_settings=(
        Setting(
            key="enabled",
            name="Enabled",
            default=False,
            help="Use Temperature Control for this fan.",
        ),
        Setting(
            key="comfort_delta_activate",
            name="Comfort activation delta",
            default=1.0,
            **_DELTA,
        ),
        Setting(
            key="comfort_delta_deactivate",
            name="Comfort deactivation delta",
            default=0.5,
            **_DELTA,
        ),
        Setting(
            key="cooling_delta_activate",
            name="Cooling activation delta",
            default=1.0,
            **_DELTA,
        ),
        Setting(
            key="cooling_delta_deactivate",
            name="Cooling deactivation delta",
            default=0.5,
            **_DELTA,
        ),
        Setting(
            key="min_outdoor_temp",
            name="Minimum outdoor temperature",
            default=10.0,
            **_TEMPERATURE,
        ),
        Setting(
            key="min_bypass_mode_interval_seconds",
            name="Minimum bypass change interval",
            default=180,
            minimum=0,
            maximum=3600,
            unit="s",
            step=30,
        ),
        Setting(
            key="default_desired_speed",
            name="Desired speed while cooling",
            default="high",
            choices={"low": "Low", "medium": "Medium", "high": "High"},
        ),
        Setting(
            key="dewpoint_guard_enabled",
            name="Dewpoint guard",
            default=False,
            help="Prevent condensation while cooling.",
        ),
        Setting(
            key="dewpoint_margin_c",
            name="Dewpoint margin",
            default=1.0,
            minimum=0.0,
            maximum=5.0,
            unit="°C",
            step=0.1,
        ),
        Setting(
            key="supply_cooler_delta_activate",
            name="Supply cooler activation delta",
            default=1.0,
            **_DELTA,
        ),
        Setting(
            key="supply_cooler_delta_deactivate",
            name="Supply cooler deactivation delta",
            default=0.5,
            **_DELTA,
        ),
        Setting(
            key="min_supply_temp",
            name="Minimum supply temperature",
            default=10.0,
            **_TEMPERATURE,
        ),
    ),
)

CONTRIBUTION: Final = Contribution(sections=(SECTION,))
