"""Comprehensive tests for Default Feature Sensor Platform.

This module provides comprehensive tests for the default feature sensor platform,
combining focused unit tests with platform-level integration testing.
"""

from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntry
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send

from custom_components.ramses_extras.const import DOMAIN, EVENT_DEVICES_UPDATED
from custom_components.ramses_extras.features.default.const import (
    DEFAULT_SENSOR_CONFIGS,
    ENTITY_PATTERNS,
)
from custom_components.ramses_extras.features.default.platforms.sensor import (
    DefaultHumiditySensor,
    FanControlModeSensor,
    _check_underlying_entities_exist,
    async_setup_entry,
    create_default_sensor,
)


class HvacVentilator:
    """A fan, named like the class ramses_rf gives it."""

    def __init__(self, device_id: str) -> None:
        self.id = device_id


class TrvActuator(HvacVentilator):
    """A radiator valve."""


FAN = HvacVentilator("32:153289")
VALVE = TrvActuator("04:056053")
FAN_SENSORS = [
    "fan_control_mode_32_153289",
    "indoor_absolute_humidity_32_153289",
    "outdoor_absolute_humidity_32_153289",
]


def _add_entry(hass, domain: str) -> ConfigEntry:
    """Add an empty config entry to Home Assistant."""
    entry = ConfigEntry(
        data={},
        discovery_keys=MappingProxyType({}),
        domain=domain,
        minor_version=1,
        options={},
        source=SOURCE_USER,
        subentries_data=None,
        title=domain,
        unique_id=None,
        version=1,
    )
    hass.config_entries._entries[entry.entry_id] = entry
    return entry


class TestDefaultSensorPlatform:
    """Every fan has its sensors, no other device has them."""

    @pytest.fixture
    def config_entry(self, hass):
        """Return a config entry in which no fan was ever picked."""
        entry = _add_entry(hass, DOMAIN)
        hass.data[DOMAIN] = {"config_entry": entry}
        return entry

    @pytest.fixture
    def ramses_devices(self, hass):
        """Return the devices ramses_cc knows, by ID; empty until it is ready."""
        known: dict[str, HvacVentilator] = {}
        entry = _add_entry(hass, "ramses_cc")
        entry.runtime_data = SimpleNamespace(get_device=known.get)
        return known

    @staticmethod
    async def _setup(hass, config_entry) -> list[str]:
        """Set up the platform, return the list its sensors are added to."""
        added: list[str] = []

        def add_entities(entities, update_before_add=False) -> None:
            added.extend(entity.unique_id for entity in entities)

        await async_setup_entry(hass, config_entry, add_entities)
        return added

    @pytest.mark.parametrize(
        "matrix",
        [{}, {"32:153289": {"default": False}}, {"04:056053": {"default": True}}],
    )
    async def test_only_fans_have_sensors(
        self, hass, config_entry, ramses_devices, matrix
    ):
        """What was picked for the default feature before makes no difference."""
        hass.config_entries.async_update_entry(
            config_entry, data={"device_feature_matrix": matrix}
        )
        ramses_devices.update({FAN.id: FAN, VALVE.id: VALVE})
        hass.data[DOMAIN]["devices"] = [FAN, VALVE]

        assert sorted(await self._setup(hass, config_entry)) == FAN_SENSORS

    async def test_fan_found_later_has_sensors_once(
        self, hass, config_entry, ramses_devices
    ):
        """A fan found after the start is added without a restart, one time."""
        ramses_devices[VALVE.id] = VALVE
        hass.data[DOMAIN]["devices"] = [VALVE]
        added = await self._setup(hass, config_entry)
        assert added == []

        ramses_devices[FAN.id] = FAN
        hass.data[DOMAIN]["devices"] = [VALVE, FAN]
        async_dispatcher_send(hass, EVENT_DEVICES_UPDATED)
        async_dispatcher_send(hass, EVENT_DEVICES_UPDATED)
        await hass.async_block_till_done()

        assert sorted(added) == FAN_SENSORS

    async def test_fan_keeps_sensors_while_ramses_cc_is_not_ready(
        self, hass, config_entry, ramses_devices
    ):
        """Only the IDs are known then, so what the fan had before decides."""
        er.async_get(hass).async_get_or_create(
            "sensor", DOMAIN, "fan_control_mode_32_153289"
        )
        hass.data[DOMAIN]["devices"] = [FAN.id, VALVE.id]

        assert sorted(await self._setup(hass, config_entry)) == FAN_SENSORS


class TestDefaultHumiditySensor:
    """Test cases for DefaultHumiditySensor class."""

    @pytest.fixture
    def hass(self):
        """Create a mock Home Assistant instance."""
        hass = MagicMock()
        hass.states = MagicMock()
        return hass

    @pytest.fixture
    def sensor_config(self):
        """Create a sensor configuration."""
        return {
            "name_template": "Test Humidity {device_id}",
            "unit": "g/m³",
            "icon": "mdi:water-percent",
            "device_class": None,
        }

    def test_sensor_initialization(self, hass, sensor_config):
        """Test sensor initialization."""
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        assert sensor._device_id == "32:153289"
        assert sensor._sensor_type == "indoor_absolute_humidity"
        assert sensor._attr_native_unit_of_measurement == "g/m³"
        assert sensor._attr_icon == "mdi:water-percent"
        assert sensor.unique_id == "indoor_absolute_humidity_32_153289"
        assert "32_153289" in sensor.name

    def test_sensor_name_property(self, hass, sensor_config):
        """Test sensor name property."""
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )
        assert "32_153289" in sensor.name

    def test_extra_state_attributes(self, hass, sensor_config):
        """Test extra state attributes."""
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )
        attrs = sensor.extra_state_attributes
        assert attrs is not None
        assert attrs.get("sensor_type") == "indoor_absolute_humidity"

    def test_area_sensor_extra_state_attributes(self, hass, sensor_config):
        """Test area sensor metadata is exposed as attributes."""
        sensor = DefaultHumiditySensor(
            hass,
            "32:153289",
            "area_absolute_humidity_bathroom",
            {
                **sensor_config,
                "label": "Bathroom",
                "area_id": "bathroom",
                "area_sensor": {
                    "area_id": "bathroom",
                    "label": "Bathroom",
                    "temperature_entity": "sensor.bath_temp",
                    "humidity_entity": "sensor.bath_humidity",
                    "spike_rise_percent": 15.0,
                    "spike_window_minutes": 3,
                    "check_interval_minutes": 1,
                    "zone_id": "zone_1",
                },
            },
        )

        attrs = sensor.extra_state_attributes
        assert attrs["sensor_type"] == "area_absolute_humidity_bathroom"
        assert attrs["area_id"] == "bathroom"
        assert attrs["label"] == "Bathroom"
        assert attrs["temperature_entity"] == "sensor.bath_temp"
        assert attrs["humidity_entity"] == "sensor.bath_humidity"
        assert attrs["zone_id"] == "zone_1"

    @pytest.mark.asyncio
    async def test_async_added_to_hass_sets_listeners_and_recalculates(
        self, hass, sensor_config
    ):
        """Ensure async_added_to_hass sets up listeners and recalculates."""
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        with (
            patch.object(sensor, "_setup_listeners", new=AsyncMock()) as setup_mock,
            patch.object(
                sensor, "_recalculate_and_update", new=AsyncMock()
            ) as recalc_mock,
        ):
            await sensor.async_added_to_hass()

        setup_mock.assert_awaited_once()
        recalc_mock.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_setup_listeners_idempotent(self, sensor_config):
        """_setup_listeners should only register once."""
        hass = MagicMock()
        hass.loop = MagicMock()
        hass.async_create_task = MagicMock()

        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        with patch(
            "custom_components.ramses_extras.features.default.platforms.sensor.async_track_state_change_event"
        ) as track_mock:
            await sensor._setup_listeners()
            await sensor._setup_listeners()

        track_mock.assert_called_once()
        assert sensor._listeners_set_up is True

    @pytest.mark.asyncio
    async def test_setup_listeners_for_area_sensor(self, sensor_config):
        """Area sensors should listen to configured temp and humidity entities."""
        hass = MagicMock()
        hass.loop = MagicMock()
        hass.async_create_task = MagicMock()
        sensor = DefaultHumiditySensor(
            hass,
            "32:153289",
            "area_absolute_humidity_bathroom",
            {
                **sensor_config,
                "label": "Bathroom",
                "source_id": "bathroom",
                "area_sensor": {
                    "source_id": "bathroom",
                    "temperature_entity": "sensor.bath_temp",
                    "humidity_entity": "sensor.bath_humidity",
                },
            },
        )

        with patch(
            "custom_components.ramses_extras.features.default.platforms.sensor.async_track_state_change_event"
        ) as track_mock:
            await sensor._setup_listeners()

        track_mock.assert_called_once()
        assert track_mock.call_args[0][1] == [
            "sensor.bath_temp",
            "sensor.bath_humidity",
        ]
        assert sensor._listeners_set_up is True

    def test_calculate_abs_humidity(self, hass, sensor_config):
        """Test absolute humidity calculation."""
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        # Test valid inputs
        result = sensor._calculate_abs_humidity(20.0, 50.0)
        assert result is not None
        assert isinstance(result, float)
        assert result > 0

        # Test invalid inputs
        assert sensor._calculate_abs_humidity(None, 50.0) is None
        assert sensor._calculate_abs_humidity(20.0, None) is None

    def test_get_temp_and_humidity_missing_entities(self, hass, sensor_config):
        """Test temperature and humidity retrieval with missing entities.

        Verifies that when the underlying temperature and humidity entities
        are not found, the method returns (None, None).
        """
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        # Mock hass.states.get to return None (missing entities)
        hass.states.get.return_value = None

        temp, humidity = sensor._get_temp_and_humidity()
        assert temp is None
        assert humidity is None

    def test_get_temp_and_humidity_invalid_states(self, hass, sensor_config):
        """Test temperature and humidity retrieval with invalid states.

        Verifies that when the underlying entities exist but have unavailable
        or unknown states, the method returns (None, None).
        """
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        # Mock hass.states.get to return unavailable states
        mock_state = MagicMock()
        mock_state.state = "unavailable"
        hass.states.get.return_value = mock_state

        temp, humidity = sensor._get_temp_and_humidity()
        assert temp is None
        assert humidity is None

    def test_get_temp_and_humidity_valid_values(self, hass, sensor_config):
        """Test temperature and humidity retrieval with valid values."""
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        # Mock hass.states.get to return valid states
        temp_state = MagicMock()
        temp_state.state = "20.0"
        humidity_state = MagicMock()
        humidity_state.state = "50.0"

        def mock_get(entity_id):
            if "indoor_temp" in entity_id:
                return temp_state
            if "indoor_humidity" in entity_id:
                return humidity_state
            return None

        hass.states.get = mock_get

        temp, humidity = sensor._get_temp_and_humidity()
        assert temp == 20.0
        assert humidity == 50.0

    def test_get_temp_and_humidity_invalid_humidity_range(self, hass, sensor_config):
        """Test temperature and humidity retrieval with invalid humidity range."""
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        # Mock hass.states.get to return invalid humidity value
        temp_state = MagicMock()
        temp_state.state = "20.0"
        humidity_state = MagicMock()
        humidity_state.state = "150.0"  # Invalid: > 100%

        def mock_get(entity_id):
            if "indoor_temp" in entity_id:
                return temp_state
            if "indoor_humidity" in entity_id:
                return humidity_state
            return None

        hass.states.get = mock_get

        temp, humidity = sensor._get_temp_and_humidity()
        assert temp is None  # Should be None due to invalid humidity
        assert humidity is None  # Should be None due to invalid range


class TestFanControlModeSensor:
    @pytest.fixture
    def hass(self):
        return MagicMock()

    @pytest.fixture
    def sensor_config(self):
        return {
            "name_template": "Fan Control Mode {device_id}",
            "icon": "mdi:tune-variant",
            "device_class": None,
        }

    def test_sensor_initialization(self, hass, sensor_config):
        mock_arbiter = MagicMock()
        mock_arbiter.get_control_mode.return_value = "auto_by_fan"

        with patch(
            "custom_components.ramses_extras.features.default.platforms.sensor.get_fan_speed_arbiter",
            return_value=mock_arbiter,
        ):
            sensor = FanControlModeSensor(
                hass, "32:153289", "fan_control_mode", sensor_config
            )

        assert sensor._device_id == "32:153289"
        assert sensor._sensor_type == "fan_control_mode"
        assert sensor.native_value == "auto_by_fan"

    @pytest.mark.asyncio
    async def test_async_added_to_hass_registers_callback(self, hass, sensor_config):
        mock_arbiter = MagicMock()
        mock_arbiter.get_control_mode.return_value = "auto_by_extras"

        with (
            patch(
                "custom_components.ramses_extras.features.default.platforms.sensor.get_fan_speed_arbiter",
                return_value=mock_arbiter,
            ),
            patch(
                "custom_components.ramses_extras.features.default.platforms.sensor.ExtrasSensorEntity.async_added_to_hass",
                new=AsyncMock(),
            ),
        ):
            sensor = FanControlModeSensor(
                hass, "32:153289", "fan_control_mode", sensor_config
            )
            sensor.async_write_ha_state = MagicMock()
            await sensor.async_added_to_hass()

        mock_arbiter.register_callback.assert_called_once_with(
            "fan_control_mode_32_153289",
            sensor._handle_control_mode_changed,
            "32:153289",
        )
        assert sensor.native_value == "auto_by_extras"

    def test_control_mode_callback_updates_state(self, hass, sensor_config):
        mock_arbiter = MagicMock()
        mock_arbiter.get_control_mode.return_value = "auto_by_fan"

        with patch(
            "custom_components.ramses_extras.features.default.platforms.sensor.get_fan_speed_arbiter",
            return_value=mock_arbiter,
        ):
            sensor = FanControlModeSensor(
                hass, "32:153289", "fan_control_mode", sensor_config
            )

        sensor.async_write_ha_state = MagicMock()
        sensor._handle_control_mode_changed("manual_override")

        assert sensor.native_value == "manual_override"
        sensor.async_write_ha_state.assert_called_once()

    @pytest.mark.asyncio
    async def test_async_will_remove_from_hass_unregisters_callback(
        self, hass, sensor_config
    ):
        mock_arbiter = MagicMock()
        mock_arbiter.get_control_mode.return_value = "auto_by_fan"

        with (
            patch(
                "custom_components.ramses_extras.features.default.platforms.sensor.get_fan_speed_arbiter",
                return_value=mock_arbiter,
            ),
            patch(
                "custom_components.ramses_extras.features.default.platforms.sensor.ExtrasSensorEntity.async_will_remove_from_hass",
                new=AsyncMock(),
            ),
        ):
            sensor = FanControlModeSensor(
                hass, "32:153289", "fan_control_mode", sensor_config
            )
            await sensor.async_will_remove_from_hass()

        mock_arbiter.unregister_callback.assert_called_once_with(
            "fan_control_mode_32_153289"
        )

    def test_get_area_temp_and_humidity_result(self, hass, sensor_config):
        """Area sensors should calculate absolute humidity from configured inputs."""
        sensor = DefaultHumiditySensor(
            hass,
            "32:153289",
            "area_absolute_humidity_bathroom",
            {
                **sensor_config,
                "label": "Bathroom",
                "source_id": "bathroom",
                "area_sensor": {
                    "source_id": "bathroom",
                    "temperature_entity": "sensor.bath_temp",
                    "humidity_entity": "sensor.bath_humidity",
                },
            },
        )

        def mock_get(entity_id):
            state = MagicMock()
            if entity_id == "sensor.bath_temp":
                state.state = "22.0"
                return state
            if entity_id == "sensor.bath_humidity":
                state.state = "65.0"
                return state
            return None

        hass.states.get = MagicMock(side_effect=mock_get)

        result = sensor._get_area_temp_and_humidity_result()
        assert result is not None
        assert result > 0

    def test_get_area_temp_and_humidity_result_invalid_states(
        self, hass, sensor_config
    ):
        """Area sensors should return None for missing or invalid input states."""
        sensor = DefaultHumiditySensor(
            hass,
            "32:153289",
            "area_absolute_humidity_bathroom",
            {
                **sensor_config,
                "source_id": "bathroom",
                "temperature_entity": "sensor.bath_temp",
                "humidity_entity": "sensor.bath_humidity",
            },
        )

        hass.states.get = MagicMock(return_value=None)
        assert sensor._get_area_temp_and_humidity_result() is None

        def unavailable_get(entity_id):
            state = MagicMock()
            state.state = "unknown"
            return state

        hass.states.get = MagicMock(side_effect=unavailable_get)
        assert sensor._get_area_temp_and_humidity_result() is None

        def invalid_value_get(entity_id):
            state = MagicMock()
            state.state = "abc" if "temp" in entity_id else "55.0"
            return state

        hass.states.get = MagicMock(side_effect=invalid_value_get)
        assert sensor._get_area_temp_and_humidity_result() is None

        def invalid_humidity_get(entity_id):
            state = MagicMock()
            state.state = "22.0" if "temp" in entity_id else "150.0"
            return state

        hass.states.get = MagicMock(side_effect=invalid_humidity_get)
        assert sensor._get_area_temp_and_humidity_result() is None

    @pytest.mark.asyncio
    async def test_async_compute_abs_from_sensor_control_external_abs(
        self, hass, sensor_config
    ):
        """Validate direct external absolute humidity entity path."""
        hass.data = {
            "ramses_extras": {
                "config_entry": MagicMock(
                    data={"enabled_features": {"sensor_control": True}}, options={}
                ),
            }
        }
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )
        sensor._is_sensor_control_enabled = MagicMock(return_value=True)
        sensor._get_device_type = MagicMock(return_value="FAN")

        def mock_get(entity_id):
            state = MagicMock()
            state.state = "8.2"
            return state

        hass.states.get = MagicMock(side_effect=mock_get)

        with patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.SensorControlResolver"
        ) as resolver_cls:
            resolver = MagicMock()
            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {
                                "kind": "external_abs",
                                "entity_id": "sensor.abs",
                            }
                        }
                    },
                    "mappings": {},
                }
            )
            resolver_cls.return_value = resolver

            result = await sensor._async_compute_abs_from_sensor_control()

        assert result == 8.2

    @pytest.mark.asyncio
    async def test_async_compute_abs_from_sensor_control_derived_internal(
        self, hass, sensor_config
    ):
        """Validate derived calculation using internal mappings."""
        hass.data = {
            "ramses_extras": {
                "config_entry": MagicMock(
                    data={"enabled_features": {"sensor_control": True}}, options={}
                ),
                "devices": [
                    {"device_id": "32:153289", "type": "FAN"},
                ],
            }
        }
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        sensor._is_sensor_control_enabled = MagicMock(return_value=True)
        sensor._get_device_type = MagicMock(return_value="FAN")

        hass.states.get = MagicMock()

        def mock_get(entity_id):
            mock = MagicMock()
            if "temperature" in entity_id:
                mock.state = "20.0"
            else:
                mock.state = "50.0"
            return mock

        hass.states.get.side_effect = mock_get

        with patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.SensorControlResolver"
        ) as resolver_cls:
            resolver = MagicMock()
            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {"kind": "internal"},
                            "humidity": {"kind": "internal"},
                        }
                    },
                    "mappings": {
                        "indoor_temperature": "sensor.indoor_temp",
                        "indoor_humidity": "sensor.indoor_humidity",
                    },
                }
            )
            resolver_cls.return_value = resolver

            result = await sensor._async_compute_abs_from_sensor_control()

        assert isinstance(result, float)
        assert result > 0

    @pytest.mark.asyncio
    async def test_async_compute_abs_from_sensor_control_disabled_or_invalid(
        self, hass, sensor_config
    ):
        """Ensure None is returned when feature disabled or data invalid."""
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )

        sensor._get_device_type = MagicMock(return_value="FAN")

        # Disabled feature
        sensor._is_sensor_control_enabled = MagicMock(return_value=False)
        result = await sensor._async_compute_abs_from_sensor_control()
        assert result is None

        # Enabled but humidity disabled
        sensor._is_sensor_control_enabled = MagicMock(return_value=True)
        with patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.SensorControlResolver"
        ) as resolver_cls:
            resolver = MagicMock()
            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {"kind": "internal"},
                            "humidity": {"kind": "none"},
                        }
                    },
                    "mappings": {},
                }
            )
            resolver_cls.return_value = resolver

            result = await sensor._async_compute_abs_from_sensor_control()

        assert result is None

    @pytest.mark.asyncio
    async def test_async_compute_abs_from_sensor_control_external_abs_invalid_paths(
        self, hass, sensor_config
    ):
        """Invalid direct absolute humidity states should return None."""
        hass.data = {
            "ramses_extras": {
                "config_entry": MagicMock(
                    data={"enabled_features": {"sensor_control": True}}, options={}
                ),
            }
        }
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )
        sensor._is_sensor_control_enabled = MagicMock(return_value=True)
        sensor._get_device_type = MagicMock(return_value="FAN")
        sensor.entity_id = "sensor.indoor_absolute_humidity_32_153289"

        with patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.SensorControlResolver"
        ) as resolver_cls:
            resolver = MagicMock()
            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {
                                "kind": "external_abs",
                                "entity_id": sensor.entity_id,
                            }
                        }
                    },
                    "mappings": {},
                }
            )
            resolver_cls.return_value = resolver

            assert await sensor._async_compute_abs_from_sensor_control() is None

            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {
                                "kind": "external_abs",
                                "entity_id": "sensor.abs",
                            }
                        }
                    },
                    "mappings": {},
                }
            )
            hass.states.get = MagicMock(return_value=MagicMock(state="unavailable"))
            assert await sensor._async_compute_abs_from_sensor_control() is None

            hass.states.get = MagicMock(return_value=MagicMock(state="bad"))
            assert await sensor._async_compute_abs_from_sensor_control() is None

    @pytest.mark.asyncio
    async def test_async_compute_abs_from_sensor_control_derived_invalid_paths(
        self, hass, sensor_config
    ):
        """Derived sensor_control branches should return None for invalid config."""
        hass.data = {
            "ramses_extras": {
                "config_entry": MagicMock(
                    data={"enabled_features": {"sensor_control": True}}, options={}
                ),
            }
        }
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )
        sensor._is_sensor_control_enabled = MagicMock(return_value=True)

        sensor._get_device_type = MagicMock(return_value=None)
        assert await sensor._async_compute_abs_from_sensor_control() is None

        sensor._get_device_type = MagicMock(return_value="FAN")

        with patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.SensorControlResolver"
        ) as resolver_cls:
            resolver = MagicMock()
            resolver_cls.return_value = resolver

            resolver.resolve_entity_mappings = AsyncMock(
                return_value={"abs_humidity_inputs": {}, "mappings": {}}
            )
            assert await sensor._async_compute_abs_from_sensor_control() is None

            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {"kind": "unsupported"},
                            "humidity": {"kind": "internal"},
                        }
                    },
                    "mappings": {},
                }
            )
            assert await sensor._async_compute_abs_from_sensor_control() is None

            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {"kind": "internal"},
                            "humidity": {"kind": "unsupported"},
                        }
                    },
                    "mappings": {"indoor_temperature": "sensor.temp"},
                }
            )
            hass.states.get = MagicMock(return_value=MagicMock(state="22.0"))
            assert await sensor._async_compute_abs_from_sensor_control() is None

            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {
                                "kind": "external_temp",
                                "entity_id": "sensor.temp",
                            },
                            "humidity": {
                                "kind": "external",
                                "entity_id": "sensor.humidity",
                            },
                        }
                    },
                    "mappings": {},
                }
            )
            hass.states.get = MagicMock(return_value=MagicMock(state="unknown"))
            assert await sensor._async_compute_abs_from_sensor_control() is None

            hass.states.get = MagicMock(
                side_effect=[MagicMock(state="22.0"), MagicMock(state="bad")]
            )
            assert await sensor._async_compute_abs_from_sensor_control() is None

    @pytest.mark.asyncio
    async def test_async_compute_abs_from_sensor_control_missing_entity_ids(
        self, hass, sensor_config
    ):
        """Missing mapped entity ids should return None for derived sensor control."""
        hass.data = {
            "ramses_extras": {
                "config_entry": MagicMock(
                    data={"enabled_features": {"sensor_control": True}}, options={}
                ),
            }
        }
        sensor = DefaultHumiditySensor(
            hass, "32:153289", "indoor_absolute_humidity", sensor_config
        )
        sensor._is_sensor_control_enabled = MagicMock(return_value=True)
        sensor._get_device_type = MagicMock(return_value="FAN")

        with patch(
            "custom_components.ramses_extras.features.sensor_control.resolver.SensorControlResolver"
        ) as resolver_cls:
            resolver = MagicMock()
            resolver_cls.return_value = resolver

            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {"kind": "internal"},
                            "humidity": {"kind": "internal"},
                        }
                    },
                    "mappings": {},
                }
            )
            assert await sensor._async_compute_abs_from_sensor_control() is None

            resolver.resolve_entity_mappings = AsyncMock(
                return_value={
                    "abs_humidity_inputs": {
                        "indoor_abs_humidity": {
                            "temperature": {"kind": "external_temp"},
                            "humidity": {
                                "kind": "external",
                                "entity_id": "sensor.humidity",
                            },
                        }
                    },
                    "mappings": {},
                }
            )
            assert await sensor._async_compute_abs_from_sensor_control() is None


class TestCreateDefaultSensor:
    """Test cases for create_default_sensor function."""

    @pytest.fixture
    def hass(self):
        """Create a mock Home Assistant instance."""
        return MagicMock()

    async def test_create_default_sensor_for_fan_device(self, hass):
        """Test sensor creation for FAN devices."""
        sensors = await create_default_sensor(hass, "32:153289")

        # Should create 3 sensors including control mode
        assert len(sensors) == 3

        # Verify sensor types
        sensor_types = {sensor._sensor_type for sensor in sensors}
        assert sensor_types == {
            "indoor_absolute_humidity",
            "outdoor_absolute_humidity",
            "fan_control_mode",
        }

        # Verify sensor configuration
        for sensor in sensors:
            assert sensor._device_id == "32:153289"

        humidity_sensors = [
            sensor for sensor in sensors if isinstance(sensor, DefaultHumiditySensor)
        ]
        assert len(humidity_sensors) == 2
        for sensor in humidity_sensors:
            assert sensor._attr_native_unit_of_measurement == "g/m³"

        control_mode_sensors = [
            sensor for sensor in sensors if isinstance(sensor, FanControlModeSensor)
        ]
        assert len(control_mode_sensors) == 1
        assert control_mode_sensors[0].native_value == "auto_by_extras"

    async def test_create_default_sensor_with_area_sensors(self, hass):
        """Configured area sensors should create additional default sensors."""
        config_entry = MagicMock()
        config_entry.options = {
            "sensor_control": {
                "area_sensors": {
                    "32_153289": [
                        {
                            "area_id": "bathroom",
                            "label": "Bathroom",
                            "temperature_entity": "sensor.bath_temp",
                            "humidity_entity": "sensor.bath_humidity",
                        }
                    ]
                }
            }
        }

        sensors = await create_default_sensor(hass, "32:153289", config_entry)

        sensor_types = {sensor._sensor_type for sensor in sensors}
        assert "indoor_absolute_humidity" in sensor_types
        assert "outdoor_absolute_humidity" in sensor_types
        assert "fan_control_mode" in sensor_types
        assert "area_absolute_humidity_bathroom" in sensor_types

    async def test_create_default_sensor_with_canonical_area_sensors(self, hass):
        """Canonical sensor_control config should also create area humidity sensors."""
        config_entry = MagicMock()
        config_entry.options = {
            "ramses_extras": {
                "schema_version": 1,
                "features": {
                    "sensor_control": {
                        "devices": {
                            "32:153289": {
                                "area_sensors": [
                                    {
                                        "area_id": "bathroom",
                                        "label": "Bathroom",
                                        "temperature_entity": "sensor.bath_temp",
                                        "humidity_entity": "sensor.bath_humidity",
                                    }
                                ]
                            }
                        }
                    }
                },
            }
        }

        sensors = await create_default_sensor(hass, "32:153289", config_entry)

        sensor_types = {sensor._sensor_type for sensor in sensors}
        assert "area_absolute_humidity_bathroom" in sensor_types


class TestEntityPatterns:
    """Test entity pattern configurations."""

    def test_entity_patterns_structure(self):
        """Test that entity patterns have correct structure."""
        assert isinstance(ENTITY_PATTERNS, dict)

        # Should contain expected sensor types
        expected_sensors = ["indoor_absolute_humidity", "outdoor_absolute_humidity"]
        for sensor in expected_sensors:
            assert sensor in ENTITY_PATTERNS, f"Missing entity pattern for: {sensor}"

            pattern = ENTITY_PATTERNS[sensor]
            assert isinstance(pattern, tuple)
            assert len(pattern) == 2  # Should have (temp_type, humidity_type)

            temp_type, humidity_type = pattern
            assert isinstance(temp_type, str)
            assert isinstance(humidity_type, str)

    def test_entity_patterns_content(self):
        """Test that entity patterns contain expected content."""
        indoor_pattern = ENTITY_PATTERNS["indoor_absolute_humidity"]
        assert indoor_pattern == ("indoor_temp", "indoor_humidity")

        outdoor_pattern = ENTITY_PATTERNS["outdoor_absolute_humidity"]
        assert outdoor_pattern == ("outdoor_temp", "outdoor_humidity")


class TestPlatformRegistration:
    """Test platform registration functionality."""


class TestCheckUnderlyingEntitiesExist:
    """Tests for _check_underlying_entities_exist helper."""

    @pytest.mark.asyncio
    async def test_check_underlying_entities_exist_true(self):
        hass = MagicMock()
        registry = MagicMock()
        registry.async_get = MagicMock(side_effect=[MagicMock(), MagicMock()])

        with patch(
            "homeassistant.helpers.entity_registry.async_get",
            return_value=registry,
        ):
            result = await _check_underlying_entities_exist(
                hass, "32:153289", "indoor_absolute_humidity"
            )

        assert result is True

    @pytest.mark.asyncio
    async def test_check_underlying_entities_exist_false(self):
        hass = MagicMock()
        # Create a mock registry that has async_get returning None
        # This simulates the humidity entity not existing in the registry
        mock_registry = MagicMock()
        mock_registry.async_get = MagicMock(return_value=None)

        # Create a mock entity_registry module where async_get returns our mock registry
        mock_registry_module = MagicMock()
        mock_registry_module.async_get = MagicMock(return_value=mock_registry)

        # Patch the entity_registry module in homeassistant.helpers
        with patch("homeassistant.helpers.entity_registry", mock_registry_module):
            result = await _check_underlying_entities_exist(
                hass, "32:153289", "indoor_absolute_humidity"
            )

        assert result is False

    def test_platform_registration(self):
        """Test that the default sensor platform is properly registered."""
        from custom_components.ramses_extras.const import PLATFORM_REGISTRY

        # Check that the platform is registered
        assert "sensor" in PLATFORM_REGISTRY
        assert "default" in PLATFORM_REGISTRY["sensor"]

        # Check that the registered function is the correct one
        from custom_components.ramses_extras.features.default.platforms.sensor import (
            async_setup_entry,
        )

        registered_func = PLATFORM_REGISTRY["sensor"]["default"]
        assert registered_func == async_setup_entry

    def test_feature_import_registers_platform(self):
        """Test that importing the default feature registers the platform."""
        # This test verifies that the import in __init__.py works
        from custom_components.ramses_extras.features.default import (
            sensor_async_setup_entry,
        )
        from custom_components.ramses_extras.features.default.platforms.sensor import (
            async_setup_entry,
        )

        assert sensor_async_setup_entry == async_setup_entry
