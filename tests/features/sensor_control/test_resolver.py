"""Tests for SensorControlResolver in features/sensor_control/resolver.py."""

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.ramses_extras.features.sensor_control.const import (
    INTERNAL_SENSOR_MAPPINGS,
    SUPPORTED_METRICS,
)
from custom_components.ramses_extras.features.sensor_control.resolver import (
    SensorControlResolver,
)


class TestSensorControlResolver:
    """Test cases for SensorControlResolver."""

    def setup_method(self):
        """Set up test fixtures."""
        self.hass = MagicMock(spec=HomeAssistant)
        self.hass.config_entries = MagicMock()
        self.hass.config_entries.async_entries = MagicMock(return_value=[])
        self.hass.data = {}
        self.hass.bus = MagicMock()
        self.hass.config = MagicMock()
        self.hass.states = MagicMock()
        self.hass.states.get = MagicMock(return_value=None)
        self.entity_registry = MagicMock()
        self.entity_registry.async_get = MagicMock(return_value=None)
        self._entity_registry_patcher = patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.er.async_get",
            return_value=self.entity_registry,
        )
        self._entity_registry_patcher.start()
        self.resolver = SensorControlResolver(self.hass)
        self.device_id = "01:145:08"
        self.device_key = "01_145_08"
        self.device_type = "FAN"

    def teardown_method(self):
        """Clean up patchers."""
        self._entity_registry_patcher.stop()

    def test_init(self):
        """Test initialization of SensorControlResolver."""
        assert self.resolver.hass == self.hass
        assert hasattr(self.resolver, "_logger")

    @pytest.mark.asyncio
    async def test_resolve_entity_mappings_no_config(self):
        """Test resolving entity mappings when no sensor control config exists."""
        # Mock no config entry
        self.hass.data = {}

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert "mappings" in result
        assert "sources" in result
        assert "raw_internal" in result
        assert "abs_humidity_inputs" in result
        assert "area_sensors" in result
        assert result["abs_humidity_inputs"] == {}
        assert result["area_sensors"] == []

    @pytest.mark.asyncio
    async def test_resolve_entity_mappings_with_config(self):
        """Test resolving entity mappings with sensor control config."""
        # Mock config entry with sensor control config
        config_entry = MagicMock()
        config_entry.options = {
            "sensor_control": {
                "sources": {
                    self.device_key: {
                        "indoor_temperature": {
                            "kind": "external_entity",
                            "entity_id": "sensor.room_temp",
                        }
                    }
                },
                "abs_humidity_inputs": {
                    self.device_key: {
                        "indoor_abs_humidity": {
                            "temperature": {"kind": "internal"},
                            "humidity": {
                                "kind": "external",
                                "entity_id": "sensor.room_humidity",
                            },
                        }
                    }
                },
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}

        # Mock entity existence check
        self.resolver._entity_exists = MagicMock(return_value=True)

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert "mappings" in result
        assert "sources" in result
        assert result["abs_humidity_inputs"] == {
            "indoor_abs_humidity": {
                "temperature": {"kind": "internal"},
                "humidity": {"kind": "external", "entity_id": "sensor.room_humidity"},
            }
        }
        assert result["area_sensors"] == []

    @pytest.mark.asyncio
    async def test_resolve_entity_mappings_with_canonical_config(self):
        """Test resolving entity mappings with canonical device-based config."""
        config_entry = MagicMock()
        config_entry.options = {
            "sensor_control": {
                "devices": {
                    self.device_id: {
                        "sources": {
                            "indoor_temperature": {
                                "kind": "external_entity",
                                "entity_id": "sensor.room_temp",
                            }
                        },
                        "abs_humidity_inputs": {
                            "indoor_abs_humidity": {
                                "temperature": {"kind": "internal"},
                                "humidity": {
                                    "kind": "external",
                                    "entity_id": "sensor.room_humidity",
                                },
                            }
                        },
                        "area_sensors": [
                            {
                                "source_id": "bathroom",
                                "temperature_entity": "sensor.bath_temp",
                                "humidity_entity": "sensor.bath_humidity",
                                "zone_id": "bathroom",
                            }
                        ],
                    }
                }
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}
        self.resolver._entity_exists = MagicMock(return_value=True)

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert (
            result["sources"]["indoor_temperature"]["entity_id"] == "sensor.room_temp"
        )
        assert result["abs_humidity_inputs"] == {
            "indoor_abs_humidity": {
                "temperature": {"kind": "internal"},
                "humidity": {"kind": "external", "entity_id": "sensor.room_humidity"},
            }
        }
        assert len(result["area_sensors"]) == 1
        assert result["area_sensors"][0]["zone_id"] == "bathroom"

    @pytest.mark.asyncio
    async def test_resolve_entity_mappings_with_canonical_root_model(self):
        """Test resolving entity mappings when config is stored under
        ramses_extras.features.
        """
        config_entry = MagicMock()
        config_entry.options = {
            "ramses_extras": {
                "schema_version": 1,
                "features": {
                    "sensor_control": {
                        "devices": {
                            self.device_id: {
                                "sources": {
                                    "indoor_temperature": {
                                        "kind": "external_entity",
                                        "entity_id": "sensor.root_room_temp",
                                    }
                                }
                            }
                        }
                    }
                },
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}
        self.resolver._entity_exists = MagicMock(return_value=True)

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert result["sources"]["indoor_temperature"]["entity_id"] == (
            "sensor.root_room_temp"
        )

    @pytest.mark.asyncio
    async def test_resolve_entity_mappings_absolute_humidity_derived(self):
        """Test resolving absolute humidity metrics when
        derived inputs are configured."""
        config_entry = MagicMock()
        config_entry.options = {
            "sensor_control": {
                "abs_humidity_inputs": {
                    self.device_key: {
                        "indoor_abs_humidity": {
                            "temperature": {"kind": "internal"},
                            "humidity": {
                                "kind": "external",
                                "entity_id": "sensor.room_humidity",
                            },
                        }
                    }
                }
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        # Absolute humidity should be marked as derived
        assert result["mappings"]["indoor_abs_humidity"] is None
        assert result["sources"]["indoor_abs_humidity"]["kind"] == "derived"
        assert result["sources"]["indoor_abs_humidity"]["valid"] is True

        # Outdoor should be internal (no config)
        assert result["mappings"]["outdoor_abs_humidity"] is None
        assert result["sources"]["outdoor_abs_humidity"]["kind"] == "internal"

    @pytest.mark.asyncio
    async def test_resolve_entity_mappings_exposes_comfort_temp_entity(self):
        """comfort_temp_entity at device level is exposed in mappings."""
        config_entry = MagicMock()
        config_entry.options = {
            "sensor_control": {
                "devices": {
                    self.device_id: {
                        "sources": {},
                        "comfort_temp_entity": "input_number.my_comfort",
                    }
                }
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert result["mappings"]["comfort_temp_entity"] == "input_number.my_comfort"

    @pytest.mark.asyncio
    async def test_resolve_entity_mappings_no_comfort_temp_entity(self):
        """No comfort_temp_entity in config → not in mappings."""
        config_entry = MagicMock()
        config_entry.options = {
            "sensor_control": {
                "devices": {
                    self.device_id: {
                        "sources": {},
                    }
                }
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert "comfort_temp_entity" not in result["mappings"]

    @pytest.mark.asyncio
    async def test_resolve_entity_mappings_with_area_sensors(self):
        """Test resolver returns validated area sensor summaries."""
        config_entry = MagicMock()
        config_entry.options = {
            "sensor_control": {
                "area_sensors": {
                    self.device_key: [
                        {
                            "area_id": "bathroom",
                            "label": "Bathroom",
                            "temperature_entity": "sensor.bath_temp",
                            "humidity_entity": "sensor.bath_humidity",
                            "area_co2_enabled": True,
                            "co2_entity": "sensor.bath_co2",
                            "co2_threshold": 900,
                            "spike_rise_percent": 15.0,
                            "spike_window_minutes": 3,
                            "spike_ignore_outdoor": True,
                            "check_interval_minutes": 1,
                            "enabled": True,
                            "zone_id": "zone_1",
                        },
                        {
                            "area_id": "broken",
                            "label": "Broken",
                            "temperature_entity": "sensor.missing_temp",
                            "humidity_entity": "sensor.missing_humidity",
                            "spike_rise_percent": 20.0,
                            "spike_window_minutes": 2,
                            "check_interval_minutes": 1,
                            "enabled": True,
                        },
                    ]
                }
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}
        self.resolver._entity_exists = MagicMock(
            side_effect=lambda entity_id: (
                entity_id
                in {
                    "sensor.bath_temp",
                    "sensor.bath_humidity",
                    "sensor.bath_co2",
                }
            )
        )

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert len(result["area_sensors"]) == 2
        assert result["area_sensors"][0]["area_id"] == "bathroom"
        assert result["area_sensors"][0]["source_id"] == "bathroom"
        assert result["area_sensors"][0]["label"] == "Bathroom"
        assert result["area_sensors"][0]["valid"] is True
        assert result["area_sensors"][0]["zone_id"] == "zone_1"
        assert result["area_sensors"][0]["area_co2_enabled"] is True
        assert result["area_sensors"][0]["co2_entity"] == "sensor.bath_co2"
        assert result["area_sensors"][0]["co2_threshold"] == 900
        assert result["area_sensors"][0]["spike_ignore_outdoor"] is True
        assert result["area_sensors"][1]["area_id"] == "broken"
        assert result["area_sensors"][1]["source_id"] == "broken"
        assert result["area_sensors"][1]["label"] == "Broken"
        assert result["area_sensors"][1]["valid"] is False
        assert result["area_sensors"][1]["spike_ignore_outdoor"] is False

    def test_resolve_area_sensors_source_id_alias(self):
        """Items stored with "source_id" instead of "area_id" still resolve."""
        result = self.resolver._resolve_area_sensors(
            [
                {
                    "source_id": "kitchen",
                    "co2_entity": "sensor.kitchen_co2",
                    "area_co2_enabled": True,
                }
            ]
        )

        assert len(result) == 1
        assert result[0]["area_id"] == "kitchen"
        assert result[0]["source_id"] == "kitchen"
        # Falls back to the area id when no label or HA area name exists.
        assert result[0]["label"] == "kitchen"

    def test_resolve_area_sensors_label_from_area_registry(self):
        """Label falls back to the HA area registry name, then area_id."""
        area = MagicMock()
        area.name = "Living Room"
        registry = MagicMock()
        registry.areas = {"living_room": area}

        with patch(
            "homeassistant.helpers.area_registry.async_get",
            return_value=registry,
        ):
            result = self.resolver._resolve_area_sensors(
                [
                    {"area_id": "living_room", "co2_entity": "sensor.lr_co2"},
                    {"area_id": "", "co2_entity": "sensor.no_area_co2"},
                ]
            )

        assert result[0]["label"] == "Living Room"
        assert result[0]["source_id"] == "living_room"
        # No area: source_id/label fall back to the CO2 entity id, matching
        # the backend trigger-source convention.
        assert result[1]["source_id"] == "sensor.no_area_co2"
        assert result[1]["label"] is None

    def test_resolve_area_sensors_ignores_invalid_input(self):
        """Non-list and non-dict area sensor config should be ignored."""
        assert self.resolver._resolve_area_sensors("invalid") == []
        assert self.resolver._resolve_area_sensors([None, "bad"]) == []

    def test_resolve_area_sensors_preserves_overrun_overrides(self):
        """Per-area overrun config must survive resolution for humidity_control."""
        result = self.resolver._resolve_area_sensors(
            [
                {
                    "area_id": "bathroom",
                    "temperature_entity": "sensor.bt",
                    "humidity_entity": "sensor.bh",
                    "overrun_minutes": 30,
                    "overrun_speed": "low",
                },
                {
                    "area_id": "kitchen",
                    "temperature_entity": "sensor.kt",
                    "humidity_entity": "sensor.kh",
                },
            ]
        )

        assert result[0]["overrun_minutes"] == 30
        assert result[0]["overrun_speed"] == "low"
        # No override configured — keys present but None (fallback applies)
        assert result[1]["overrun_minutes"] is None
        assert result[1]["overrun_speed"] is None

    def test_get_sensor_control_config_no_entry(self):
        """Test getting sensor control config when no config entry exists."""
        self.hass.data = {}
        result = self.resolver._get_sensor_control_config()
        assert result is None

    def test_get_sensor_control_config_no_options(self):
        """Test getting sensor control config when config entry has no options."""
        config_entry = MagicMock()
        config_entry.options = {}
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}
        result = self.resolver._get_sensor_control_config()
        assert result is None

    def test_get_sensor_control_config_with_options(self):
        """Test getting sensor control config when options exist."""
        sensor_control_config = {"sources": {}, "abs_humidity_inputs": {}}
        config_entry = MagicMock()
        config_entry.options = {"sensor_control": sensor_control_config}
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}
        result = self.resolver._get_sensor_control_config()
        assert result == sensor_control_config

    def test_get_sensor_control_config_prefers_entry_with_device_key(self):
        """Device-aware lookup should prefer the entry that contains the device."""
        stale_entry = MagicMock()
        stale_entry.options = {"sensor_control": {"area_sensors": {}}}
        stale_entry.data = {}

        active_config = {
            "area_sensors": {
                self.device_key: [
                    {
                        "source_id": "bathroom",
                        "temperature_entity": "sensor.bath_temp",
                        "humidity_entity": "sensor.bath_humidity",
                    }
                ]
            }
        }
        active_entry = MagicMock()
        active_entry.options = {"sensor_control": active_config}
        active_entry.data = {}

        self.hass.data = {"ramses_extras": {"config_entry": stale_entry}}
        self.hass.config_entries.async_entries.return_value = [active_entry]

        result = self.resolver._get_sensor_control_config(self.device_id)

        assert result == active_config

    def test_get_sensor_control_config_prefers_entry_with_canonical_device_key(self):
        """Device-aware lookup should also match canonical device keys."""
        stale_entry = MagicMock()
        stale_entry.options = {"sensor_control": {"devices": {}}}
        stale_entry.data = {}

        active_config = {
            "devices": {
                self.device_id: {
                    "area_sensors": [
                        {
                            "source_id": "bathroom",
                            "temperature_entity": "sensor.bath_temp",
                            "humidity_entity": "sensor.bath_humidity",
                        }
                    ]
                }
            }
        }
        active_entry = MagicMock()
        active_entry.options = {"sensor_control": active_config}
        active_entry.data = {}

        self.hass.data = {"ramses_extras": {"config_entry": stale_entry}}
        self.hass.config_entries.async_entries.return_value = [active_entry]

        result = self.resolver._get_sensor_control_config(self.device_id)

        assert result == active_config

    def test_get_sensor_control_config_exception(self):
        """Test getting sensor control config with exception."""
        self.hass.data = {"ramses_extras": {"config_entry": "invalid"}}
        result = self.resolver._get_sensor_control_config()
        assert result is None

    def test_get_internal_mappings_fan_device(self):
        """Test getting internal mappings for FAN device."""
        result = self.resolver._get_internal_mappings(self.device_id, "FAN")
        assert isinstance(result, dict)
        assert "indoor_temperature" in result
        assert "outdoor_temperature" in result
        assert "indoor_humidity" in result
        assert "outdoor_humidity" in result
        assert "co2" in result
        assert result["indoor_abs_humidity"] is None
        assert result["outdoor_abs_humidity"] is None
        assert self.device_key in result["indoor_temperature"]

    def test_get_internal_mappings_unknown_device_type(self):
        """Test getting internal mappings for unknown device type."""
        result = self.resolver._get_internal_mappings(self.device_id, "UNKNOWN")
        assert isinstance(result, dict)
        for metric in SUPPORTED_METRICS:
            if not metric.endswith("_abs_humidity"):
                assert result[metric] is None

    def test_get_internal_mappings_renamed_device_via_unique_id(self):
        """Entities with name-derived entity_ids resolve via unique_id.

        A device renamed to e.g. "Orcon HRC400 WTW" gets entity_ids like
        ``sensor.orcon_hrc400_wtw_indoor_temperature`` — no device-id
        based candidate can match, so the registry unique_id
        (``32:136723-indoor_temp``) must find the real entity_id.
        """
        entry = MagicMock()
        entry.unique_id = "32:136723-indoor_temp"
        entry.entity_id = "sensor.orcon_hrc400_wtw_indoor_temperature"
        self.entity_registry.entities = {entry.entity_id: entry}
        self.entity_registry.async_get = MagicMock(return_value=None)

        result = self.resolver._get_internal_mappings("32:136723", "FAN")

        assert (
            result["indoor_temperature"] == "sensor.orcon_hrc400_wtw_indoor_temperature"
        )

    def test_apply_override_internal_kind(self):
        """Test applying internal kind override."""
        internal_entity = "sensor.fan_indoor_temp_01_145_08"
        entity_id, source = self.resolver._apply_override(
            metric="indoor_temperature",
            internal_entity_id=internal_entity,
            override_kind="internal",
            override_entity_id=None,
        )
        assert entity_id == internal_entity
        assert source["kind"] == "internal"
        assert source["entity_id"] == internal_entity
        assert source["valid"] is True

    def test_apply_override_external_entity_valid(self):
        """Test applying external entity override with valid entity."""
        external_entity = "sensor.room_temp"
        self.resolver._entity_exists = MagicMock(return_value=True)
        entity_id, source = self.resolver._apply_override(
            metric="indoor_temperature",
            internal_entity_id="sensor.fan_indoor_temp_01_145_08",
            override_kind="external_entity",
            override_entity_id=external_entity,
        )
        assert entity_id == external_entity
        assert source["kind"] == "external_entity"
        assert source["entity_id"] == external_entity
        assert source["valid"] is True

    def test_apply_override_external_entity_invalid(self):
        """Test applying external entity override with invalid entity."""
        external_entity = "sensor.nonexistent"
        self.resolver._entity_exists = MagicMock(return_value=False)
        entity_id, source = self.resolver._apply_override(
            metric="indoor_temperature",
            internal_entity_id="sensor.fan_indoor_temp_01_145_08",
            override_kind="external_entity",
            override_entity_id=external_entity,
        )
        assert entity_id is None
        assert source["kind"] == "external_entity"
        assert source["entity_id"] == external_entity
        assert source["valid"] is False

    def test_apply_override_external_entity_no_id(self):
        """Test applying external entity override with no entity ID."""
        entity_id, source = self.resolver._apply_override(
            metric="indoor_temperature",
            internal_entity_id="sensor.fan_indoor_temp_01_145_08",
            override_kind="external_entity",
            override_entity_id=None,
        )
        assert entity_id is None
        assert source["kind"] == "external_entity"
        assert source["entity_id"] is None
        assert source["valid"] is False

    def test_apply_override_external_shorthand_valid(self):
        """Test applying external entity override using shorthand 'external'."""
        external_entity = "sensor.room_temp"
        self.resolver._entity_exists = MagicMock(return_value=True)
        entity_id, source = self.resolver._apply_override(
            metric="indoor_temperature",
            internal_entity_id="sensor.fan_indoor_temp_01_145_08",
            override_kind="external",
            override_entity_id=external_entity,
        )
        assert entity_id == external_entity
        assert source["kind"] == "external"
        assert source["entity_id"] == external_entity
        assert source["valid"] is True

    def test_apply_override_none_kind(self):
        """Test applying none kind override."""
        entity_id, source = self.resolver._apply_override(
            metric="indoor_temperature",
            internal_entity_id="sensor.fan_indoor_temp_01_145_08",
            override_kind="none",
            override_entity_id=None,
        )
        assert entity_id is None
        assert source["kind"] == "none"
        assert source["entity_id"] is None
        assert source["valid"] is True

    def test_apply_override_abs_humidity_invalid_kind(self):
        """Test applying invalid override kind for absolute humidity."""
        entity_id, source = self.resolver._apply_override(
            metric="indoor_abs_humidity",
            internal_entity_id=None,
            override_kind="internal",
            override_entity_id=None,
        )
        assert entity_id is None
        assert source["kind"] == "internal"
        assert source["valid"] is False

    def test_apply_override_derived_valid(self):
        """Test applying derived override for absolute humidity metrics."""
        entity_id, source = self.resolver._apply_override(
            metric="indoor_abs_humidity",
            internal_entity_id=None,
            override_kind="derived",
            override_entity_id=None,
        )
        assert entity_id is None
        assert source["kind"] == "derived"
        assert source["entity_id"] is None
        assert source["valid"] is True

    def test_apply_override_derived_invalid_for_regular_metric(self):
        """Test applying derived override for regular metrics (should fail)."""
        entity_id, source = self.resolver._apply_override(
            metric="indoor_temperature",
            internal_entity_id="sensor.fan_indoor_temp_01_145_08",
            override_kind="derived",
            override_entity_id=None,
        )
        assert entity_id is None
        assert source["kind"] == "derived"
        assert source["valid"] is False

    def test_apply_override_unknown_kind(self):
        """Test applying unknown override kind."""
        entity_id, source = self.resolver._apply_override(
            metric="indoor_temperature",
            internal_entity_id="sensor.fan_indoor_temp_01_145_08",
            override_kind="unknown",
            override_entity_id=None,
        )
        assert entity_id is None
        assert source["kind"] == "unknown"
        assert source["valid"] is False

    def test_entity_exists_empty_id(self):
        """Test checking if entity exists with empty ID."""
        assert self.resolver._entity_exists("") is False
        assert self.resolver._entity_exists(None) is False

    def test_entity_exists_true(self):
        """Test checking if entity exists when it does."""
        mock_state = MagicMock()
        self.hass.states.get.return_value = mock_state
        result = self.resolver._entity_exists("sensor.test")
        assert result is True
        self.hass.states.get.assert_called_once_with("sensor.test")

    def test_entity_exists_false(self):
        """Test checking if entity exists when it doesn't."""
        self.hass.states.get.return_value = None
        result = self.resolver._entity_exists("sensor.nonexistent")
        assert result is False

    def test_entity_exists_exception(self):
        """Test checking if entity exists with exception."""
        self.hass.states.get.side_effect = Exception("State error")
        result = self.resolver._entity_exists("sensor.error")
        assert result is False

    def test_get_supported_metrics(self):
        """Test getting supported metrics."""
        result = self.resolver.get_supported_metrics()
        assert isinstance(result, list)
        assert set(result) == set(SUPPORTED_METRICS)
        assert result is not SUPPORTED_METRICS

    def test_get_supported_device_types(self):
        """Test getting supported device types."""
        result = self.resolver.get_supported_device_types()
        assert isinstance(result, list)
        assert set(result) == set(INTERNAL_SENSOR_MAPPINGS.keys())

    @pytest.mark.asyncio
    async def test_resolve_spike_ignore_outdoor_passthrough(self):
        """spike_ignore_outdoor should be passed through to sources."""
        config_entry = MagicMock()
        config_entry.options = {
            "ramses_extras": {
                "schema_version": 1,
                "features": {
                    "sensor_control": {
                        "devices": {
                            self.device_id: {
                                "sources": {
                                    "indoor_humidity": {
                                        "kind": "internal",
                                        "spike_enabled": True,
                                        "spike_rise_percent": 15.0,
                                        "spike_window_minutes": 5,
                                        "spike_ignore_outdoor": True,
                                    }
                                }
                            }
                        }
                    }
                },
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}
        self.resolver._entity_exists = MagicMock(return_value=True)

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert result["sources"]["indoor_humidity"]["spike_enabled"] is True
        assert result["sources"]["indoor_humidity"]["spike_ignore_outdoor"] is True

    @pytest.mark.asyncio
    async def test_resolve_spike_ignore_outdoor_default_false(self):
        """spike_ignore_outdoor should default to False when not set."""
        config_entry = MagicMock()
        config_entry.options = {
            "ramses_extras": {
                "schema_version": 1,
                "features": {
                    "sensor_control": {
                        "devices": {
                            self.device_id: {
                                "sources": {
                                    "indoor_humidity": {
                                        "kind": "internal",
                                        "spike_enabled": True,
                                    }
                                }
                            }
                        }
                    }
                },
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}
        self.resolver._entity_exists = MagicMock(return_value=True)

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert result["sources"]["indoor_humidity"]["spike_ignore_outdoor"] is False

    @pytest.mark.asyncio
    async def test_resolve_aggregation_default_first_valid(self):
        """aggregation defaults to first_valid when not configured."""
        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert result["aggregation"] == "first_valid"

    @pytest.mark.asyncio
    async def test_resolve_aggregation_passthrough(self):
        """Configured aggregation strategy is exposed in the result."""
        config_entry = MagicMock()
        config_entry.options = {
            "ramses_extras": {
                "schema_version": 1,
                "features": {
                    "sensor_control": {
                        "devices": {
                            self.device_id: {
                                "sources": {},
                                "aggregation": "weighted",
                            }
                        }
                    }
                },
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert result["aggregation"] == "weighted"

    @pytest.mark.asyncio
    async def test_resolve_aggregation_invalid_falls_back(self):
        """Unknown aggregation values fail closed to first_valid."""
        config_entry = MagicMock()
        config_entry.options = {
            "ramses_extras": {
                "schema_version": 1,
                "features": {
                    "sensor_control": {
                        "devices": {
                            self.device_id: {
                                "sources": {},
                                "aggregation": "median",
                            }
                        }
                    }
                },
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        assert result["aggregation"] == "first_valid"

    @pytest.mark.asyncio
    async def test_resolve_area_sensor_weight(self):
        """Area sensor weight passes through, coerced to a positive float."""
        config_entry = MagicMock()
        config_entry.options = {
            "ramses_extras": {
                "schema_version": 1,
                "features": {
                    "sensor_control": {
                        "devices": {
                            self.device_id: {
                                "sources": {},
                                "area_sensors": [
                                    {
                                        "area_id": "bath",
                                        "temperature_entity": "sensor.t1",
                                        "humidity_entity": "sensor.h1",
                                        "weight": 2.5,
                                    },
                                    {
                                        "area_id": "kitchen",
                                        "temperature_entity": "sensor.t2",
                                        "humidity_entity": "sensor.h2",
                                    },
                                    {
                                        "area_id": "cellar",
                                        "temperature_entity": "sensor.t3",
                                        "humidity_entity": "sensor.h3",
                                        "weight": -3,
                                    },
                                ],
                            }
                        }
                    }
                },
            }
        }
        self.hass.data = {"ramses_extras": {"config_entry": config_entry}}
        self.resolver._entity_exists = MagicMock(return_value=True)

        result = await self.resolver.resolve_entity_mappings(
            self.device_id, self.device_type
        )

        weights = {a["area_id"]: a["weight"] for a in result["area_sensors"]}
        assert weights["bath"] == 2.5
        assert weights["kitchen"] == 1.0  # default
        assert weights["cellar"] == 1.0  # non-positive coerced to 1.0


class TestSpikeConfigPrecedence:
    """New humidity_control location wins; old sensor_control location is
    the deprecated fallback (issue 365)."""

    device_id = "32:153289"
    device_type = "FAN"

    def _make_hass(self, options):
        entry = MagicMock()
        entry.data = {}
        entry.options = options
        hass = MagicMock(spec=HomeAssistant)
        hass.config_entries = MagicMock()
        hass.config_entries.async_entries = MagicMock(return_value=[])
        hass.bus = MagicMock()
        hass.config = MagicMock()
        hass.states = MagicMock()
        hass.states.get = MagicMock(return_value=None)
        hass.data = {"ramses_extras": {"config_entry": entry}}
        return hass

    def _sc_canonical(self, indoor_humidity):
        return {
            "ramses_extras": {
                "schema_version": 1,
                "features": {
                    "sensor_control": {
                        "devices": {
                            self.device_id: {
                                "sources": {"indoor_humidity": indoor_humidity}
                            }
                        }
                    }
                },
            }
        }

    @pytest.mark.asyncio
    async def test_new_location_wins_over_deprecated(self):
        options = self._sc_canonical(
            {
                "kind": "internal",
                "spike_enabled": False,
                "spike_rise_percent": 5.0,
                "spike_window_minutes": 2,
                "spike_ignore_outdoor": False,
            }
        )
        options["humidity_control"] = {
            "32_153289": {
                "spike_enabled": True,
                "spike_rise_percent": 25.0,
                "spike_window_minutes": 8,
                "spike_ignore_outdoor": True,
            }
        }
        hass = self._make_hass(options)
        resolver = SensorControlResolver(hass)
        resolver._entity_exists = MagicMock(return_value=True)

        with patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.er.async_get",
            return_value=MagicMock(),
        ):
            result = await resolver.resolve_entity_mappings(
                self.device_id, self.device_type
            )

        indoor = result["sources"]["indoor_humidity"]
        assert indoor["spike_enabled"] is True
        assert indoor["spike_rise_percent"] == 25.0
        assert indoor["spike_window_minutes"] == 8
        assert indoor["spike_ignore_outdoor"] is True

    @pytest.mark.asyncio
    async def test_deprecated_fallback_when_new_location_empty(self):
        options = self._sc_canonical(
            {"kind": "internal", "spike_enabled": True, "spike_rise_percent": 17.0}
        )
        hass = self._make_hass(options)
        resolver = SensorControlResolver(hass)
        resolver._entity_exists = MagicMock(return_value=True)

        with patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.er.async_get",
            return_value=MagicMock(),
        ):
            result = await resolver.resolve_entity_mappings(
                self.device_id, self.device_type
            )

        indoor = result["sources"]["indoor_humidity"]
        assert indoor["spike_enabled"] is True
        assert indoor["spike_rise_percent"] == 17.0
