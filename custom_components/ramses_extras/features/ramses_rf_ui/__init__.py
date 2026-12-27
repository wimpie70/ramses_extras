"""RAMSES RF UI Feature.

The RAMSES RF UI: a sidebar panel with all components (overview,
heating, ventilation, gateways, debugger, settings) and a dashboard
card with a dashboard strategy, for the heating and ventilation
systems of ramses_cc.

It is part of Ramses Extras itself: always on, with no switch.  The
components in it are features that can be turned off.

It creates no entities and needs no device-scoped configuration.  Its
data comes from its own websocket commands, which read the ramses_cc
coordinator (see ``const.py``).
"""

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN as RAMSES_RF_UI_DOMAIN
from .faking import FakedSensorFeed
from .layout import DATA_KEY as LAYOUT_KEY
from .layout import PanelLayout
from .panel import RamsesRfUi

_LOGGER = logging.getLogger(__name__)


async def create_ramses_rf_ui_feature(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    skip_automation_setup: bool = False,
) -> dict[str, Any]:
    """Factory function to set up the RAMSES RF UI feature.

    Loads the saved panel layout (zone order), and starts the feed of the
    faked sensors and the panel manager; all are stopped when the config
    entry unloads.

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

    def _remove_layout() -> None:
        # Must return None: HA schedules a truthy result as a task.
        hass.data.pop(LAYOUT_KEY, None)

    config_entry.async_on_unload(_remove_layout)

    # Also with the Heating Control feature off: a zone needs its temperature.
    feed = FakedSensorFeed(hass)
    await feed.async_start()
    config_entry.async_on_unload(feed.async_stop)

    ramses_rf_ui = RamsesRfUi(hass, config_entry)
    await ramses_rf_ui.async_start()
    config_entry.async_on_unload(ramses_rf_ui.async_stop)
    _LOGGER.debug("Created feature '%s'", RAMSES_RF_UI_DOMAIN)
    return {
        "ramses_rf_ui": ramses_rf_ui,
        "feature_name": RAMSES_RF_UI_DOMAIN,
    }


__all__ = ["RamsesRfUi", "create_ramses_rf_ui_feature"]
