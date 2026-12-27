# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Sidebar panel and dashboard card of the RAMSES RF UI feature.

The frontend files are served as static files from ``frontend/``; they
have no build step.  The panel is for administrators only.  It is not
linked to the ramses_cc integration card: its Configure button keeps
opening the ramses_cc options.

What is shown follows the feature's two switches, *Sidebar panel* and
*Dashboard card*, and changes as soon as one of them does (no
restart).  A third one picks what the sidebar panel shows: heat and
ventilation, or all components in one place.  Nothing is shown without
a ramses_cc config entry.

:platform: Home Assistant
:feature: RAMSES RF UI
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from ...const import RELOAD_PENDING_KEY
from ...feature_utils import get_enabled_features_dict
from .const import (
    CARDS_FILE,
    CC_DOMAINS,
    EXTRAS_ELEMENT,
    EXTRAS_FILE,
    FEATURE_ID,
    ICONS_FILE,
    OPT_CARD,
    OPT_EXTRAS,
    OPT_SIDEBAR,
    PANEL_ELEMENT,
    PANEL_FILE,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL_PATH,
    STATIC_URL,
)

_LOGGER = logging.getLogger(__name__)

FRONTEND_PATH = Path(__file__).parent / "frontend"

# HA cannot unregister a static path, so serve it once per process.
DATA_STATIC_SERVED = "ramses_extras_ramses_rf_ui_static_served"


def frontend_hash() -> str:
    """Return a short hash of all frontend files, for cache busting.

    One version for all of them: the modules import each other with
    the query of the importing file, so they always match.

    :returns: The first 12 hex digits of a sha256 over the files.
    :rtype: str
    """
    digest = hashlib.sha256()
    for path in sorted(FRONTEND_PATH.glob("*.js")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def find_cc_entry(hass: HomeAssistant) -> ConfigEntry | None:
    """Return the ramses_cc config entry to use, if any.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: The first entry of the first domain in ``CC_DOMAINS``.
    :rtype: ConfigEntry | None
    """
    for domain in CC_DOMAINS:
        if entries := hass.config_entries.async_entries(domain):
            return entries[0]
    return None


class RamsesRfUi:
    """Adds and removes the sidebar panel and the dashboard card."""

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        """Initialise; nothing is shown until :meth:`async_start`.

        :param hass: Home Assistant instance.
        :type hass: HomeAssistant
        :param config_entry: The Ramses Extras config entry.
        :type config_entry: ConfigEntry
        :rtype: None
        """
        self.hass = hass
        self.config_entry = config_entry
        self._version = ""
        self._js_urls: set[str] = set()
        self._panel_domain: str | None = None
        self._panel_element: str | None = None
        self._unsub: Callable[[], None] | None = None

    def wanted(self) -> tuple[str | None, bool, bool]:
        """Return the ramses_cc domain, and what is switched on.

        Nothing is on without a ramses_cc config entry.

        :returns: ``(cc domain or None, sidebar panel on, card on)``.
        :rtype: tuple[str | None, bool, bool]
        """
        cc_entry = find_cc_entry(self.hass)
        if cc_entry is None:
            return None, False, False
        options = self.config_entry.options
        return (
            cc_entry.domain,
            bool(options.get(OPT_SIDEBAR, True)),
            bool(options.get(OPT_CARD, True)),
        )

    def _page(self) -> tuple[str, str]:
        """Return the element and the file of what the panel shows."""
        if self.config_entry.options.get(OPT_EXTRAS, False):
            return EXTRAS_ELEMENT, EXTRAS_FILE
        return PANEL_ELEMENT, PANEL_FILE

    def _element_there(self) -> str | None:
        """Return the element of the panel that Home Assistant has now."""
        panels = self.hass.data.get(frontend.DATA_PANELS, {})
        config = getattr(panels.get(PANEL_URL_PATH), "config", None) or {}
        # Where panel_custom keeps it.
        element = config.get("_panel_custom", {}).get("name")
        return element if isinstance(element, str) else None

    async def async_start(self) -> None:
        """Serve the files, show what is on, and follow changes.

        The files are served once per Home Assistant process; later
        changes of the ramses_cc or Ramses Extras entries re-sync.

        :rtype: None
        """
        # The http component can be absent (stubs say it never is).
        http = getattr(self.hass, "http", None)
        if http is None:
            return
        if not self.hass.data.get(DATA_STATIC_SERVED):
            await http.async_register_static_paths(
                [StaticPathConfig(STATIC_URL, str(FRONTEND_PATH), True)]
            )
            self.hass.data[DATA_STATIC_SERVED] = True
        self._version = await self.hass.async_add_executor_job(frontend_hash)

        self._unsub = async_dispatcher_connect(
            self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._on_entry_changed
        )
        await self.async_sync()

    @callback
    def _on_entry_changed(
        self,
        change: ConfigEntryChange,
        entry: ConfigEntry,
    ) -> None:
        """Re-check the switches when a relevant entry changes."""
        if entry.domain in CC_DOMAINS or entry is self.config_entry:
            self.hass.async_create_task(self.async_sync())

    def _url(self, name: str, cc_domain: str) -> str:
        """Return the URL of a frontend file, version and domain."""
        return f"{STATIC_URL}/{name}?v={self._version}&cc={cc_domain}"

    async def async_sync(self) -> None:
        """Show or hide the panel and the card, as the switches say.

        :rtype: None
        """
        cc_domain, sidebar, card = self.wanted()

        js_urls: set[str] = set()
        if cc_domain is not None:
            # The icon of the sidebar, and of the card's dashboard.
            if sidebar or card:
                js_urls.add(self._url(ICONS_FILE, cc_domain))
            if card:
                js_urls.add(self._url(CARDS_FILE, cc_domain))
        # Scripts loaded on every page (they apply on the next page
        # load).
        for url in self._js_urls - js_urls:
            frontend.remove_extra_js_url(self.hass, url)
        for url in js_urls - self._js_urls:
            frontend.add_extra_js_url(self.hass, url)
        self._js_urls = js_urls

        panel_domain = cc_domain if sidebar else None
        element, file = self._page()
        if panel_domain is None:
            self._remove_panel()
        elif (panel_domain, element) == (self._panel_domain, self._panel_element):
            return
        elif (
            self.hass.data.get(RELOAD_PENDING_KEY) is True
            and self._element_there() == element
        ):
            # The panel survived the reload this setup is part of:
            # adopt it instead of re-registering the same thing.
            self._panel_domain, self._panel_element = panel_domain, element
            return
        else:
            self._remove_panel()
            await panel_custom.async_register_panel(
                self.hass,
                frontend_url_path=PANEL_URL_PATH,
                webcomponent_name=element,
                module_url=self._url(file, panel_domain),
                sidebar_title=PANEL_TITLE,
                sidebar_icon=PANEL_ICON,
                require_admin=True,
            )
            self._panel_domain, self._panel_element = panel_domain, element
        _LOGGER.debug(
            "RAMSES RF UI: ramses_cc=%s sidebar=%s card=%s",
            cc_domain,
            element if sidebar else None,
            card,
        )

    @callback
    def _remove_panel(self) -> None:
        """Remove the panel from the sidebar, if it is there."""
        if PANEL_URL_PATH in self.hass.data.get(frontend.DATA_PANELS, {}):
            frontend.async_remove_panel(self.hass, PANEL_URL_PATH)
        self._panel_domain = self._panel_element = None

    @callback
    def async_stop(self) -> None:
        """Remove the panel and the card, and stop following changes.

        :rtype: None
        """
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        for url in self._js_urls:
            frontend.remove_extra_js_url(self.hass, url)
        self._js_urls = set()
        # A reload unloads and re-adds the entry in one go. Removing the
        # panel in between makes the frontend jump to the default
        # dashboard for everyone looking at it, so it stays then. Not
        # when this feature was turned off: nothing would remove it.
        if self.hass.data.get(RELOAD_PENDING_KEY) is True and not self._turned_off():
            return
        self._remove_panel()

    def _turned_off(self) -> bool:
        """Return whether the user turned this feature off."""
        enabled = get_enabled_features_dict(
            self.hass, self.config_entry, prefer_hass_data=False
        )
        return enabled.get(FEATURE_ID) is False

    def as_dict(self) -> dict[str, Any]:
        """Return the current state, for diagnostics and tests.

        :returns: The panel's cc domain and the scripts it added.
        :rtype: dict[str, Any]
        """
        return {
            "panel_domain": self._panel_domain,
            "js_urls": sorted(self._js_urls),
        }
