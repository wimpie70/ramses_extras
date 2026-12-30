# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The fan-scoped settings of the Humidity Control feature."""

from __future__ import annotations

from typing import Final

from ...framework.helpers.config.settings import Contribution, Section, Setting

SECTION: Final = Section(
    step_id="feature_humidity_control",
    group="ventilation",
    order=30,
    device_settings=(
        Setting(
            key="enabled",
            name="Enabled",
            default=False,
            help="Use Humidity Control for this fan.",
        ),
        Setting(
            key="overrun_minutes",
            name="Overrun after humidity control",
            default=0.0,
            minimum=0,
            maximum=120,
            unit="min",
            step=1,
            help="Zero disables the fallback overrun.",
        ),
        Setting(
            key="overrun_speed",
            name="Overrun speed",
            default="medium",
            choices={"low": "Low", "medium": "Medium"},
        ),
        Setting(
            key="spike_enabled",
            name="Humidity spike detection",
            default=False,
            help="Boost when indoor humidity rises quickly, for example in a shower.",
        ),
        Setting(
            key="spike_rise_percent",
            name="Spike rise",
            default=10.0,
            minimum=1,
            maximum=50,
            unit="%",
            step=0.5,
        ),
        Setting(
            key="spike_window_minutes",
            name="Spike window",
            default=5,
            minimum=1,
            maximum=60,
            unit="min",
            step=1,
        ),
        Setting(
            key="spike_ignore_outdoor",
            name="Ignore spikes from outdoor air",
            default=False,
            help="Suppress a spike when outdoor absolute humidity is high.",
        ),
    ),
)

CONTRIBUTION: Final = Contribution(sections=(SECTION,))
