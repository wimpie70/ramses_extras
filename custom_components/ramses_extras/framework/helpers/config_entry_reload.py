# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Serialized config-entry reloads.

A settings change can arrive while a previous reload is still setting up the
integration. Reloading twice at once makes that setup read inconsistent entry
state; dropping the second change is worse, because the first reload may already
have read the old state. Requests are therefore serialized, and a request made
while a reload runs is repeated after it.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from ...const import RELOAD_PENDING_KEY, RELOAD_QUEUED_KEY

_LOGGER = logging.getLogger(__name__)


def async_request_config_entry_reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload a config entry after any reload that is already in progress.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param entry: The config entry to reload.
    :type entry: ConfigEntry
    """
    if hass.data.get(RELOAD_PENDING_KEY) is True:
        hass.data[RELOAD_QUEUED_KEY] = True
        return
    hass.data[RELOAD_PENDING_KEY] = True
    hass.data[RELOAD_QUEUED_KEY] = False
    hass.async_create_task(_async_reload_loop(hass, entry))


async def _async_reload_loop(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Run the requested reloads one after another."""
    try:
        while True:
            entry_id = getattr(entry, "entry_id", None)
            if not isinstance(entry_id, str) or not entry_id:
                break
            if hass.config_entries.async_get_entry(entry_id) is None:
                break
            try:
                await hass.config_entries.async_reload(entry_id)
            except Exception as err:  # a later request must not keep retrying it
                _LOGGER.warning("Failed to reload Ramses Extras: %s", err)
                break
            if hass.data.pop(RELOAD_QUEUED_KEY, False) is not True:
                break
    finally:
        hass.data.pop(RELOAD_PENDING_KEY, None)
        hass.data.pop(RELOAD_QUEUED_KEY, None)
