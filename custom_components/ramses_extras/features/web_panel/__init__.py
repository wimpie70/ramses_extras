"""Web Panel Feature.

The RAMSES RF web interface: a sidebar panel (Home, Device management,
Health, Settings) and a dashboard card with a dashboard strategy, for
the heating systems of ramses_cc.

The feature is global: it creates no entities and needs no
device-scoped configuration.  Its data comes from its own websocket
commands, which read the ramses_cc coordinator (see ``const.py``).
"""

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN as WEB_PANEL_DOMAIN
from .layout import DATA_KEY as LAYOUT_KEY
from .layout import PanelLayout
from .panel import WebPanel

_LOGGER = logging.getLogger(__name__)


async def create_web_panel_feature(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    skip_automation_setup: bool = False,
) -> dict[str, Any]:
    """Factory function to set up the Web Panel feature.

    Loads the saved panel layout (zone order) and starts the panel
    manager; both are stopped when the config entry unloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param config_entry: The Ramses Extras config entry.
    :type config_entry: ConfigEntry
    :param skip_automation_setup: Unused (kept for consistency with the
        other features).
    :type skip_automation_setup: bool
    :returns: The panel manager and the feature name.
    :rtype: dict[str, Any]
    """
    layout = PanelLayout(hass)
    await layout.async_load()
    hass.data[LAYOUT_KEY] = layout
    config_entry.async_on_unload(lambda: hass.data.pop(LAYOUT_KEY, None))

    web_panel = WebPanel(hass, config_entry)
    await web_panel.async_start()
    config_entry.async_on_unload(web_panel.async_stop)
    _LOGGER.debug("Created feature '%s'", WEB_PANEL_DOMAIN)
    return {
        "web_panel": web_panel,
        "feature_name": WEB_PANEL_DOMAIN,
    }


__all__ = ["WebPanel", "create_web_panel_feature"]
