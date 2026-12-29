"""Tests for extras_registry.py."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from custom_components.ramses_extras.const import (
    ALWAYS_ON_FEATURES,
    AVAILABLE_FEATURES,
)
from custom_components.ramses_extras.extras_registry import RamsesEntityRegistry


@pytest.fixture
def registry():
    """Return a fresh RamsesEntityRegistry instance."""
    return RamsesEntityRegistry()


def test_registry_init(registry):
    """Test registry initialization."""
    assert registry.get_all_sensor_configs() == {}
    assert registry.get_all_switch_configs() == {}
    assert registry.get_all_number_configs() == {}
    assert registry.get_all_boolean_configs() == {}
    assert registry.get_all_device_mappings() == {}
    assert registry.get_loaded_features() == []


def test_register_sensor_configs(registry):
    """Test registering sensor configurations."""
    configs = {"sensor1": {"name": "Sensor 1"}}
    registry.register_sensor_configs(configs)
    assert registry.get_all_sensor_configs() == configs


def test_register_switch_configs(registry):
    """Test registering switch configurations."""
    configs = {"switch1": {"name": "Switch 1"}}
    registry.register_switch_configs(configs)
    assert registry.get_all_switch_configs() == configs


def test_register_number_configs(registry):
    """Test registering number configurations."""
    configs = {"number1": {"name": "Number 1"}}
    registry.register_number_configs(configs)
    assert registry.get_all_number_configs() == configs


def test_register_boolean_configs(registry):
    """Test registering boolean configurations."""
    configs = {"boolean1": {"name": "Boolean 1"}}
    registry.register_boolean_configs(configs)
    assert registry.get_all_boolean_configs() == configs


def test_register_device_mappings(registry):
    """Test registering device mappings and merging."""
    mappings1 = {"32": {"sensor": ["sensor.temp1"]}}
    registry.register_device_mappings(mappings1)
    assert registry.get_all_device_mappings() == mappings1

    mappings2 = {
        "32": {"sensor": ["sensor.temp2"], "switch": ["switch.fan1"]},
        "18": {"sensor": ["sensor.hum1"]},
    }
    registry.register_device_mappings(mappings2)

    expected = {
        "32": {"sensor": ["sensor.temp1", "sensor.temp2"], "switch": ["switch.fan1"]},
        "18": {"sensor": ["sensor.hum1"]},
    }
    assert registry.get_all_device_mappings() == expected


def test_register_card_config(registry):
    """Test registering card configuration with card_id."""
    config = {"card_id": "test-card", "type": "custom:ramses-card"}
    registry.register_card_config("feature1", config)
    assert registry.get_card_config("feature1") == config
    # get_all_card_configs now returns nested dict: {feature_id: {card_id: config}}
    assert registry.get_all_card_configs() == {"feature1": {"test-card": config}}
    # get_card_configs returns just the cards dict for the feature
    assert registry.get_card_configs("feature1") == {"test-card": config}


def test_register_feature(registry):
    """Test marking a feature as registered."""
    registry.register_feature("feature1")
    assert "feature1" in registry.get_loaded_features()


def test_register_websocket_commands(registry):
    """Test registering WebSocket commands."""
    commands = {"get_data": "ramses_extras/get_data"}
    registry.register_websocket_commands("feature1", commands)
    assert registry.get_websocket_commands_for_feature("feature1") == commands
    assert registry.get_all_websocket_commands() == {"feature1": commands}
    assert registry.get_features_with_websocket_commands() == ["feature1"]


def test_clear(registry):
    """Test clearing the registry."""
    registry.register_feature("feature1")
    registry.register_sensor_configs({"s1": {}})
    registry._panel_contributions["feature1"] = {
        "feature_id": "feature1",
        "module": "panel-contribution.js",
    }
    registry._ventilation_controls["feature1"] = {"feature_id": "feature1"}
    registry._panel_settings["feature1"] = {"feature_id": "feature1"}
    registry._panel_examples["feature1"] = {"feature_id": "feature1"}
    registry.clear()
    assert registry.get_loaded_features() == []
    assert registry.get_all_sensor_configs() == {}
    assert registry.get_panel_contributions() == []
    assert registry.get_ventilation_controls() == []
    assert registry.get_panel_settings() == []
    assert registry.get_panel_examples() == []


def test_load_feature_definitions_missing_module(registry):
    """Test loading feature definitions when module is missing."""
    with patch("importlib.import_module", side_effect=ImportError):
        registry.load_feature_definitions("nonexistent", "path")
        assert "nonexistent" not in registry.get_loaded_features()


def test_load_feature_definitions_with_feature_definition_dict(registry):
    """Test loading feature definitions using FEATURE_DEFINITION dict."""
    mock_module = MagicMock()
    websocket_commands = {"cmd1": "type1"}
    mock_module.FEATURE_DEFINITION = {
        "sensor_configs": {"s1": {"name": "S1"}},
        "switch_configs": {"sw1": {"name": "SW1"}},
        "number_configs": {"n1": {"name": "N1"}},
        "boolean_configs": {"b1": {"name": "B1"}},
        "device_entity_mapping": {"32": {"sensor": ["s1"]}},
        "card_configs": [{"card_id": "card1", "type": "card1"}],
        "panel_contribution": {"module": "panel-contribution.js"},
        "panel_settings": {
            "icon": "M0 0h1v1H0z",
            "needs_change": True,
        },
        "ventilation_control": {
            "label": "Test control",
            "boost_label": "Test boost",
            "switch_template": "switch.test_{slug}",
            "active_template": "binary_sensor.test_active_{slug}",
        },
        "websocket_commands": websocket_commands,
    }

    with patch("importlib.import_module", return_value=mock_module):
        registry.load_feature_definitions("test_feature", "path")

    assert "test_feature" in registry.get_loaded_features()
    assert "s1" in registry.get_all_sensor_configs()
    assert "sw1" in registry.get_all_switch_configs()
    assert "n1" in registry.get_all_number_configs()
    assert "b1" in registry.get_all_boolean_configs()
    assert registry.get_all_device_mappings()["32"]["sensor"] == ["s1"]
    # Card config is now stored by card_id
    result = registry.get_card_config("test_feature")
    assert result == {"card_id": "card1", "type": "card1"}
    assert (
        registry.get_websocket_commands_for_feature("test_feature")
        == websocket_commands
    )
    assert registry.get_panel_contributions() == [
        {"feature_id": "test_feature", "module": "panel-contribution.js"}
    ]
    assert registry.get_panel_settings() == [
        {
            "feature_id": "test_feature",
            "icon": "M0 0h1v1H0z",
            "needs_change": True,
        }
    ]
    assert registry.get_ventilation_controls() == [
        {
            "feature_id": "test_feature",
            "label": "Test control",
            "boost_label": "Test boost",
            "switch_template": "switch.test_{slug}",
            "active_template": "binary_sensor.test_active_{slug}",
        }
    ]


def test_load_feature_definitions_invalid_panel_contribution(registry):
    """Test an unsafe panel contribution module is not registered."""
    mock_module = MagicMock()
    mock_module.FEATURE_DEFINITION = {
        "panel_contribution": {"module": "../panel-contribution.js"}
    }

    with patch("importlib.import_module", return_value=mock_module):
        registry.load_feature_definitions("test_feature", "path")

    assert registry.get_panel_contributions() == []


def test_load_feature_definitions_invalid_ventilation_control(registry):
    """An incomplete ventilation control declaration is not registered."""
    mock_module = MagicMock()
    mock_module.FEATURE_DEFINITION = {"ventilation_control": {"label": "Test control"}}

    with patch("importlib.import_module", return_value=mock_module):
        registry.load_feature_definitions("test_feature", "path")

    assert registry.get_ventilation_controls() == []


def test_load_panel_settings_metadata_without_loading_feature(registry):
    """Panel presentation metadata is available for disabled features too."""
    registry.load_panel_settings_metadata(["humidity_control"])

    assert registry.get_panel_settings() == [
        {
            "feature_id": "humidity_control",
            "icon": "M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z",
        }
    ]
    (example,) = registry.get_panel_examples()
    assert example["feature_id"] == "humidity_control"
    assert example["module"] == "panel-example.js"
    assert example["order"] == 30
    assert example["requires_fan"] is True
    assert example["ventilation_control"]["label"] == "Dehumidify"
    assert "humidity_control" not in registry.get_loaded_features()
    assert registry.get_all_switch_configs() == {}


def test_panel_example_metadata_is_loaded_for_an_enabled_feature(registry):
    """Enabled-feature loading must not hide its presentation-only example."""
    registry.load_feature_definitions("heating_control", "unused")
    registry.load_panel_settings_metadata(["heating_control"])

    assert registry.get_panel_settings()[0]["feature_id"] == "heating_control"
    assert registry.get_panel_examples()[0]["feature_id"] == "heating_control"


def test_every_switchable_feature_has_a_deployed_panel_example(registry):
    """Feature example manifests point at files in their own folders."""
    registry.load_panel_settings_metadata(list(AVAILABLE_FEATURES))
    examples = registry.get_panel_examples()

    expected = set(AVAILABLE_FEATURES) - set(ALWAYS_ON_FEATURES)
    assert {example["feature_id"] for example in examples} == expected
    for example in examples:
        feature_id = example["feature_id"]
        path = (
            Path("custom_components/ramses_extras/features")
            / feature_id
            / "www"
            / feature_id
            / example["module"]
        )
        assert path.is_file(), f"{feature_id}: {path}"


def test_load_panel_settings_metadata_rejects_an_unsafe_example(registry):
    """An unsafe example module path is not registered."""
    mock_module = MagicMock()
    mock_module.FEATURE_DEFINITION = {
        "panel_example": {"module": "../panel-example.js"}
    }

    with patch("importlib.import_module", return_value=mock_module):
        registry.load_panel_settings_metadata(["test_feature"])

    assert registry.get_panel_examples() == []


def test_load_feature_definitions_legacy_attributes(registry):
    """Test legacy per-attribute fallbacks are ignored.

    The registry now requires FEATURE_DEFINITION as the single source of truth.
    """
    mock_module = MagicMock()
    mock_module.FEATURE_DEFINITION = None
    mock_module.TEST_FEATURE_SENSOR_CONFIGS = {"s1": {"name": "S1"}}
    mock_module.TEST_FEATURE_SWITCH_CONFIGS = {"sw1": {"name": "SW1"}}
    mock_module.TEST_FEATURE_NUMBER_CONFIGS = {"n1": {"name": "N1"}}
    mock_module.TEST_FEATURE_BOOLEAN_CONFIGS = {"b1": {"name": "B1"}}
    mock_module.TEST_FEATURE_DEVICE_ENTITY_MAPPING = {"32": {"sensor": ["s1"]}}
    mock_module.TEST_FEATURE_CARD_CONFIG = {"type": "card1"}
    mock_module.TEST_FEATURE_WEBSOCKET_COMMANDS = {"cmd1": "type1"}

    with patch("importlib.import_module", return_value=mock_module):
        registry.load_feature_definitions("test_feature", "path")

    assert "test_feature" not in registry.get_loaded_features()
    assert registry.get_all_sensor_configs() == {}
    assert registry.get_all_switch_configs() == {}
    assert registry.get_all_number_configs() == {}
    assert registry.get_all_boolean_configs() == {}
    assert registry.get_all_device_mappings() == {}
    assert registry.get_card_config("test_feature") is None
    assert registry.get_websocket_commands_for_feature("test_feature") == {}


def test_load_feature_definitions_exception(registry):
    """Test loading feature definitions handles generic exceptions."""
    with patch("importlib.import_module", side_effect=Exception("Generic error")):
        registry.load_feature_definitions("test_feature", "path")
        assert "test_feature" not in registry.get_loaded_features()


def test_clear_all(registry):
    """Test clear_all method."""
    registry.register_feature("f1")
    registry.register_sensor_configs({"s1": {}})
    registry.clear_all()
    assert registry.get_loaded_features() == []
    assert registry.get_all_sensor_configs() == {}
