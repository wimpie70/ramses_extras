# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The settings of Ramses Extras itself: this feature is always on."""

from __future__ import annotations

from typing import Final

from ...framework.helpers.config.settings import (
    Contribution,
    Section,
    SectionGroup,
    Setting,
)

_LEVELS: Final = {
    "debug": "Everything, also for debugging",
    "info": "Information, warnings and errors",
    "warning": "Warnings and errors",
    "error": "Only errors",
}

SECTION: Final = Section(
    step_id="advanced_settings",
    group="extras",
    order=20,
    settings=(
        Setting(
            key="frontend_log_level",
            name="Console of the browser",
            # Before it had levels it was only on or off.
            default=lambda _, options: "debug" if options.get("debug_mode") else "info",
            choices=_LEVELS,
            help="What the cards of Ramses Extras write there.",
        ),
        Setting(
            key="log_level",
            name="Log of Home Assistant",
            default="info",
            choices=_LEVELS,
            help="What Ramses Extras writes there. Debugging makes it a lot longer.",
        ),
    ),
    follow=lambda changed: (
        {"debug_mode": changed["frontend_log_level"] == "debug"}
        if "frontend_log_level" in changed
        else {}
    ),
)

CONTRIBUTION: Final = Contribution(
    groups=(
        SectionGroup(id="extras", name="Extras Configuration", order=10),
        # For what is of no component.
        SectionGroup(id="other", name="Other", order=90),
    ),
    # Which features are on is not an option: the page and the flow know it.
    sections=(Section(step_id="features", group="extras", order=10), SECTION),
)
