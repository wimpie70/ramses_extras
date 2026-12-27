"""Heating Control Feature.

The heating of the RAMSES RF UI, which can be turned off like any other
feature. See ``const.py``.
"""

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN


def create_heating_control_feature(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    skip_automation_setup: bool = False,
) -> dict[str, Any]:
    """Factory function to set up the Heating Control feature.

    There is nothing to start: the RAMSES RF UI does that.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param config_entry: The Ramses Extras config entry.
    :type config_entry: ConfigEntry
    :param skip_automation_setup: Unused (kept for consistency with the
        other features).
    :type skip_automation_setup: bool
    :returns: The feature name.
    :rtype: dict[str, Any]
    """
    return {"feature_name": DOMAIN}
