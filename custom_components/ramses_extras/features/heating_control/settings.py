# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The settings of the Heating Control feature: what to show of it."""

from __future__ import annotations

from typing import Final

from ...const import (
    OPT_HEATING_CARD,
    OPT_HEATING_DASHBOARD,
    OPT_HEATING_PAGE,
    OPT_HEATING_SCHEDULES,
)
from ...framework.helpers.config.settings import (
    Contribution,
    Section,
    SectionGroup,
    Setting,
)

SECTION: Final = Section(
    step_id="feature_heating_control",
    group="heating",
    order=10,
    settings=(
        Setting(
            key=OPT_HEATING_PAGE,
            name="Heating page in the RAMSES RF UI",
            default=True,
            help="With its box on the overview.",
        ),
        Setting(
            key=OPT_HEATING_CARD,
            name="Heating card for Home Assistant dashboards",
            default=True,
        ),
        Setting(
            key=OPT_HEATING_DASHBOARD,
            name="Heating dashboard in Home Assistant",
            default=True,
            help="In the list when you add a dashboard.",
        ),
        Setting(
            key=OPT_HEATING_SCHEDULES,
            name="Schedules and setpoints on the card and dashboard",
            default=True,
            help="To see and change them. Reads the schedules over the radio.",
        ),
    ),
)

CONTRIBUTION: Final = Contribution(
    groups=(SectionGroup(id="heating", name="Heating", order=30),),
    sections=(SECTION,),
)
