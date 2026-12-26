# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Constants for the RAMSES RF UI feature.

The feature adds the RAMSES RF web interface to Home Assistant: a
sidebar panel (Home, Device management, Health, Settings) and a
dashboard card with a dashboard strategy, all for the heating systems
of ramses_cc.

Its data comes from this feature's websocket commands (systems tree,
discovered devices, weak-signal actions; see ``websocket_commands.py``),
which read the ramses_cc coordinator; actions use the ramses_cc
services.

:platform: Home Assistant
:feature: RAMSES RF UI
:components: Sidebar panel, Dashboard card and strategy
"""

from typing import Any, Final

DOMAIN: Final = "ramses_rf_ui"

# Feature identification
FEATURE_ID: Final = "ramses_rf_ui"

FEATURE_NAME: Final = "RAMSES RF UI"
FEATURE_DESCRIPTION: Final = (
    "Sidebar panel and dashboard card: heating systems, zones, devices, "
    "device management, health and settings"
)

# Keys of the ramses_cc schema, shared by the modules of this feature.
SZ_CLASS_TRAIT: Final = "_class"
SZ_DEVICE_COMMENTS: Final = "device_comments"

# The status of a device that is not reported any more, as in ramses_cc.
LOST: Final = "lost"
SZ_MAIN_TCS: Final = "main_tcs"

# The ramses_cc integration to talk to.
CC_DOMAINS: Final = ("ramses_cc",)

# Feature options (in the Ramses Extras config entry options).
OPT_SIDEBAR: Final = "ramses_rf_ui_sidebar"
OPT_CARD: Final = "ramses_rf_ui_card"
OPT_EXTRAS: Final = "ramses_rf_ui_extras"

# Sidebar panel
PANEL_URL_PATH: Final = "ramses-rf"
PANEL_TITLE: Final = "Heat and ventilation UI"
PANEL_ICON: Final = "ramses:logo"
PANEL_ELEMENT: Final = "ramses-rf-ui-panel"

# Sidebar panel with all components in one place, next to the one above
# until it takes over from it.
EXTRAS_URL_PATH: Final = "ramses-extras"
EXTRAS_TITLE: Final = "Ramses Extras"
EXTRAS_ICON: Final = "mdi:view-dashboard-outline"
EXTRAS_ELEMENT: Final = "ramses-extras-panel"

# Frontend files (no build step), in this feature's frontend/ folder.
PANEL_FILE: Final = "ramses-rf-ui-panel.js"
EXTRAS_FILE: Final = "ramses-extras-panel.js"
# The RAMSES RF icon set (``ramses:logo``), for the sidebar and the
# dashboard.
ICONS_FILE: Final = "ramses-rf-ui-icons.js"
# The dashboard card and strategy.
CARDS_FILE: Final = "ramses-rf-ui-cards.js"
# Under /api/ so the frontend's service worker never caches it.
STATIC_URL: Final = "/api/ramses_extras/ramses_rf_ui/static"

# The feature creates no entities or cards for the card deployment
# framework.
RAMSES_RF_UI_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}
RAMSES_RF_UI_SWITCH_CONFIGS: dict[str, dict[str, Any]] = {}
RAMSES_RF_UI_NUMBER_CONFIGS: dict[str, dict[str, Any]] = {}
RAMSES_RF_UI_BOOLEAN_CONFIGS: dict[str, dict[str, Any]] = {}
RAMSES_RF_UI_BINARY_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}
RAMSES_RF_UI_WEBSOCKET_COMMANDS: dict[str, str] = {
    "systems_tree": "ramses_extras/ramses_rf_ui/systems/tree",
    "discovery_devices": "ramses_extras/ramses_rf_ui/discovery/devices",
    "weak_signal": "ramses_extras/ramses_rf_ui/health/weak_signal",
    "zone_assign": "ramses_extras/ramses_rf_ui/zones/assign",
    "zone_add": "ramses_extras/ramses_rf_ui/zones/add",
    "zone_remove": "ramses_extras/ramses_rf_ui/zones/remove",
    "zone_delete": "ramses_extras/ramses_rf_ui/zones/delete",
    "zone_use_name": "ramses_extras/ramses_rf_ui/zones/use_name",
    "zone_rename": "ramses_extras/ramses_rf_ui/zones/rename",
    "device_name": "ramses_extras/ramses_rf_ui/devices/name",
    "set_main_tcs": "ramses_extras/ramses_rf_ui/systems/main",
    "device_owner": "ramses_extras/ramses_rf_ui/devices/owner",
    "device_order": "ramses_extras/ramses_rf_ui/zones/device_order",
    "zone_order": "ramses_extras/ramses_rf_ui/zones/order",
    "gateway_packets": "ramses_extras/ramses_rf_ui/gateways/packets",
    "faked_add": "ramses_extras/ramses_rf_ui/faked/add",
    "faked_bind": "ramses_extras/ramses_rf_ui/faked/bind",
    "faked_source": "ramses_extras/ramses_rf_ui/faked/source",
    "faked_restore": "ramses_extras/ramses_rf_ui/faked/restore",
    "faked_forget": "ramses_extras/ramses_rf_ui/faked/forget",
    "faked_power_cycled": "ramses_extras/ramses_rf_ui/faked/power_cycled",
}
RAMSES_RF_UI_DEVICE_ENTITY_MAPPING: dict[str, dict[str, list[str]]] = {}
RAMSES_RF_UI_CARD_CONFIGS: list[dict[str, Any]] = []

# Entity structure for SimpleEntityManager
FEATURE_DEFINITION = {
    "feature_id": FEATURE_ID,
    "sensor_configs": RAMSES_RF_UI_SENSOR_CONFIGS,
    "switch_configs": RAMSES_RF_UI_SWITCH_CONFIGS,
    "number_configs": RAMSES_RF_UI_NUMBER_CONFIGS,
    "boolean_configs": RAMSES_RF_UI_BOOLEAN_CONFIGS,
    "binary_sensor_configs": RAMSES_RF_UI_BINARY_SENSOR_CONFIGS,
    "device_entity_mapping": RAMSES_RF_UI_DEVICE_ENTITY_MAPPING,
    "websocket_commands": RAMSES_RF_UI_WEBSOCKET_COMMANDS,
    "card_configs": RAMSES_RF_UI_CARD_CONFIGS,
    "required_entities": {},
    "entity_mappings": {},
}
