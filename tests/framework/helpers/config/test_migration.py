from copy import deepcopy

import pytest

from custom_components.ramses_extras.framework.helpers.config.migration import (
    get_migrated_feature_section,
    migrate_enabled_features,
    migrate_feature_section,
    migrate_heating_options,
    migrate_remote_binding_section,
    migrate_sensor_control_section,
    migrate_to_canonical_config,
    migrate_zones_section,
)
from custom_components.ramses_extras.framework.helpers.config.model import (
    CONFIG_DEVICES_KEY,
    CONFIG_FANS_KEY,
    SENSOR_CONTROL_AREA_SENSORS_KEY,
    SENSOR_CONTROL_SOURCES_KEY,
)
from custom_components.ramses_extras.framework.helpers.config.validation import (
    FEATURE_REMOTE_BINDING,
    FEATURE_SENSOR_CONTROL,
    FEATURE_ZONES,
)

ALWAYS = {"default": True, "ramses_rf_ui": True}


@pytest.mark.parametrize(
    ("data", "options", "expected"),
    [
        # From before: the page was a feature. The heating was in it, so it is
        # only on for who had turned on the page.
        (
            {"default": True, "ramses_rf_ui": False, "hello_world": True},
            {},
            {**ALWAYS, "heating_control": False, "hello_world": True},
        ),
        (
            {"default": True, "hello_world": True},
            {},
            {**ALWAYS, "heating_control": False, "hello_world": True},
        ),
        ({"ramses_rf_ui": True}, {}, {**ALWAYS, "heating_control": True}),
        (["ramses_rf_ui"], {}, {**ALWAYS, "heating_control": True}),
        (
            {},
            {"ramses_extras": {"enabled_features": {"ramses_rf_ui": True}}},
            {**ALWAYS, "heating_control": True},
        ),
        # What the user chose stays.
        (
            {"ramses_rf_ui": False, "heating_control": True},
            {},
            {**ALWAYS, "heating_control": True},
        ),
        (
            {"default": True, "heating_control": False},
            {},
            {**ALWAYS, "heating_control": False},
        ),
        # Nothing to change.
        ({**ALWAYS, "heating_control": False}, {}, None),
        ({**ALWAYS, "heating_control": True, "hello_world": False}, {}, None),
        # Where else the features can be, and what they can look like.
        (
            {},
            {"ramses_extras": {"enabled_features": {"hello_world": True}}},
            {**ALWAYS, "heating_control": False, "hello_world": True},
        ),
        (
            {},
            {"enabled_features": {"hello_world": True}},
            {**ALWAYS, "heating_control": False, "hello_world": True},
        ),
        (
            ["hello_world"],
            {},
            {**ALWAYS, "heating_control": False, "hello_world": True},
        ),
        ("invalid", {}, {**ALWAYS, "heating_control": False}),
        ({}, {}, {**ALWAYS, "heating_control": False}),
    ],
)
def test_migrate_enabled_features(
    data: object, options: dict[str, object], expected: dict[str, bool] | None
) -> None:
    stored = deepcopy(data)
    result = migrate_enabled_features({"enabled_features": data}, options)

    assert result == expected
    assert data == stored
    # Once is enough.
    if result is not None:
        assert migrate_enabled_features({"enabled_features": result}, options) is None


OLD = {"default": True, "ramses_rf_ui": True}
NO_CARD = {"ramses_rf_ui_card": False}


@pytest.mark.parametrize(
    ("features", "options", "dashboard"),
    [
        # From before: that switch was for the card and the dashboard.
        (OLD, NO_CARD, False),
        ({"default": True, "ramses_rf_ui": False}, NO_CARD, False),
        (["ramses_rf_ui"], NO_CARD, False),
        ({}, {**NO_CARD, "ramses_extras": {"enabled_features": OLD}}, False),
        ({}, NO_CARD, False),
        # It was on.
        (OLD, {}, None),
        (OLD, {"ramses_rf_ui_card": True}, None),
        # The dashboard was chosen by itself.
        (OLD, {**NO_CARD, "heating_control_dashboard": True}, None),
        (OLD, {**NO_CARD, "heating_control_dashboard": False}, None),
        # After the update only the card was turned off: the settings save
        # what is changed, so the dashboard is not in the options.
        ({**ALWAYS, "heating_control": True}, NO_CARD, None),
        ({**ALWAYS, "heating_control": False}, NO_CARD, None),
        (
            {},
            {
                **NO_CARD,
                "ramses_extras": {"enabled_features": {"heating_control": True}},
            },
            None,
        ),
    ],
)
def test_migrate_heating_options(
    features: object, options: dict[str, object], dashboard: bool | None
) -> None:
    stored = deepcopy(options)

    result = migrate_heating_options({"enabled_features": features}, options)

    assert options == stored
    if dashboard is None:
        assert result is None
    else:
        # The rest of the options stays.
        assert result == {**options, "heating_control_dashboard": dashboard}


def test_migrate_sensor_control_section_legacy_shape() -> None:
    section = {
        SENSOR_CONTROL_SOURCES_KEY: {
            "32_153289": {"indoor_temperature": {"kind": "internal"}}
        },
        SENSOR_CONTROL_AREA_SENSORS_KEY: {"32_153289": [{"zone_id": "bathroom"}]},
    }

    result = migrate_sensor_control_section(section)

    assert result == {
        CONFIG_DEVICES_KEY: {
            "32:153289": {
                SENSOR_CONTROL_SOURCES_KEY: {
                    "indoor_temperature": {"kind": "internal"}
                },
                SENSOR_CONTROL_AREA_SENSORS_KEY: [{"zone_id": "bathroom"}],
            }
        }
    }


def test_migrate_remote_binding_section_from_bindings_list() -> None:
    section = {
        "bindings": [
            {
                "fan_id": "32_153289",
                "remote_id": "37_169161",
                "role": "primary",
                "enabled": True,
            }
        ]
    }

    result = migrate_remote_binding_section(section)

    assert result == {
        CONFIG_FANS_KEY: {
            "32:153289": {
                "REMs": [
                    {
                        "rem_id": "37:169161",
                        "role": "primary",
                        "enabled": True,
                    }
                ]
            }
        }
    }


def test_migrate_zones_section_normalizes_fan_keys() -> None:
    section = {"fans": {"32_153289": [{"zone_id": "bathroom"}]}}

    result = migrate_zones_section(section)

    assert result == {CONFIG_FANS_KEY: {"32:153289": [{"zone_id": "bathroom"}]}}


def test_migrate_to_canonical_config_collects_feature_sections() -> None:
    raw_config = {
        FEATURE_SENSOR_CONTROL: {
            SENSOR_CONTROL_SOURCES_KEY: {
                "32_153289": {"indoor_temperature": {"kind": "internal"}}
            }
        },
        FEATURE_REMOTE_BINDING: {
            "bindings": [
                {
                    "fan_id": "32_153289",
                    "remote_id": "37_169161",
                    "role": "primary",
                }
            ]
        },
        FEATURE_ZONES: {"fans": {"32_153289": [{"zone_id": "bathroom"}]}},
    }

    result = migrate_to_canonical_config(raw_config)

    features = result["ramses_extras"]["features"]
    assert set(features) == {
        FEATURE_SENSOR_CONTROL,
        FEATURE_REMOTE_BINDING,
        FEATURE_ZONES,
    }
    assert features[FEATURE_SENSOR_CONTROL][CONFIG_DEVICES_KEY]["32:153289"]
    assert features[FEATURE_REMOTE_BINDING][CONFIG_FANS_KEY]["32:153289"]["REMs"]
    assert features[FEATURE_ZONES][CONFIG_FANS_KEY]["32:153289"] == [
        {"zone_id": "bathroom"}
    ]


def test_get_migrated_feature_section_reads_root_features() -> None:
    raw_config = {
        "ramses_extras": {
            "features": {
                FEATURE_ZONES: {"fans": {"32_153289": [{"zone_id": "bathroom"}]}}
            }
        }
    }

    result = get_migrated_feature_section(raw_config, FEATURE_ZONES)

    assert result == {CONFIG_FANS_KEY: {"32:153289": [{"zone_id": "bathroom"}]}}


def test_migrate_sensor_control_section_with_devices() -> None:
    """Test migration when devices key already exists."""
    section = {
        CONFIG_DEVICES_KEY: {"32_153289": {"indoor_temperature": {"kind": "internal"}}}
    }

    result = migrate_sensor_control_section(section)

    assert result == {
        CONFIG_DEVICES_KEY: {"32:153289": {"indoor_temperature": {"kind": "internal"}}}
    }


def test_migrate_sensor_control_section_non_dict_device() -> None:
    """Test migration when device section is not a dict."""
    section = {CONFIG_DEVICES_KEY: {"32_153289": "not a dict"}}

    result = migrate_sensor_control_section(section)

    # Should skip non-dict devices
    assert result == {CONFIG_DEVICES_KEY: {}}


def test_migrate_sensor_control_section_non_dict_config_group() -> None:
    """Test migration when config group is not a dict."""
    section = {SENSOR_CONTROL_SOURCES_KEY: "not a dict"}

    result = migrate_sensor_control_section(section)

    assert result == {CONFIG_DEVICES_KEY: {}}


def test_migrate_remote_binding_section_with_fans_key() -> None:
    """Test migration when fans key exists."""
    section = {
        CONFIG_FANS_KEY: {
            "32_153289": {"REMs": [{"rem_id": "37_169161", "role": "primary"}]}
        }
    }

    result = migrate_remote_binding_section(section)

    assert result == {
        CONFIG_FANS_KEY: {
            "32:153289": {"REMs": [{"rem_id": "37:169161", "role": "primary"}]}
        }
    }


def test_migrate_remote_binding_section_non_dict_fan_section() -> None:
    """Test migration when fan section is not a dict."""
    section = {CONFIG_FANS_KEY: {"32_153289": "not a dict"}}

    result = migrate_remote_binding_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_remote_binding_section_non_list_bindings() -> None:
    """Test migration when bindings is not a list."""
    section = {"bindings": "not a list"}

    result = migrate_remote_binding_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_remote_binding_section_non_dict_binding() -> None:
    """Test migration when binding is not a dict."""
    section = {"bindings": ["not a dict"]}

    result = migrate_remote_binding_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_remote_binding_section_missing_fan_id() -> None:
    """Test migration when fan_id is missing."""
    section = {"bindings": [{"rem_id": "37_169161", "role": "primary"}]}

    result = migrate_remote_binding_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_remote_binding_section_missing_rem_id() -> None:
    """Test migration when rem_id is missing."""
    section = {"bindings": [{"fan_id": "32_153289", "role": "primary"}]}

    result = migrate_remote_binding_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_remote_binding_section_with_remote_id_key() -> None:
    """Test migration when remote_id key is used."""
    section = {
        "bindings": [
            {
                "fan_id": "32_153289",
                "remote_id": "37_169161",
                "role": "primary",
            }
        ]
    }

    result = migrate_remote_binding_section(section)

    assert result == {
        CONFIG_FANS_KEY: {
            "32:153289": {"REMs": [{"rem_id": "37:169161", "role": "primary"}]}
        }
    }


def test_migrate_zones_section_with_legacy_zones() -> None:
    """Test migration with legacy zones list."""
    section = {"zones": [{"zone_id": "bathroom", "fan_id": "32_153289"}]}

    result = migrate_zones_section(section)

    assert result == {
        CONFIG_FANS_KEY: {"32:153289": [{"zone_id": "bathroom", "fan_id": "32_153289"}]}
    }


def test_migrate_zones_section_non_list_zones() -> None:
    """Test migration when zones is not a list."""
    section = {"zones": "not a list"}

    result = migrate_zones_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_zones_section_non_dict_zone() -> None:
    """Test migration when zone is not a dict."""
    section = {"zones": ["not a dict"]}

    result = migrate_zones_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_zones_section_missing_fan_id() -> None:
    """Test migration when fan_id is missing."""
    section = {"zones": [{"zone_id": "bathroom"}]}

    result = migrate_zones_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_zones_section_with_fallback_fan_id() -> None:
    """Test migration with fallback fan_id."""
    section = {"zones": [{"zone_id": "bathroom"}], "fan_id": "32_153289"}

    result = migrate_zones_section(section)

    assert result == {CONFIG_FANS_KEY: {"32:153289": [{"zone_id": "bathroom"}]}}


def test_migrate_zones_section_non_list_zones_in_fan_group() -> None:
    """Test migration when zones in fan group is not a list."""
    section = {CONFIG_FANS_KEY: {"32_153289": "not a list"}}

    result = migrate_zones_section(section)

    assert result == {CONFIG_FANS_KEY: {}}


def test_migrate_feature_section_unknown_feature() -> None:
    """Test migration for unknown feature."""
    section = {"some_key": "some_value"}

    result = migrate_feature_section("unknown_feature", section)

    assert result == {"some_key": "some_value"}


def test_migrate_to_canonical_config_with_debug_levels() -> None:
    """Test migration with debug levels."""
    raw_config = {"log_level": "debug", "ramses_log_level": "info"}

    result = migrate_to_canonical_config(raw_config)

    framework = result["ramses_extras"].get("framework", {})
    assert "debug_levels" in framework


def test_migrate_to_canonical_config_with_debugger_options() -> None:
    """Test migration with debugger options."""
    raw_config = {"ramses_debugger_enabled": "true", "ramses_debugger_port": 1234}

    result = migrate_to_canonical_config(raw_config)

    # Just verify it doesn't crash
    assert result is not None


def test_migrate_to_canonical_config_with_enabled_features() -> None:
    """Test migration with enabled features."""
    raw_config = {"enabled_features": {"sensor_control": {"enabled": True}}}

    result = migrate_to_canonical_config(raw_config)

    assert "enabled_features" in result["ramses_extras"]


def test_migrate_to_canonical_config_with_device_feature_matrix() -> None:
    """Test migration with device feature matrix."""
    raw_config = {"device_feature_matrix": {"32:153289": {"sensor_control": True}}}

    result = migrate_to_canonical_config(raw_config)

    assert "device_feature_matrix" in result["ramses_extras"]


def test_migrate_to_canonical_config_ramses_extras_framework() -> None:
    """Test migration with ramses_extras framework section."""
    raw_config = {
        "ramses_extras": {"framework": {"debug_levels": {"ramses_cc": "debug"}}}
    }

    result = migrate_to_canonical_config(raw_config)

    framework = result["ramses_extras"]["framework"]
    assert "debug_levels" in framework


class TestMigrateIndoorSpikeToHumidityControl:
    """One-way migration of spike keys: sensor_control sources.indoor_humidity
    -> humidity_control per-device section (issue 365)."""

    def _legacy_sc_sources(self) -> dict:
        """Legacy loose shape: sensor_control["sources"][dev]["indoor_humidity"]."""
        return {
            "indoor_humidity": {
                "kind": "internal",
                "spike_enabled": True,
                "spike_rise_percent": 15.0,
                "spike_window_minutes": 3,
                "spike_ignore_outdoor": True,
            }
        }

    def test_moves_spike_keys_from_legacy_loose_sections(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_indoor_spike_to_humidity_control,
        )

        options = {
            "sensor_control": {"sources": {"32_153289": self._legacy_sc_sources()}},
        }
        new_options, changed = migrate_indoor_spike_to_humidity_control(options)

        assert changed is True
        hum = new_options["humidity_control"]["32_153289"]
        assert hum["spike_enabled"] is True
        assert hum["spike_rise_percent"] == 15.0
        assert hum["spike_window_minutes"] == 3
        assert hum["spike_ignore_outdoor"] is True
        # old location emptied, non-spike keys preserved
        indoor = new_options["sensor_control"]["sources"]["32_153289"][
            "indoor_humidity"
        ]
        assert indoor == {"kind": "internal"}
        # input not mutated
        assert (
            options["sensor_control"]["sources"]["32_153289"]["indoor_humidity"][
                "spike_enabled"
            ]
            is True
        )

    def test_moves_from_canonical_devices_shape(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_indoor_spike_to_humidity_control,
        )

        options = {
            "ramses_extras": {
                "features": {
                    "sensor_control": {
                        "devices": {
                            "32:153289": {
                                "sources": {
                                    "indoor_humidity": {
                                        "spike_enabled": True,
                                        "spike_rise_percent": 20.0,
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        new_options, changed = migrate_indoor_spike_to_humidity_control(options)

        assert changed is True
        canonical_hum = new_options["ramses_extras"]["features"]["humidity_control"]
        dev = canonical_hum.get("32_153289") or canonical_hum.get("32:153289")
        assert dev is not None
        assert dev["spike_enabled"] is True
        assert dev["spike_rise_percent"] == 20.0

    def test_writes_both_humidity_stores(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_indoor_spike_to_humidity_control,
        )

        options = {
            "sensor_control": {"sources": {"32_153289": self._legacy_sc_sources()}}
        }
        new_options, changed = migrate_indoor_spike_to_humidity_control(options)

        assert "32_153289" in new_options["humidity_control"]
        canonical = new_options["ramses_extras"]["features"]["humidity_control"]
        assert "32_153289" in canonical

    def test_noop_when_no_spike_keys(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_indoor_spike_to_humidity_control,
        )

        options = {"sensor_control": {"sources": {"32_153289": {}}}}
        new_options, changed = migrate_indoor_spike_to_humidity_control(options)
        assert changed is False
        assert new_options == options

    def test_noop_when_already_migrated(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_indoor_spike_to_humidity_control,
        )

        options = {
            "sensor_control": {"sources": {"32_153289": self._legacy_sc_sources()}}
        }
        once, _ = migrate_indoor_spike_to_humidity_control(options)
        twice, changed = migrate_indoor_spike_to_humidity_control(once)
        assert changed is False
        assert twice == once

    def test_preserves_existing_humidity_settings(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_indoor_spike_to_humidity_control,
        )

        options = {
            "sensor_control": {"sources": {"32_153289": self._legacy_sc_sources()}},
            "humidity_control": {
                "32_153289": {"overrun_minutes": 30, "overrun_speed": "low"}
            },
        }
        new_options, changed = migrate_indoor_spike_to_humidity_control(options)
        hum = new_options["humidity_control"]["32_153289"]
        assert hum["overrun_minutes"] == 30
        assert hum["overrun_speed"] == "low"
        assert hum["spike_enabled"] is True


class TestMigrateCo2TempSettingsToPerDevice:
    """Global co2/temp settings move into per-fan subsections, globals removed."""

    def _options_with_globals(self) -> dict:
        return {
            "device_feature_matrix": {
                "32:150000": {"co2_control": True},
                "37:169161": {"default": True},
            },
            "co2_control": {
                "high_threshold": 1300,
                "default_threshold": 850,
                "priority_over_humidity": False,
            },
            "temp_control": {"comfort_delta_activate": 1.5, "min_outdoor_temp": 8.0},
        }

    def test_copies_to_matrix_fans_and_removes_globals(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_co2_temp_settings_to_per_device,
        )

        options = self._options_with_globals()
        new_options, changed = migrate_co2_temp_settings_to_per_device(options)

        assert changed is True
        # fan got the values in both stores
        for store in (
            new_options["co2_control"],
            new_options["ramses_extras"]["features"]["co2_control"],
        ):
            dev = store["32_150000"]
            assert dev["high_threshold"] == 1300
            assert dev["default_threshold"] == 850
            assert dev["priority_over_humidity"] is False
            # globals removed
            assert "high_threshold" not in store
            assert "default_threshold" not in store
        # temp too
        dev_temp = new_options["temp_control"]["32_150000"]
        assert dev_temp["comfort_delta_activate"] == 1.5
        assert dev_temp["min_outdoor_temp"] == 8.0
        assert "comfort_delta_activate" not in new_options["temp_control"]
        # REM device not treated as a fan
        assert "37_169161" not in new_options["co2_control"]
        # input not mutated
        assert "high_threshold" in options["co2_control"]

    def test_noop_without_globals(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_co2_temp_settings_to_per_device,
        )

        options = {"co2_control": {"32_150000": {"high_threshold": 1100}}}
        new_options, changed = migrate_co2_temp_settings_to_per_device(options)
        assert changed is False
        assert new_options == options

    def test_noop_without_fans(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_co2_temp_settings_to_per_device,
        )

        options = {"co2_control": {"high_threshold": 1300}}
        new_options, changed = migrate_co2_temp_settings_to_per_device(options)
        assert changed is False
        # globals preserved when there is nowhere to copy to
        assert new_options["co2_control"]["high_threshold"] == 1300

    def test_explicit_device_values_win(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_co2_temp_settings_to_per_device,
        )

        options = self._options_with_globals()
        options["co2_control"]["32_150000"] = {"default_threshold": 999}
        new_options, changed = migrate_co2_temp_settings_to_per_device(options)
        dev = new_options["co2_control"]["32_150000"]
        assert dev["default_threshold"] == 999  # explicit wins
        assert dev["high_threshold"] == 1300  # global copied in

    def test_canonical_only_store(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_co2_temp_settings_to_per_device,
        )

        options = {
            "device_feature_matrix": {"32:150000": {"co2_control": True}},
            "ramses_extras": {"features": {"co2_control": {"high_threshold": 1400}}},
        }
        new_options, changed = migrate_co2_temp_settings_to_per_device(options)
        assert changed is True
        canon = new_options["ramses_extras"]["features"]["co2_control"]
        assert canon["32_150000"]["high_threshold"] == 1400
        assert "high_threshold" not in canon
        # legacy store got the copy too (dual-write pattern)
        assert new_options["co2_control"]["32_150000"]["high_threshold"] == 1400

    def test_idempotent(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            migrate_co2_temp_settings_to_per_device,
        )

        options = self._options_with_globals()
        once, _ = migrate_co2_temp_settings_to_per_device(options)
        twice, changed = migrate_co2_temp_settings_to_per_device(once)
        assert changed is False
        assert twice == once


class TestGetPerDeviceSettings:
    def test_per_device_wins(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            get_per_device_settings,
        )

        merged = {"co2_control": {"32_150000": {"high_threshold": 1100}}}
        result = get_per_device_settings(merged, "co2_control", "32:150000")
        assert result == {"high_threshold": 1100}

    def test_global_fallback(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            get_per_device_settings,
        )

        merged = {"co2_control": {"high_threshold": 1100, "default_threshold": 800}}
        result = get_per_device_settings(merged, "co2_control", "32:150000")
        assert result["high_threshold"] == 1100

    def test_empty_when_nothing(self):
        from custom_components.ramses_extras.framework.helpers.config.migration import (
            get_per_device_settings,
        )

        assert get_per_device_settings({}, "co2_control", "32:150000") == {}
