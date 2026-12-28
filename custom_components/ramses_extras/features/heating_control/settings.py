# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The settings of the Heating Control feature: what to show of it."""

from __future__ import annotations

from typing import Final

from ...const import OPT_HEATING_CARD, OPT_HEATING_DASHBOARD, OPT_HEATING_PAGE
from ...framework.helpers.config.settings import Section, Setting

SECTION: Final = Section(
    step_id="feature_heating_control",
    sentences=(
        f"The heating has {{{OPT_HEATING_PAGE}}}, {{{OPT_HEATING_CARD}}} "
        f"and {{{OPT_HEATING_DASHBOARD}}}.",
    ),
    settings=(
        Setting(
            key=OPT_HEATING_PAGE,
            name="Heating page in the RAMSES RF UI",
            default=True,
            words=("a page here", "no page here"),
            help="With its box on the overview.",
        ),
        Setting(
            key=OPT_HEATING_CARD,
            name="Heating card for Home Assistant dashboards",
            default=True,
            words=("a card", "no card"),
        ),
        Setting(
            key=OPT_HEATING_DASHBOARD,
            name="Heating dashboard in Home Assistant",
            default=True,
            words=("a dashboard", "no dashboard"),
            help="In the list when you add a dashboard.",
        ),
    ),
)
