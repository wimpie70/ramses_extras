# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Constants for the Web Panel feature.

The feature adds the RAMSES RF web interface to Home Assistant: a
sidebar panel (Home, Device management, Health, Settings) and a
dashboard card with a dashboard strategy, all for the heating systems
of ramses_cc.

Its data comes from this feature's websocket commands (systems tree,
discovered devices, weak-signal actions; see ``websocket_commands.py``),
which read the ramses_cc coordinator; actions use the ramses_cc
services.

:platform: Home Assistant
:feature: Web Panel
:components: Sidebar panel, Dashboard card and strategy
"""

from typing import Any, Final

DOMAIN: Final = "web_panel"

# Feature identification
FEATURE_ID: Final = "web_panel"

FEATURE_NAME: Final = "RAMSES RF Web Panel"
FEATURE_DESCRIPTION: Final = (
    "Sidebar panel and dashboard card: heating systems, zones, devices, "
    "device management, health and settings"
)

# The ramses_cc integration to talk to.
CC_DOMAINS: Final = ("ramses_cc",)

# Feature options (in the Ramses Extras config entry options).
OPT_SIDEBAR: Final = "web_panel_sidebar"
OPT_CARD: Final = "web_panel_card"

# Sidebar panel
PANEL_URL_PATH: Final = "ramses-rf"
PANEL_TITLE: Final = "RAMSES RF"
PANEL_ICON: Final = "ramses:logo"
PANEL_ELEMENT: Final = "ramses-cc-panel"

# Frontend files (no build step), in this feature's frontend/ folder.
PANEL_FILE: Final = "ramses-cc-panel.js"
# The RAMSES RF icon set (``ramses:logo``), for the sidebar icon.
ICONS_FILE: Final = "ramses-cc-icons.js"
# The dashboard card and strategy.
CARDS_FILE: Final = "ramses-cc-cards.js"
# Under /api/ so the frontend's service worker never caches it.
STATIC_URL: Final = "/api/ramses_extras/web_panel/static"

# The feature creates no entities or cards for the card deployment
# framework.
WEB_PANEL_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}
WEB_PANEL_SWITCH_CONFIGS: dict[str, dict[str, Any]] = {}
WEB_PANEL_NUMBER_CONFIGS: dict[str, dict[str, Any]] = {}
WEB_PANEL_BOOLEAN_CONFIGS: dict[str, dict[str, Any]] = {}
WEB_PANEL_BINARY_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}
WEB_PANEL_WEBSOCKET_COMMANDS: dict[str, str] = {
    "systems_tree": "ramses_extras/web_panel/systems/tree",
    "discovery_devices": "ramses_extras/web_panel/discovery/devices",
    "weak_signal": "ramses_extras/web_panel/health/weak_signal",
    "zone_assign": "ramses_extras/web_panel/zones/assign",
    "zone_add": "ramses_extras/web_panel/zones/add",
    "zone_remove": "ramses_extras/web_panel/zones/remove",
    "zone_delete": "ramses_extras/web_panel/zones/delete",
    "zone_order": "ramses_extras/web_panel/zones/order",
}
WEB_PANEL_DEVICE_ENTITY_MAPPING: dict[str, dict[str, list[str]]] = {}
WEB_PANEL_CARD_CONFIGS: list[dict[str, Any]] = []

# Entity structure for SimpleEntityManager
FEATURE_DEFINITION = {
    "feature_id": FEATURE_ID,
    "sensor_configs": WEB_PANEL_SENSOR_CONFIGS,
    "switch_configs": WEB_PANEL_SWITCH_CONFIGS,
    "number_configs": WEB_PANEL_NUMBER_CONFIGS,
    "boolean_configs": WEB_PANEL_BOOLEAN_CONFIGS,
    "binary_sensor_configs": WEB_PANEL_BINARY_SENSOR_CONFIGS,
    "device_entity_mapping": WEB_PANEL_DEVICE_ENTITY_MAPPING,
    "websocket_commands": WEB_PANEL_WEBSOCKET_COMMANDS,
    "card_configs": WEB_PANEL_CARD_CONFIGS,
    "required_entities": {},
    "entity_mappings": {},
}
