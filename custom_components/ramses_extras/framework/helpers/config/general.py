# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The settings of Ramses Extras itself, of no feature."""

from __future__ import annotations

from typing import Final

from .settings import Section, Setting

_LEVELS: Final = {
    "debug": "everything, also for debugging",
    "info": "information, warnings and errors",
    "warning": "warnings and errors",
    "error": "only errors",
}

SECTION: Final = Section(
    step_id="advanced_settings",
    sentences=(
        "Of Ramses Extras, the log of Home Assistant gets {log_level}.",
        "Its cards write {frontend_log_level} to the console of the browser.",
    ),
    settings=(
        Setting(
            key="frontend_log_level",
            name="Console of the browser",
            # Before it had levels it was only on or off.
            default=lambda _, options: "debug" if options.get("debug_mode") else "info",
            choices=_LEVELS,
            help="For who looks into a problem with a card.",
        ),
        Setting(
            key="log_level",
            name="Log of Home Assistant",
            default="info",
            choices=_LEVELS,
            help="Debugging makes the log a lot longer.",
        ),
    ),
    follow=lambda changed: (
        {"debug_mode": changed["frontend_log_level"] == "debug"}
        if "frontend_log_level" in changed
        else {}
    ),
)
