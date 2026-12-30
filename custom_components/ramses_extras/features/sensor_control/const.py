"""Constants for the sensor_control feature.

This module contains all constants and schemas for the sensor_control feature.
Feature-specific validation logic is in sensor_control_yaml.py.
"""

from __future__ import annotations

from typing import Any

from ...framework.helpers.config.settings import Contribution, Section, SectionGroup
from .ventilation import resolve_ventilation_fan_areas

DOMAIN = "sensor_control"

# Feature identification
FEATURE_ID = "sensor_control"

# Supported metrics for sensor control
SUPPORTED_METRICS = [
    "indoor_temperature",
    "indoor_humidity",
    "co2",
    "co2_zone_1",
    "co2_zone_2",
    "co2_zone_3",
    "outdoor_temperature",
    "outdoor_humidity",
    "indoor_abs_humidity",
    "outdoor_abs_humidity",
]

# Internal sensor mappings for supported device types
INTERNAL_SENSOR_MAPPINGS = {
    "FAN": {
        "indoor_temperature": "sensor.{device_id}_temperature",
        "indoor_humidity": "sensor.{device_id}_humidity",
        "co2": "sensor.{device_id}_co2",
        "co2_zone_1": "sensor.co2_zone_1_{device_id}",
        "co2_zone_2": "sensor.co2_zone_2_{device_id}",
        "co2_zone_3": "sensor.co2_zone_3_{device_id}",
        "outdoor_temperature": "sensor.{device_id}_outdoor_temperature",
        "outdoor_humidity": "sensor.{device_id}_outdoor_humidity",
    },
}

# Configuration keys used in YAML and internal config
SENSOR_CONTROL_SOURCES_KEY = "sources"
SENSOR_CONTROL_AREA_SENSORS_KEY = "area_sensors"
SENSOR_CONTROL_ABS_HUMIDITY_INPUTS_KEY = "abs_humidity_inputs"
SENSOR_CONTROL_AGGREGATION_KEY = "aggregation"

# Strategies for combining multiple valid source readings into a single
# effective value.  `first_valid` preserves the historical single-source
# behaviour (the primary mapping wins).
AGGREGATION_STRATEGY_FIRST_VALID = "first_valid"
AGGREGATION_STRATEGY_MAX = "max"
AGGREGATION_STRATEGY_AVG = "avg"
AGGREGATION_STRATEGY_WEIGHTED = "weighted"
AGGREGATION_STRATEGIES = (
    AGGREGATION_STRATEGY_FIRST_VALID,
    AGGREGATION_STRATEGY_MAX,
    AGGREGATION_STRATEGY_AVG,
    AGGREGATION_STRATEGY_WEIGHTED,
)
DEFAULT_AGGREGATION_STRATEGY = AGGREGATION_STRATEGY_FIRST_VALID

SENSOR_CONTROL_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}
SENSOR_CONTROL_SWITCH_CONFIGS: dict[str, dict[str, Any]] = {}
SENSOR_CONTROL_NUMBER_CONFIGS: dict[str, dict[str, Any]] = {}
SENSOR_CONTROL_BOOLEAN_CONFIGS: dict[str, dict[str, Any]] = {}

SENSOR_CONTROL_DEVICE_ENTITY_MAPPING: dict[str, dict[str, list[str]]] = {}

SENSOR_CONTROL_WEBSOCKET_COMMANDS: dict[str, str] = {
    "get_device_config": "ramses_extras/sensor_control/get_device_config",
    "set_comfort_temp_entity": ("ramses_extras/sensor_control/set_comfort_temp_entity"),
    "set_spike_ignore_outdoor": (
        "ramses_extras/sensor_control/set_spike_ignore_outdoor"
    ),
    "set_area_spike_ignore_outdoor": (
        "ramses_extras/sensor_control/set_area_spike_ignore_outdoor"
    ),
    "set_area_enabled": "ramses_extras/sensor_control/set_area_enabled",
    "set_abs_temperature_kind": (
        "ramses_extras/sensor_control/set_abs_temperature_kind"
    ),
}

SENSOR_CONTROL_CARD_CONFIGS: list[dict[str, Any]] = [
    {
        "card_id": "ramses-fan-map",
        "card_name": "FAN Map",
        "description": "Observability and test bench for FAN configuration",
        "location": "sensor_control",
        "preview": True,
        "documentation_url": "",
        "supported_device_types": ["HvacVentilator"],
        "javascript_file": "ramses-fan-map.js",
    },
]

FEATURE_DEFINITION: dict[str, Any] = {
    "feature_id": FEATURE_ID,
    "sensor_configs": SENSOR_CONTROL_SENSOR_CONFIGS,
    "switch_configs": SENSOR_CONTROL_SWITCH_CONFIGS,
    "number_configs": SENSOR_CONTROL_NUMBER_CONFIGS,
    "boolean_configs": SENSOR_CONTROL_BOOLEAN_CONFIGS,
    "device_entity_mapping": SENSOR_CONTROL_DEVICE_ENTITY_MAPPING,
    "settings_contribution": Contribution(
        groups=(SectionGroup(id="ventilation", name="Ventilation", order=20),),
        sections=(
            Section(step_id="feature_sensor_control", group="ventilation", order=10),
        ),
    ),
    "panel_settings": {
        "icon": (
            "M4 14h16v6H4zM8 17h.01M12 17h.01M12 14v-4"
            "M8.5 7a5 5 0 0 1 7 0M6 4.5a8.5 8.5 0 0 1 12 0"
        ),
    },
    "panel_contribution": {"module": "panel-contribution.js"},
    "panel_example": {
        "module": "panel-example.js",
        "order": 60,
        "requires_fan": True,
    },
    "ventilation_areas": {
        "provider": resolve_ventilation_fan_areas,
        "label": "sensor_control",
        "set_enabled_command": SENSOR_CONTROL_WEBSOCKET_COMMANDS["set_area_enabled"],
    },
    "websocket_commands": SENSOR_CONTROL_WEBSOCKET_COMMANDS,
    "card_configs": SENSOR_CONTROL_CARD_CONFIGS,
}


def load_feature() -> None:
    """Load the sensor_control feature and register its components."""
    # Import here to avoid circular imports
    from custom_components.ramses_extras.extras_registry import extras_registry

    extras_registry.register_websocket_commands(
        DOMAIN, SENSOR_CONTROL_WEBSOCKET_COMMANDS
    )

    for card_config in SENSOR_CONTROL_CARD_CONFIGS:
        extras_registry.register_card_config(DOMAIN, card_config)

    extras_registry.register_feature(DOMAIN)

    # Load YAML validator and import/export functions
    from .sensor_control_yaml import load_validator as load_sensor_validator
    from .zones_yaml import load_validator as load_zones_validator

    load_sensor_validator()
    load_zones_validator()


__all__ = [
    "DOMAIN",
    "FEATURE_DEFINITION",
    "SUPPORTED_METRICS",
    "INTERNAL_SENSOR_MAPPINGS",
    "SENSOR_CONTROL_SOURCES_KEY",
    "SENSOR_CONTROL_AREA_SENSORS_KEY",
    "SENSOR_CONTROL_ABS_HUMIDITY_INPUTS_KEY",
    "SENSOR_CONTROL_AGGREGATION_KEY",
    "AGGREGATION_STRATEGIES",
    "DEFAULT_AGGREGATION_STRATEGY",
    "AGGREGATION_STRATEGY_FIRST_VALID",
    "AGGREGATION_STRATEGY_MAX",
    "AGGREGATION_STRATEGY_AVG",
    "AGGREGATION_STRATEGY_WEIGHTED",
    "SENSOR_CONTROL_SENSOR_CONFIGS",
    "SENSOR_CONTROL_SWITCH_CONFIGS",
    "SENSOR_CONTROL_NUMBER_CONFIGS",
    "SENSOR_CONTROL_BOOLEAN_CONFIGS",
    "SENSOR_CONTROL_DEVICE_ENTITY_MAPPING",
    "SENSOR_CONTROL_WEBSOCKET_COMMANDS",
    "SENSOR_CONTROL_CARD_CONFIGS",
    "load_feature",
]
