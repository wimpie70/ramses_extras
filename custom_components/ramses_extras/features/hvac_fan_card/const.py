"""HVAC Fan Card feature - Advanced control card for Orcon ventilation systems."""

from typing import Any

from ...framework.helpers.config.settings import Contribution, Section

DOMAIN = "hvac_fan_card"

# Feature identification
FEATURE_ID = "hvac_fan_card"

# HVAC Fan Card inherits shared sensor from default feature
# No additional entity configurations needed - uses shared sensor
HVAC_FAN_CARD_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}
HVAC_FAN_CARD_SWITCH_CONFIGS: dict[str, dict[str, Any]] = {}
HVAC_FAN_CARD_NUMBER_CONFIGS: dict[str, dict[str, Any]] = {}
HVAC_FAN_CARD_BOOLEAN_CONFIGS: dict[str, dict[str, Any]] = {}

# WebSocket commands for the HVAC fan card feature
# Note: Fan commands are now provided by the default feature for all cards to use
HVAC_FAN_CARD_WEBSOCKET_COMMANDS: dict[str, str] = {}

# HVAC Fan Card is a dashboard card feature
# The device mapping indicates which device types the card supports,
# but the card doesn't create any entities - it uses existing ones from default feature
# The empty lists indicate no entities are created by this feature
HVAC_FAN_CARD_DEVICE_ENTITY_MAPPING: dict[str, dict[str, list[str]]] = {
    "HvacVentilator": {
        "sensor": [],  # Uses sensors from default feature
        "switch": [],
        "number": [],
        "binary_sensor": [],
    },
}

# Card configurations for feature-centric card management
# To add new cards, simply add another dictionary to this list
HVAC_FAN_CARD_CONFIGS: list[dict[str, Any]] = [
    {
        "card_id": "hvac-fan-card",
        "card_name": "HVAC Fan Card",
        "description": "Advanced fan card for control and configuration",
        "location": "hvac_fan_card",
        "preview": True,
        "documentation_url": "https://github.com/wimpie70/ramses_extras/wiki/HVAC-Fan-Card",
        "supported_device_types": ["HvacVentilator"],
        "javascript_file": "hvac-fan-card.js",
    },
    # Example: Uncomment and modify to add a second card
    # {
    #     "card_id": "hvac-status-card",
    #     "card_name": "HVAC Status Card",
    #     "description": "Status monitoring card for HVAC systems",
    #     "location": "hvac_fan_card",
    #     "preview": True,
    #     "documentation_url": "https://github.com/wimpie70/ramses_extras/wiki/HVAC-Status-Card",
    #     "supported_device_types": ["HvacVentilator"],
    #     "javascript_file": "hvac-status-card.js",
    # },
]

# Feature-specific constants for HVAC Fan Card management

FEATURE_DEFINITION = {
    "feature_id": FEATURE_ID,
    "sensor_configs": HVAC_FAN_CARD_SENSOR_CONFIGS,
    "switch_configs": HVAC_FAN_CARD_SWITCH_CONFIGS,
    "number_configs": HVAC_FAN_CARD_NUMBER_CONFIGS,
    "boolean_configs": HVAC_FAN_CARD_BOOLEAN_CONFIGS,
    "device_entity_mapping": HVAC_FAN_CARD_DEVICE_ENTITY_MAPPING,
    "settings_contribution": Contribution(
        sections=(
            Section(step_id="feature_hvac_fan_card", group="ventilation", order=20),
        ),
    ),
    "panel_settings": {
        "icon": (
            "M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4"
            "M8.5 7a5 5 0 0 1 7 0M6 4.5a8.5 8.5 0 0 1 12 0"
        ),
    },
    "panel_example": {
        "module": "panel-example.js",
        "order": 20,
        "requires_fan": True,
    },
    "ventilation_card": {
        "element": "hvac-fan-card",
        "module": "hvac-fan-card.js",
    },
    "websocket_commands": HVAC_FAN_CARD_WEBSOCKET_COMMANDS,
    "card_configs": HVAC_FAN_CARD_CONFIGS,
    "required_entities": {},
    "entity_mappings": {
        # Absolute humidity sensors provided by integration
        "indoor_abs_humid_entity": "sensor.indoor_absolute_humidity_{device_id}",
        "outdoor_abs_humid_entity": "sensor.outdoor_absolute_humidity_{device_id}",
        "fan_control_mode_entity": "sensor.fan_control_mode_{device_id}",
        # Temperature sensors
        "indoor_temp_entity": "sensor.{device_id}_indoor_temp",
        "outdoor_temp_entity": "sensor.{device_id}_outdoor_temp",
        "supply_temp_entity": "sensor.{device_id}_supply_temp",
        "exhaust_temp_entity": "sensor.{device_id}_exhaust_temp",
        # Humidity sensors
        "indoor_humidity_entity": "sensor.{device_id}_indoor_humidity",
        "outdoor_humidity_entity": "sensor.{device_id}_outdoor_humidity",
        # Fan / airflow sensors
        "fan_info_entity": "sensor.{device_id}_fan_info",
        "fan_speed_entity": "sensor.{device_id}_fan_rate",
        "exhaust_fan_speed_entity": "sensor.{device_id}_exhaust_fan_speed",
        "supply_fan_speed_entity": "sensor.{device_id}_supply_fan_speed",
        "fan_mode_entity": "sensor.{device_id}_fan_mode",
        "supply_flow_entity": "sensor.{device_id}_supply_flow",
        "exhaust_flow_entity": "sensor.{device_id}_exhaust_flow",
        # Temporary override timer (minutes remaining)
        "remaining_mins_entity": "sensor.{device_id}_remaining_mins",
        # Filter lifetime (days)
        "filter_remaining_entity": "sensor.{device_id}_filter_remaining",
        # CO2 sensor (ramses_cc integration)
        "co2_entity": "sensor.{device_id}_co2_level",
        # Transport / connection state
        "transport_state_entity": "binary_sensor.transport_state_{device_id}",
        # Bypass position
        "bypass_entity": "binary_sensor.{device_id}_bypass_position",
        # Dehumidify controls
        "dehum_mode_entity": "switch.dehumidify_{device_id}",
        "dehum_active_entity": "binary_sensor.dehumidifying_active_{device_id}",
        # CO2 control entities
        "co2_control_entity": "switch.co2_control_{device_id}",
        "co2_threshold_entity": "number.co2_threshold_{device_id}",
        "co2_activation_hysteresis_entity": (
            "number.co2_activation_hysteresis_{device_id}"
        ),
        "co2_deactivation_hysteresis_entity": (
            "number.co2_deactivation_hysteresis_{device_id}"
        ),
        "co2_active_entity": "binary_sensor.co2_active_{device_id}",
        "co2_zone_status_entity": "sensor.co2_zone_status_{device_id}",
        # Comfort temperature parameter
        "comfort_temp_entity": "number.{device_id}_param_75",
        # Temp control entities
        "temp_control_entity": "switch.temp_control_{device_id}",
        "temp_control_desired_speed_entity": (
            "select.temp_control_desired_speed_{device_id}"
        ),
        "temp_control_active_entity": "binary_sensor.temp_control_active_{device_id}",
        "temp_control_status_entity": "sensor.temp_control_status_{device_id}",
    },
}


def load_feature() -> None:
    """Load hvac_fan_card feature into the registry."""
    from custom_components.ramses_extras.extras_registry import extras_registry

    # Register device mappings (indicates card is available for HvacVentilator devices)
    extras_registry.register_device_mappings(HVAC_FAN_CARD_DEVICE_ENTITY_MAPPING)

    # Register WebSocket commands
    extras_registry.register_websocket_commands(
        "hvac_fan_card", HVAC_FAN_CARD_WEBSOCKET_COMMANDS
    )

    # Register each card configuration for feature-centric card management
    # Now passes full card config dict which includes card_id
    for card_config in HVAC_FAN_CARD_CONFIGS:
        extras_registry.register_card_config("hvac_fan_card", card_config)

    extras_registry.register_feature("hvac_fan_card")

    # Load YAML validator and import/export functions
    from .hvac_fan_card_yaml import load_validator

    load_validator()


__all__ = [
    "HVAC_FAN_CARD_SENSOR_CONFIGS",
    "HVAC_FAN_CARD_SWITCH_CONFIGS",
    "HVAC_FAN_CARD_NUMBER_CONFIGS",
    "HVAC_FAN_CARD_BOOLEAN_CONFIGS",
    "HVAC_FAN_CARD_DEVICE_ENTITY_MAPPING",
    "HVAC_FAN_CARD_WEBSOCKET_COMMANDS",
    "HVAC_FAN_CARD_CONFIGS",
    "FEATURE_DEFINITION",
    "load_feature",
]
