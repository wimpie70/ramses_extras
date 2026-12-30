# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The fan-scoped settings of the CO2 Control feature."""

from __future__ import annotations

from typing import Final

from ...framework.helpers.config.settings import Contribution, Section, Setting

SECTION: Final = Section(
    step_id="feature_co2_control",
    group="ventilation",
    order=50,
    device_settings=(
        Setting(
            key="enabled",
            name="Enabled",
            default=False,
            help="Use CO2 Control for this fan.",
        ),
        Setting(
            key="default_threshold",
            name="CO2 threshold",
            default=800,
            minimum=400,
            maximum=2000,
            unit="ppm",
            step=50,
        ),
        Setting(
            key="high_threshold",
            name="High CO2 threshold",
            default=1200,
            minimum=400,
            maximum=2500,
            unit="ppm",
            step=50,
        ),
        Setting(
            key="activation_hysteresis",
            name="Activation hysteresis",
            default=25,
            minimum=0,
            maximum=500,
            unit="ppm",
            step=10,
        ),
        Setting(
            key="deactivation_hysteresis",
            name="Deactivation hysteresis",
            default=-25,
            minimum=-500,
            maximum=0,
            unit="ppm",
            step=10,
        ),
        Setting(
            key="priority_over_humidity",
            name="Priority over humidity",
            default=True,
            help="Let CO2 demand win over humidity demand on this fan.",
        ),
    ),
)

CONTRIBUTION: Final = Contribution(sections=(SECTION,))
