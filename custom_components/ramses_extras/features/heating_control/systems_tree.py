# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The Heating Control contribution to the systems tree.

The heating domain model itself belongs to the always-on RAMSES RF UI
shell.  This feature owns whether its heating presentation is visible.

:platform: Home Assistant
:feature: Heating Control systems-tree contribution
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

from ...const import DOMAIN as EXTRAS_DOMAIN
from ...const import (
    FEATURE_ID_HEATING_CONTROL,
    OPT_HEATING_PAGE,
    OPT_HEATING_SCHEDULES,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


# The module that shows and changes the schedules, for the card to load.
SCHEDULES: Final = {
    "feature_id": FEATURE_ID_HEATING_CONTROL,
    "module": "schedules.js",
}


def heating_status(hass: HomeAssistant) -> dict[str, Any]:
    """Return what is on: the page in the panel, and the schedules.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: ``heating_enabled``, and ``schedules``: the module for the
        heating card and dashboard, or None when they are off.
    :rtype: dict[str, Any]
    """
    extras = hass.data.get(EXTRAS_DOMAIN, {})
    entry = extras.get("config_entry") if isinstance(extras, dict) else None
    options = {} if entry is None else entry.options
    return {
        "heating_enabled": bool(options.get(OPT_HEATING_PAGE, True)),
        "schedules": SCHEDULES if options.get(OPT_HEATING_SCHEDULES, True) else None,
    }
