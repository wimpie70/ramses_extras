from typing import Any

from .settings import CONTRIBUTION
from .systems_tree import systems_tree_status

DOMAIN = "ramses_debugger"

FEATURE_ID = "ramses_debugger"

RAMSES_DEBUGGER_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}
RAMSES_DEBUGGER_SWITCH_CONFIGS: dict[str, dict[str, Any]] = {}
RAMSES_DEBUGGER_NUMBER_CONFIGS: dict[str, dict[str, Any]] = {}
RAMSES_DEBUGGER_BOOLEAN_CONFIGS: dict[str, dict[str, Any]] = {}

RAMSES_DEBUGGER_WEBSOCKET_COMMANDS: dict[str, str] = {
    "traffic_get_stats": "ramses_extras/ramses_debugger/traffic/get_stats",
    "traffic_reset_stats": "ramses_extras/ramses_debugger/traffic/reset_stats",
    "traffic_subscribe_stats": "ramses_extras/ramses_debugger/traffic/subscribe_stats",
    "log_list_files": "ramses_extras/ramses_debugger/log/list_files",
    "log_get_tail": "ramses_extras/ramses_debugger/log/get_tail",
    "log_get_lines": "ramses_extras/ramses_debugger/log/get_lines",
    "log_search": "ramses_extras/ramses_debugger/log/search",
    "log_prepare_download": "ramses_extras/ramses_debugger/log/prepare_download",
    "packet_log_list_files": "ramses_extras/ramses_debugger/packet_log/list_files",
    "packet_log_get_messages": "ramses_extras/ramses_debugger/packet_log/get_messages",
    "messages_get_messages": "ramses_extras/ramses_debugger/messages/get_messages",
    "cache_get_stats": "ramses_extras/ramses_debugger/cache/get_stats",
    "cache_clear": "ramses_extras/ramses_debugger/cache/clear",
    "config_export": "ramses_extras/ramses_debugger/config/export",
    "config_diagnostics": "ramses_extras/ramses_debugger/config/diagnostics",
    "config_import": "ramses_extras/ramses_debugger/config/import",
}

RAMSES_DEBUGGER_DEVICE_ENTITY_MAPPING: dict[str, dict[str, list[str]]] = {
    "HvacVentilator": {
        "sensor": [],
        "switch": [],
        "number": [],
        "binary_sensor": [],
    },
}

RAMSES_DEBUGGER_CARD_CONFIGS: list[dict[str, Any]] = [
    {
        "card_id": "ramses-traffic-analyser",
        "card_name": "Ramses Traffic Analyser",
        "description": "Spreadsheet-like comms matrix for ramses_cc traffic",
        "location": "ramses_debugger",
        "preview": True,
        "documentation_url": "",
        "supported_device_types": ["HvacVentilator"],
        "javascript_file": "ramses-traffic-analyser.js",
    },
    {
        "card_id": "ramses-log-explorer",
        "card_name": "Ramses Log Explorer",
        "description": "Filter and extract context from the HA log file",
        "location": "ramses_debugger",
        "preview": True,
        "documentation_url": "",
        "supported_device_types": ["HvacVentilator"],
        "javascript_file": "ramses-log-explorer.js",
    },
    {
        "card_id": "ramses-packet-log-explorer",
        "card_name": "Ramses Packet Log Explorer",
        "description": "Explore the ramses packet/message log file",
        "location": "ramses_debugger",
        "preview": True,
        "documentation_url": "",
        "supported_device_types": ["HvacVentilator"],
        "javascript_file": "ramses-packet-log-explorer.js",
    },
    {
        "card_id": "ramses-humidity-diagnostics",
        "card_name": "Ramses Humidity Diagnostics",
        "description": (
            "Detect where the reported outdoor RH is measured "
            "(outside flow vs supply duct)"
        ),
        "location": "ramses_debugger",
        "preview": True,
        "documentation_url": ("https://github.com/wimpie70/ramses_extras/issues/304"),
        "supported_device_types": ["HvacVentilator"],
        "javascript_file": "ramses-humidity-diagnostics.js",
    },
]

FEATURE_DEFINITION = {
    "feature_id": FEATURE_ID,
    "sensor_configs": RAMSES_DEBUGGER_SENSOR_CONFIGS,
    "switch_configs": RAMSES_DEBUGGER_SWITCH_CONFIGS,
    "number_configs": RAMSES_DEBUGGER_NUMBER_CONFIGS,
    "boolean_configs": RAMSES_DEBUGGER_BOOLEAN_CONFIGS,
    "device_entity_mapping": RAMSES_DEBUGGER_DEVICE_ENTITY_MAPPING,
    "settings_contribution": CONTRIBUTION,
    "panel_example": {
        "module": "panel-example.js",
        "order": 90,
    },
    "websocket_commands": RAMSES_DEBUGGER_WEBSOCKET_COMMANDS,
    "systems_tree_provider": systems_tree_status,
    "card_configs": RAMSES_DEBUGGER_CARD_CONFIGS,
    "panel_settings": {
        "icon": "M4 5h16v14H4zM7 9l3 3-3 3M13 15h4",
    },
    "panel_contribution": {"module": "panel-contribution.js"},
    "required_entities": {},
    "entity_mappings": {
        # Entities needed by the humidity diagnostics card
        "outdoor_temp_entity": "sensor.{device_id}_outdoor_temp",
        "outdoor_humidity_entity": "sensor.{device_id}_outdoor_humidity",
        "supply_temp_entity": "sensor.{device_id}_supply_temp",
        "bypass_entity": "binary_sensor.{device_id}_bypass_position",
        # Control switches that must be suspended during a diagnostic run
        "temp_control_entity": "switch.temp_control_{device_id}",
        "co2_control_entity": "switch.co2_control_{device_id}",
        "dehum_mode_entity": "switch.dehumidify_{device_id}",
    },
}


def load_feature() -> None:
    from custom_components.ramses_extras.extras_registry import extras_registry

    extras_registry.register_device_mappings(RAMSES_DEBUGGER_DEVICE_ENTITY_MAPPING)
    extras_registry.register_websocket_commands(
        FEATURE_ID,
        RAMSES_DEBUGGER_WEBSOCKET_COMMANDS,
    )

    for card_config in RAMSES_DEBUGGER_CARD_CONFIGS:
        extras_registry.register_card_config(
            FEATURE_ID, {"card_id": card_config["card_id"]}
        )

    extras_registry.register_feature(FEATURE_ID)

    # Load YAML validator and import/export functions
    from .ramses_debugger_yaml import load_validator

    load_validator()


__all__ = [
    "FEATURE_ID",
    "FEATURE_DEFINITION",
    "RAMSES_DEBUGGER_DEVICE_ENTITY_MAPPING",
    "RAMSES_DEBUGGER_WEBSOCKET_COMMANDS",
    "RAMSES_DEBUGGER_CARD_CONFIGS",
    "load_feature",
]
