# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Sidebar panel, dashboard card and dashboard of the RAMSES RF UI feature.

The frontend files are served as static files from ``frontend/``; they
have no build step.  The panel is for administrators only.  It is not
linked to the ramses_cc integration card: its Configure button keeps
opening the ramses_cc options.

The panel is always there; only without a ramses_cc config entry there
is nothing to show.  The card and the dashboard are of the heating: each is
there while the Heating Control feature and its own switch are on, and
changes as soon as one of them does (no restart).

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

from ...const import (
    RELOAD_PENDING_KEY,
)
from ...extras_registry import extras_registry
from ...feature_utils import get_enabled_features_dict
from .const import (
    CC_DOMAINS,
    ICONS_FILE,
    PANEL_ELEMENT,
    PANEL_FILE,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL_PATH,
    STATIC_BASE,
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
    for path in sorted(FRONTEND_PATH.parent.parent.glob("*/frontend/*.js")):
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
        # The folder of each file that is not of this feature.
        self._folders: dict[str, str] = {}
        self._panel_domain: str | None = None
        self._unsub: Callable[[], None] | None = None

    def wanted(self) -> tuple[str | None, list[str]]:
        """Return the ramses_cc domain, and the files of what is on.

        :returns: ``(cc domain or None, files for the dashboards)``.
        :rtype: tuple[str | None, list[str]]
        """
        cc_entry = find_cc_entry(self.hass)
        if cc_entry is None:
            return None, []
        enabled = get_enabled_features_dict(
            self.hass, self.config_entry, prefer_hass_data=False
        )
        # The icon of the sidebar, and of the dashboard.
        files = [ICONS_FILE]
        for asset in extras_registry.get_panel_assets():
            feature_id = asset.get("feature_id")
            option = asset.get("option")
            module = asset.get("module")
            if (
                feature_id
                and option
                and module
                and enabled.get(feature_id)
                and self.config_entry.options.get(option, True)
                and module not in files
            ):
                files.append(module)
                self._folders[module] = asset["folder"]
        return cc_entry.domain, files

    def _panel_there(self) -> bool:
        """Return whether Home Assistant has the panel now."""
        return PANEL_URL_PATH in self.hass.data.get(frontend.DATA_PANELS, {})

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
            folders = {asset["folder"] for asset in extras_registry.get_panel_assets()}
            paths = [StaticPathConfig(STATIC_URL, str(FRONTEND_PATH), True)]
            paths += [
                StaticPathConfig(
                    f"{STATIC_BASE}/{folder}/frontend",
                    str(FRONTEND_PATH.parent.parent / folder / "frontend"),
                    True,
                )
                for folder in sorted(folders)
            ]
            await http.async_register_static_paths(paths)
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
        """Check again what to show when a relevant entry changes."""
        if entry.domain in CC_DOMAINS or entry is self.config_entry:
            self.hass.async_create_task(self.async_sync())

    def _url(self, name: str, cc_domain: str) -> str:
        """Return the URL of a frontend file, version and domain."""
        base = STATIC_URL
        if folder := self._folders.get(name):
            base = f"{STATIC_BASE}/{folder}/frontend"
        return f"{base}/{name}?v={self._version}&cc={cc_domain}"

    async def async_sync(self) -> None:
        """Show the panel, and the card and the dashboard that are on.

        :rtype: None
        """
        cc_domain, files = self.wanted()

        js_urls = {self._url(file, cc_domain) for file in files if cc_domain}
        # Scripts loaded on every page (they apply on the next page
        # load).
        for url in self._js_urls - js_urls:
            frontend.remove_extra_js_url(self.hass, url)
        for url in js_urls - self._js_urls:
            frontend.add_extra_js_url(self.hass, url)
        self._js_urls = js_urls

        if cc_domain is None:
            self._remove_panel()
        elif cc_domain == self._panel_domain:
            return
        elif self.hass.data.get(RELOAD_PENDING_KEY) is True and self._panel_there():
            # The panel survived the reload this setup is part of:
            # adopt it instead of re-registering the same thing.
            self._panel_domain = cc_domain
            return
        else:
            self._remove_panel()
            await panel_custom.async_register_panel(
                self.hass,
                frontend_url_path=PANEL_URL_PATH,
                webcomponent_name=PANEL_ELEMENT,
                module_url=self._url(PANEL_FILE, cc_domain),
                sidebar_title=PANEL_TITLE,
                sidebar_icon=PANEL_ICON,
                require_admin=True,
            )
            self._panel_domain = cc_domain
        _LOGGER.debug("RAMSES RF UI: ramses_cc=%s files=%s", cc_domain, files)

    @callback
    def _remove_panel(self) -> None:
        """Remove the panel from the sidebar, if it is there."""
        if self._panel_there():
            frontend.async_remove_panel(self.hass, PANEL_URL_PATH)
        self._panel_domain = None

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
        # dashboard for everyone looking at it, so it stays then.
        if self.hass.data.get(RELOAD_PENDING_KEY) is not True:
            self._remove_panel()

    def as_dict(self) -> dict[str, Any]:
        """Return the current state, for diagnostics and tests.

        :returns: The panel's cc domain and the scripts it added.
        :rtype: dict[str, Any]
        """
        return {
            "panel_domain": self._panel_domain,
            "js_urls": sorted(self._js_urls),
        }
