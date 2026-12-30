"""Default feature - shared entity definitions that all features can inherit from.
This feature is always enabled"""

from typing import Any

from homeassistant.helpers.entity import EntityCategory

from .settings import CONTRIBUTION

DOMAIN = "default"

# Feature identification
FEATURE_ID = "default"

# Base entity configurations (shared across features)
DEFAULT_SENSOR_CONFIGS = {
    "indoor_absolute_humidity": {
        "name_template": "Indoor Absolute Humidity {device_id}",
        "entity_category": EntityCategory.DIAGNOSTIC,
        "unit": "g/m³",
        "icon": "mdi:water-percent",
        "device_class": None,
        "supported_device_types": ["FAN"],
        "entity_template": "indoor_absolute_humidity_{device_id}",
    },
    "outdoor_absolute_humidity": {
        "name_template": "Outdoor Absolute Humidity {device_id}",
        "entity_category": EntityCategory.DIAGNOSTIC,
        "unit": "g/m³",
        "icon": "mdi:weather-partly-cloudy",
        "device_class": None,
        "supported_device_types": ["FAN"],
        "entity_template": "outdoor_absolute_humidity_{device_id}",
    },
    "fan_control_mode": {
        "name_template": "Fan Control Mode {device_id}",
        "entity_category": EntityCategory.DIAGNOSTIC,
        "icon": "mdi:tune-variant",
        "device_class": None,
        "supported_device_types": ["FAN"],
        "entity_template": "fan_control_mode_{device_id}",
    },
}

# Binary sensor configurations
DEFAULT_BINARY_SENSOR_CONFIGS = {
    "transport_state": {
        "name_template": "Transport State {device_id}",
        "entity_category": EntityCategory.DIAGNOSTIC,
        "icon": "mdi:network-strength-outline",
        "device_class": "connectivity",
        "supported_device_types": ["FAN"],
        "entity_template": "transport_state_{device_id}",
    },
}

# Empty base configs - features will define their own
DEFAULT_SWITCH_CONFIGS: dict[str, dict[str, Any]] = {}
DEFAULT_NUMBER_CONFIGS: dict[str, dict[str, Any]] = {}
DEFAULT_BOOLEAN_CONFIGS = DEFAULT_BINARY_SENSOR_CONFIGS

# Base device type to entity mapping
# Note: Default feature creates absolute humidity sensors for all devices
DEFAULT_DEVICE_ENTITY_MAPPING: dict[str, dict[str, Any]] = {
    "FAN": {
        "sensor": [
            "indoor_absolute_humidity",
            "outdoor_absolute_humidity",
            "fan_control_mode",
        ],
        "binary_sensor": ["transport_state"],
        # Other entity types will be added by individual features
    },
}

# Entity patterns for absolute humidity sensors
# Maps sensor types to their required underlying temperature and humidity entities
ENTITY_PATTERNS = {
    "indoor_absolute_humidity": ("indoor_temp", "indoor_humidity"),
    "outdoor_absolute_humidity": ("outdoor_temp", "outdoor_humidity"),
}

# WebSocket command constants for the default feature
WS_CMD_GET_AVAILABLE_DEVICES = "ramses_extras/get_available_devices"
WS_CMD_GET_BOUND_REM = "ramses_extras/get_bound_rem"
WS_CMD_GET_2411_SCHEMA = "ramses_extras/get_2411_schema"
WS_CMD_SEND_FAN_COMMAND = "ramses_extras/default/send_fan_command"
WS_CMD_GET_ENABLED_FEATURES = "ramses_extras/default/get_enabled_features"
WS_CMD_GET_CARDS_ENABLED = "ramses_extras/default/get_cards_enabled"
WS_CMD_GET_ENTITY_MAPPINGS = "ramses_extras/get_entity_mappings"
WS_CMD_GET_ALL_FEATURE_ENTITIES = "ramses_extras/get_all_feature_entities"
WS_CMD_GET_FAN_CONFIG_ASSOCIATIONS = "ramses_extras/get_fan_config_associations"
WS_CMD_GET_REMOTE_BINDINGS = "ramses_extras/get_remote_bindings"
WS_CMD_GET_BINDING_DIAGNOSTICS = "ramses_extras/get_binding_diagnostics"
WS_CMD_EXPORT_BINDINGS = "ramses_extras/export_bindings"
WS_CMD_GET_BINDING_SUGGESTIONS = "ramses_extras/get_binding_suggestions"
WS_CMD_GET_ZONES = "ramses_extras/get_zones"
WS_CMD_EXPORT_ZONES = "ramses_extras/export_zones"
WS_CMD_GET_ZONE_POSITION = "ramses_extras/get_zone_position"
WS_CMD_GET_ZONE_ADAPTER_DIAGNOSTICS = "ramses_extras/get_zone_adapter_diagnostics"
WS_CMD_GET_ZONE_COORDINATOR_STATE = "ramses_extras/get_zone_coordinator_state"
WS_CMD_SET_ZONE_DEMAND = "ramses_extras/set_zone_demand"
WS_CMD_CLEAR_ZONE_DEMAND = "ramses_extras/clear_zone_demand"
WS_CMD_SUBSCRIBE_MESSAGES = "ramses_extras/subscribe_messages"
WS_CMD_WEBSOCKET_INFO = "ramses_extras/websocket_info"
WS_CMD_RUN_ZONE_ACTUATION = "ramses_extras/run_zone_actuation"

# WebSocket commands for the default feature
DEFAULT_WEBSOCKET_COMMANDS = {
    "get_available_devices": WS_CMD_GET_AVAILABLE_DEVICES,
    "get_bound_rem": WS_CMD_GET_BOUND_REM,
    "get_2411_schema": WS_CMD_GET_2411_SCHEMA,
    "get_enabled_features": WS_CMD_GET_ENABLED_FEATURES,
    "get_cards_enabled": WS_CMD_GET_CARDS_ENABLED,
    "get_entity_mappings": WS_CMD_GET_ENTITY_MAPPINGS,
    "get_all_feature_entities": WS_CMD_GET_ALL_FEATURE_ENTITIES,
    "get_fan_config_associations": WS_CMD_GET_FAN_CONFIG_ASSOCIATIONS,
    "get_remote_bindings": WS_CMD_GET_REMOTE_BINDINGS,
    "get_binding_diagnostics": WS_CMD_GET_BINDING_DIAGNOSTICS,
    "export_bindings": WS_CMD_EXPORT_BINDINGS,
    "get_binding_suggestions": WS_CMD_GET_BINDING_SUGGESTIONS,
    "get_zones": WS_CMD_GET_ZONES,
    "export_zones": WS_CMD_EXPORT_ZONES,
    "get_zone_position": WS_CMD_GET_ZONE_POSITION,
    "get_zone_adapter_diagnostics": WS_CMD_GET_ZONE_ADAPTER_DIAGNOSTICS,
    "get_zone_coordinator_state": WS_CMD_GET_ZONE_COORDINATOR_STATE,
    "set_zone_demand": WS_CMD_SET_ZONE_DEMAND,
    "clear_zone_demand": WS_CMD_CLEAR_ZONE_DEMAND,
    "subscribe_messages": WS_CMD_SUBSCRIBE_MESSAGES,
    "websocket_info": WS_CMD_WEBSOCKET_INFO,
    "run_zone_actuation": WS_CMD_RUN_ZONE_ACTUATION,
}

# Default feature constant configuration for EntityManager
FEATURE_DEFINITION = {
    "feature_id": FEATURE_ID,
    "sensor_configs": DEFAULT_SENSOR_CONFIGS,
    "switch_configs": DEFAULT_SWITCH_CONFIGS,
    "number_configs": DEFAULT_NUMBER_CONFIGS,
    "boolean_configs": DEFAULT_BINARY_SENSOR_CONFIGS,
    "device_entity_mapping": DEFAULT_DEVICE_ENTITY_MAPPING,
    "settings_contribution": CONTRIBUTION,
    "websocket_commands": DEFAULT_WEBSOCKET_COMMANDS,
    "required_entities": {
        "sensor": [
            "indoor_absolute_humidity",
            "outdoor_absolute_humidity",
            "fan_control_mode",
        ],
        "binary_sensor": ["transport_state"],
    },
}


def load_feature() -> None:
    """Load default feature into the registry."""
    from custom_components.ramses_extras.extras_registry import extras_registry

    # Register entity configurations
    extras_registry.register_sensor_configs(DEFAULT_SENSOR_CONFIGS)
    extras_registry.register_switch_configs(DEFAULT_SWITCH_CONFIGS)
    extras_registry.register_number_configs(DEFAULT_NUMBER_CONFIGS)
    extras_registry.register_boolean_configs(DEFAULT_BINARY_SENSOR_CONFIGS)
    extras_registry.register_device_mappings(DEFAULT_DEVICE_ENTITY_MAPPING)

    # Register WebSocket commands
    extras_registry.register_websocket_commands("default", DEFAULT_WEBSOCKET_COMMANDS)

    # Also register the websocket_commands module for auto-discovery
    from custom_components.ramses_extras.features.default import websocket_commands

    # Load YAML validator and import/export functions
    from .default_yaml import load_validator

    load_validator()


__all__ = [
    "FEATURE_ID",
    "FEATURE_DEFINITION",
    "DEFAULT_SENSOR_CONFIGS",
    "DEFAULT_SWITCH_CONFIGS",
    "DEFAULT_NUMBER_CONFIGS",
    "DEFAULT_BOOLEAN_CONFIGS",
    "DEFAULT_DEVICE_ENTITY_MAPPING",
    "ENTITY_PATTERNS",
    "WS_CMD_GET_AVAILABLE_DEVICES",
    "WS_CMD_GET_BOUND_REM",
    "WS_CMD_GET_2411_SCHEMA",
    "WS_CMD_SEND_FAN_COMMAND",
    "WS_CMD_GET_ENABLED_FEATURES",
    "WS_CMD_GET_CARDS_ENABLED",
    "WS_CMD_GET_ENTITY_MAPPINGS",
    "WS_CMD_GET_ALL_FEATURE_ENTITIES",
    "WS_CMD_GET_FAN_CONFIG_ASSOCIATIONS",
    "WS_CMD_GET_REMOTE_BINDINGS",
    "WS_CMD_GET_BINDING_DIAGNOSTICS",
    "WS_CMD_EXPORT_BINDINGS",
    "WS_CMD_GET_BINDING_SUGGESTIONS",
    "WS_CMD_GET_ZONES",
    "WS_CMD_EXPORT_ZONES",
    "WS_CMD_GET_ZONE_POSITION",
    "WS_CMD_GET_ZONE_ADAPTER_DIAGNOSTICS",
    "WS_CMD_GET_ZONE_COORDINATOR_STATE",
    "WS_CMD_SET_ZONE_DEMAND",
    "WS_CMD_CLEAR_ZONE_DEMAND",
    "WS_CMD_SUBSCRIBE_MESSAGES",
    "DEFAULT_WEBSOCKET_COMMANDS",
    "load_feature",
]
