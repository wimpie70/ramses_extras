# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Constants for the RAMSES RF UI feature.

The feature adds the RAMSES RF web interface to Home Assistant: a
sidebar panel with all components (overview, heating, ventilation,
gateways, debugger, settings) and a dashboard card with a dashboard
strategy, for the heating and ventilation systems of ramses_cc.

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
    "The page with all components, in the sidebar, and the dashboard card: "
    "heating, ventilation, devices, gateways and settings"
)

# Keys of the ramses_cc schema, shared by the modules of this feature.
SZ_CLASS_TRAIT: Final = "_class"
SZ_DEVICE_COMMENTS: Final = "device_comments"

# The status of a device that is not reported any more, as in ramses_cc.
LOST: Final = "lost"
SZ_MAIN_TCS: Final = "main_tcs"

# The ramses_cc integration to talk to.
CC_DOMAINS: Final = ("ramses_cc",)

# Sidebar panel
PANEL_URL_PATH: Final = "ramses-rf"
PANEL_TITLE: Final = "RAMSES RF UI"
PANEL_ICON: Final = "ramses:logo"
PANEL_ELEMENT: Final = "ramses-extras-panel"

# Frontend files (no build step), in this feature's frontend/ folder.
PANEL_FILE: Final = "ramses-extras-panel.js"
# The RAMSES RF icon set (``ramses:logo``), for the sidebar and the
# dashboard.
ICONS_FILE: Final = "ramses-rf-ui-icons.js"
# The dashboard card of the heating, and its dashboard strategy.
CARD_FILE: Final = "ramses-rf-ui-card.js"
DASHBOARD_FILE: Final = "ramses-rf-ui-dashboard.js"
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
    "keep_device": "ramses_extras/ramses_rf_ui/health/keep",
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
    "systems_changes": "ramses_extras/ramses_rf_ui/systems/changes",
    "faked_add": "ramses_extras/ramses_rf_ui/faked/add",
    "faked_bind": "ramses_extras/ramses_rf_ui/faked/bind",
    "faked_source": "ramses_extras/ramses_rf_ui/faked/source",
    "faked_restore": "ramses_extras/ramses_rf_ui/faked/restore",
    "faked_forget": "ramses_extras/ramses_rf_ui/faked/forget",
    "faked_power_cycled": "ramses_extras/ramses_rf_ui/faked/power_cycled",
    "settings": "ramses_extras/ramses_rf_ui/settings",
    "settings_save": "ramses_extras/ramses_rf_ui/settings/save",
}
RAMSES_RF_UI_DEVICE_ENTITY_MAPPING: dict[str, dict[str, list[str]]] = {}
RAMSES_RF_UI_CARD_CONFIGS: list[dict[str, Any]] = []

# Browser-local preferences of the panel itself. The shell owns their editor;
# this declares where that editor is in the settings, as panel metadata.
PANEL_UI_SETTINGS_SECTIONS: Final = [
    {
        "step_id": "panel_ui",
        "label": "User Interface",
        "group": "extras",
        "after": "advanced_settings",
        "icon": "M4 5h16v11H4zM10 20h4M12 16v4",
    }
]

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
    "panel_settings": {"settings_sections": PANEL_UI_SETTINGS_SECTIONS},
    "required_entities": {},
    "entity_mappings": {},
}
