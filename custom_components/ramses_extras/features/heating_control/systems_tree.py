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

from typing import TYPE_CHECKING

from ...const import DOMAIN as EXTRAS_DOMAIN
from ...const import OPT_HEATING_PAGE

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def heating_page_status(hass: HomeAssistant) -> dict[str, bool]:
    """Return whether the heating presentation is enabled in the panel."""
    extras = hass.data.get(EXTRAS_DOMAIN, {})
    entry = extras.get("config_entry") if isinstance(extras, dict) else None
    return {
        "heating_enabled": entry is None
        or bool(entry.options.get(OPT_HEATING_PAGE, True))
    }
