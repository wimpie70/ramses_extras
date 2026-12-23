"""Tests for fan device type handler in sensor_control."""

from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest
from homeassistant.helpers import selector

from custom_components.ramses_extras.features.sensor_control.device_types.fan import (
    _abs_humidity_part_from_input,
    _abs_temp_part_from_input,
    _source_from_input,
    build_group_schema,
    get_group_options,
    handle_group_submission,
    handle_internal_fan_sensors,
)


def test_get_group_options():
    """Test getting group options for FAN."""
    options = get_group_options("01:123456")
    assert isinstance(options, list)
    values = [opt["value"] for opt in options]
    assert "internal_fan_sensors" in values
    assert "area_sensors" in values
    assert "zones" in values
    assert "rems" in values
    assert "done" in values


def test_source_from_input():
    """Test building source from input."""
    # Internal
    assert _source_from_input({}, "kind", "ent", False) == {"kind": "internal"}
    # External with entity
    user_input = {"k": "external", "e": "sensor.test"}
    assert _source_from_input(user_input, "k", "e", False) == {
        "kind": "external",
        "entity_id": "sensor.test",
    }
    # External without entity
    assert _source_from_input({"k": "external"}, "k", "e", False) == {
        "kind": "internal"
    }
    # None allowed
    assert _source_from_input({"k": "none"}, "k", "e", True) == {"kind": "none"}
    # None not allowed
    assert _source_from_input({"k": "none"}, "k", "e", False) == {"kind": "internal"}


def test_abs_temp_part_from_input():
    """Test absolute humidity temperature part from input."""
    assert _abs_temp_part_from_input({"k": "internal"}, "k", "e") == {
        "kind": "internal"
    }
    assert _abs_temp_part_from_input({"k": "internal_supply"}, "k", "e") == {
        "kind": "internal_supply"
    }
    user_input = {"k": "external_temp", "e": "s.t"}
    assert _abs_temp_part_from_input(user_input, "k", "e") == {
        "kind": "external_temp",
        "entity_id": "s.t",
    }
    user_input = {"k": "external_abs", "e": "s.a"}
    assert _abs_temp_part_from_input(user_input, "k", "e") == {
        "kind": "external_abs",
        "entity_id": "s.a",
    }
    # Legacy "external" becomes "external_temp"
    user_input = {"k": "external", "e": "s.t"}
    assert _abs_temp_part_from_input(user_input, "k", "e") == {
        "kind": "external_temp",
        "entity_id": "s.t",
    }
    assert _abs_temp_part_from_input({"k": "external"}, "k", "e") == {
        "kind": "internal"
    }


def test_abs_humidity_part_from_input():
    """Test absolute humidity humidity part from input."""
    assert _abs_humidity_part_from_input({"k": "internal"}, "k", "e") == {
        "kind": "internal"
    }
    user_input = {"k": "external", "e": "s.h"}
    assert _abs_humidity_part_from_input(user_input, "k", "e") == {
        "kind": "external",
        "entity_id": "s.h",
    }
    assert _abs_humidity_part_from_input({"k": "none"}, "k", "e") == {"kind": "none"}
    assert _abs_humidity_part_from_input({"k": "external"}, "k", "e") == {
        "kind": "internal"
    }


def test_handle_group_submission_indoor_basic():
    """Test handling indoor_basic group submission."""
    sources = {}
    abs_inputs = {}
    user_input = {
        "indoor_temperature_kind": "external",
        "indoor_temperature_entity": "sensor.temp",
        "indoor_humidity_kind": "internal",
    }
    new_sources, new_abs = handle_group_submission(
        "indoor_basic", user_input, sources, abs_inputs
    )
    assert new_sources["indoor_temperature"] == {
        "kind": "external",
        "entity_id": "sensor.temp",
    }
    assert new_sources["indoor_humidity"] == {"kind": "internal"}


def test_handle_group_submission_outdoor_basic():
    """Test handling outdoor_basic group submission."""
    sources = {}
    abs_inputs = {}
    user_input = {
        "outdoor_temperature_kind": "internal",
        "outdoor_humidity_kind": "external",
        "outdoor_humidity_entity": "sensor.hum",
    }
    new_sources, new_abs = handle_group_submission(
        "outdoor_basic", user_input, sources, abs_inputs
    )
    assert new_sources["outdoor_temperature"] == {"kind": "internal"}
    assert new_sources["outdoor_humidity"] == {
        "kind": "external",
        "entity_id": "sensor.hum",
    }


def test_handle_group_submission_co2():
    """Test handling co2 group submission."""
    sources = {}
    abs_inputs = {}
    user_input = {"co2_kind": "none"}
    new_sources, new_abs = handle_group_submission(
        "co2", user_input, sources, abs_inputs
    )
    assert new_sources["co2"] == {"kind": "none"}


def test_handle_group_submission_indoor_abs():
    """Test handling indoor_abs group submission."""
    sources = {}
    abs_inputs = {}
    user_input = {
        "indoor_abs_humidity_temperature_kind": "external_temp",
        "indoor_abs_humidity_temperature_entity": "sensor.t",
        "indoor_abs_humidity_humidity_kind": "external",
        "indoor_abs_humidity_humidity_entity": "sensor.h",
    }
    new_sources, new_abs = handle_group_submission(
        "indoor_abs", user_input, sources, abs_inputs
    )
    assert new_abs["indoor_abs_humidity"]["temperature"] == {
        "kind": "external_temp",
        "entity_id": "sensor.t",
    }
    assert new_abs["indoor_abs_humidity"]["humidity"] == {
        "kind": "external",
        "entity_id": "sensor.h",
    }


def test_handle_group_submission_outdoor_abs():
    """Test handling outdoor_abs group submission."""
    sources = {}
    abs_inputs = {}
    user_input = {
        "outdoor_abs_humidity_temperature_kind": "external_abs",
        "outdoor_abs_humidity_temperature_entity": "sensor.abs",
        "outdoor_abs_humidity_humidity_kind": "internal",
    }
    new_sources, new_abs = handle_group_submission(
        "outdoor_abs", user_input, sources, abs_inputs
    )
    # If external_abs is selected, humidity should be forced to none
    assert new_abs["outdoor_abs_humidity"]["temperature"] == {
        "kind": "external_abs",
        "entity_id": "sensor.abs",
    }
    assert new_abs["outdoor_abs_humidity"]["humidity"] == {"kind": "none"}


def test_handle_group_submission_outdoor_abs_internal_supply():
    """Test outdoor_abs submission with the internal_supply pairing."""
    sources = {}
    abs_inputs = {}
    user_input = {
        "outdoor_abs_humidity_temperature_kind": "internal_supply",
        "outdoor_abs_humidity_humidity_kind": "internal",
    }
    new_sources, new_abs = handle_group_submission(
        "outdoor_abs", user_input, sources, abs_inputs
    )
    assert new_abs["outdoor_abs_humidity"]["temperature"] == {"kind": "internal_supply"}
    assert new_abs["outdoor_abs_humidity"]["humidity"] == {"kind": "internal"}


def test_handle_group_submission_indoor_abs_none_humidity():
    """Test handling indoor_abs group submission with none humidity."""
    sources = {}
    abs_inputs = {}
    user_input = {
        "indoor_abs_humidity_temperature_kind": "internal",
        "indoor_abs_humidity_humidity_kind": "none",
    }
    new_sources, new_abs = handle_group_submission(
        "indoor_abs", user_input, sources, abs_inputs
    )
    # If humidity is none, temperature should also be forced to none
    assert new_abs["indoor_abs_humidity"]["temperature"] == {"kind": "none"}
    assert new_abs["indoor_abs_humidity"]["humidity"] == {"kind": "none"}


def test_build_group_schema_indoor_basic():
    """Test building schema for indoor_basic."""
    schema, info = build_group_schema(
        "indoor_basic", {}, {}, [], [], selector.EntitySelector({})
    )
    assert isinstance(schema, probatio.Schema)
    assert "indoor_temperature_kind" in schema.schema
    assert "indoor_humidity_kind" in schema.schema


def test_build_group_schema_outdoor_basic():
    """Test building schema for outdoor_basic."""
    schema, info = build_group_schema(
        "outdoor_basic", {}, {}, [], [], selector.EntitySelector({})
    )
    assert isinstance(schema, probatio.Schema)
    assert "outdoor_temperature_kind" in schema.schema
    assert "outdoor_humidity_kind" in schema.schema


def test_build_group_schema_co2():
    """Test building schema for co2."""
    schema, info = build_group_schema(
        "co2", {}, {}, [], [], selector.EntitySelector({})
    )
    assert isinstance(schema, probatio.Schema)
    assert "co2_kind" in schema.schema


def test_build_group_schema_indoor_abs():
    """Test building schema for indoor_abs."""
    schema, info = build_group_schema(
        "indoor_abs", {}, {}, [], [], selector.EntitySelector({})
    )
    assert isinstance(schema, probatio.Schema)
    assert "indoor_abs_humidity_temperature_kind" in schema.schema
    assert "indoor_abs_humidity_humidity_kind" in schema.schema


def test_build_group_schema_outdoor_abs():
    """Test building schema for outdoor_abs."""
    schema, info = build_group_schema(
        "outdoor_abs", {}, {}, [], [], selector.EntitySelector({})
    )
    assert isinstance(schema, probatio.Schema)
    assert "outdoor_abs_humidity_temperature_kind" in schema.schema
    assert "outdoor_abs_humidity_humidity_kind" in schema.schema


def _select_option_values(schema: probatio.Schema, field_name: str) -> list[str]:
    """Return the option values of a SelectSelector field in the schema."""
    marker = next(
        key for key in schema.schema if getattr(key, "schema", None) == field_name
    )
    return [opt["value"] for opt in schema.schema[marker].config["options"]]


def test_build_group_schema_outdoor_abs_supply_option():
    """outdoor_abs offers internal_supply; indoor_abs does not."""
    schema, _ = build_group_schema(
        "outdoor_abs", {}, {}, [], [], selector.EntitySelector({})
    )
    values = _select_option_values(schema, "outdoor_abs_humidity_temperature_kind")
    assert "internal" in values
    assert "internal_supply" in values
    assert "external_temp" in values
    assert "external_abs" in values

    schema, _ = build_group_schema(
        "indoor_abs", {}, {}, [], [], selector.EntitySelector({})
    )
    values = _select_option_values(schema, "indoor_abs_humidity_temperature_kind")
    assert "internal" in values
    assert "internal_supply" not in values


def test_build_group_schema_invalid():
    """Test building schema for invalid group."""
    with pytest.raises(ValueError, match="Unsupported group_stage"):
        build_group_schema("invalid", {}, {}, [], [], selector.EntitySelector({}))


@pytest.mark.asyncio
async def test_handle_internal_fan_sensors_saves_config_and_returns_to_menu():
    """Submitting data should persist options and return to select_group."""

    flow = MagicMock()
    flow._config_entry = MagicMock(options={"sensor_control": {}})
    flow.hass = MagicMock()
    flow.hass.config_entries.async_update_entry = MagicMock()

    user_input = {
        "indoor_temperature_kind": "external",
        "indoor_temperature_entity": "sensor.indoor_temp",
        "indoor_humidity_kind": "internal",
        "indoor_humidity_entity": "sensor.indoor_hum",
        "indoor_humidity_spike_enabled": True,
        "indoor_humidity_spike_rise_percent": 12,
        "indoor_humidity_spike_window_minutes": 4,
        "outdoor_temperature_kind": "internal",
        "outdoor_humidity_kind": "external",
        "outdoor_humidity_entity": "sensor.out_hum",
        "co2_kind": "none",
        "indoor_abs_humidity_temperature_kind": "internal",
        "indoor_abs_humidity_humidity_kind": "none",
        "outdoor_abs_humidity_temperature_kind": "internal",
        "outdoor_abs_humidity_humidity_kind": "none",
    }

    with (
        patch(
            "custom_components.ramses_extras.framework.helpers.config.migration.get_migrated_feature_section",
            return_value={"devices": {}},
        ) as mock_get_section,
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow._persist_sensor_control_section"
        ) as mock_persist,
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow.async_step_sensor_control_config",
            AsyncMock(return_value={"type": "form"}),
        ) as mock_async_step,
    ):
        result = await handle_internal_fan_sensors(
            flow,
            "32:123456",
            {},
            {},
            user_input,
        )

    mock_get_section.assert_called_once()
    mock_persist.assert_called_once()
    assert flow._sensor_control_group_stage == "select_group"
    mock_async_step.assert_awaited_once()
    assert result == mock_async_step.return_value


@pytest.mark.asyncio
async def test_handle_internal_fan_sensors_displays_form_when_no_input():
    """When no user input is provided, the form should be shown."""

    flow = MagicMock()
    flow.async_show_form = MagicMock(return_value={"type": "form"})
    flow._config_entry = MagicMock(options={})
    flow.hass = MagicMock()

    device_sources = {
        "indoor_temperature": {"kind": "external", "entity_id": "sensor.temp"},
        "indoor_humidity": {"kind": "internal", "spike_enabled": True},
    }
    device_abs_inputs = {
        "indoor_abs_humidity": {
            "temperature": {"kind": "internal"},
            "humidity": {"kind": "external", "entity_id": "sensor.rh"},
        }
    }

    result = await handle_internal_fan_sensors(
        flow,
        "32:123456",
        device_sources,
        device_abs_inputs,
        None,
    )

    flow.async_show_form.assert_called_once()
    call_kwargs = flow.async_show_form.call_args.kwargs
    assert call_kwargs["step_id"] == "feature_config"
    assert "data_schema" in call_kwargs
    assert result == flow.async_show_form.return_value


@pytest.mark.asyncio
async def test_handle_internal_fan_sensors_persists_comfort_temp_entity():
    """comfort_temp_entity is persisted to device_config when submitted."""

    flow = MagicMock()
    flow._config_entry = MagicMock(options={"sensor_control": {}})
    flow.hass = MagicMock()
    flow.hass.config_entries.async_update_entry = MagicMock()

    user_input = {
        "indoor_temperature_kind": "internal",
        "indoor_humidity_kind": "internal",
        "indoor_humidity_spike_enabled": False,
        "indoor_humidity_spike_rise_percent": 10,
        "indoor_humidity_spike_window_minutes": 5,
        "outdoor_temperature_kind": "internal",
        "outdoor_humidity_kind": "internal",
        "co2_kind": "internal",
        "indoor_abs_humidity_temperature_kind": "internal",
        "indoor_abs_humidity_humidity_kind": "none",
        "outdoor_abs_humidity_temperature_kind": "internal",
        "outdoor_abs_humidity_humidity_kind": "none",
        "comfort_temp_kind": "external",
        "comfort_temp_entity": "input_number.my_comfort",
    }

    persisted_section: dict = {}

    def capture_persist(_flow, _options, section):
        persisted_section.update(section)

    with (
        patch(
            "custom_components.ramses_extras.framework.helpers.config.migration.get_migrated_feature_section",
            return_value={"devices": {}},
        ),
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow._persist_sensor_control_section",
            side_effect=capture_persist,
        ),
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow.async_step_sensor_control_config",
            AsyncMock(return_value={"type": "form"}),
        ),
    ):
        await handle_internal_fan_sensors(flow, "32:123456", {}, {}, user_input)

    devices = persisted_section.get("devices", {})
    device_config = devices.get("32:123456", {})
    assert device_config.get("comfort_temp_entity") == "input_number.my_comfort"


@pytest.mark.asyncio
async def test_handle_internal_fan_sensors_clears_comfort_temp_entity():
    """comfort_temp_entity is removed when kind is set to none."""

    flow = MagicMock()
    flow._config_entry = MagicMock(options={"sensor_control": {}})
    flow.hass = MagicMock()
    flow.hass.config_entries.async_update_entry = MagicMock()

    user_input = {
        "indoor_temperature_kind": "internal",
        "indoor_humidity_kind": "internal",
        "indoor_humidity_spike_enabled": False,
        "indoor_humidity_spike_rise_percent": 10,
        "indoor_humidity_spike_window_minutes": 5,
        "outdoor_temperature_kind": "internal",
        "outdoor_humidity_kind": "internal",
        "co2_kind": "internal",
        "indoor_abs_humidity_temperature_kind": "internal",
        "indoor_abs_humidity_humidity_kind": "none",
        "outdoor_abs_humidity_temperature_kind": "internal",
        "outdoor_abs_humidity_humidity_kind": "none",
        "comfort_temp_kind": "none",
        "comfort_temp_entity": "input_number.my_comfort",
    }

    persisted_section: dict = {}

    def capture_persist(_flow, _options, section):
        persisted_section.update(section)

    with (
        patch(
            "custom_components.ramses_extras.framework.helpers.config.migration.get_migrated_feature_section",
            return_value={"devices": {}},
        ),
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow._persist_sensor_control_section",
            side_effect=capture_persist,
        ),
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow.async_step_sensor_control_config",
            AsyncMock(return_value={"type": "form"}),
        ),
    ):
        await handle_internal_fan_sensors(flow, "32:123456", {}, {}, user_input)

    devices = persisted_section.get("devices", {})
    device_config = devices.get("32:123456", {})
    assert "comfort_temp_entity" not in device_config


@pytest.mark.asyncio
async def test_handle_internal_fan_sensors_form_has_comfort_temp_field():
    """The form schema includes comfort_temp_entity field."""

    flow = MagicMock()
    flow.async_show_form = MagicMock(return_value={"type": "form"})
    flow._config_entry = MagicMock(options={})
    flow.hass = MagicMock()

    device_section = {"comfort_temp_entity": "input_number.existing"}

    await handle_internal_fan_sensors(
        flow,
        "32:123456",
        {},
        {},
        None,
        device_section=device_section,
    )

    flow.async_show_form.assert_called_once()
    call_kwargs = flow.async_show_form.call_args.kwargs
    schema = call_kwargs["data_schema"]
    # The schema should have comfort_temp_kind and comfort_temp_entity fields
    assert "comfort_temp_kind" in schema.schema
    assert "comfort_temp_entity" in schema.schema


@pytest.mark.asyncio
async def test_handle_internal_fan_sensors_preserves_external_abs_selection():
    """Selecting 'external_abs' for abs humidity temperature must be saved.

    Regression test for issue 126: ``handle_internal_fan_sensors`` was
    using ``_source_from_input`` to save abs humidity config, which only
    handles 'internal'/'external'/'none' kinds.  The abs humidity form
    offers 'external_temp' and 'external_abs' kinds, which were silently
    reset to 'internal' — wiping the user's selection.
    """
    flow = MagicMock()
    flow._config_entry = MagicMock(options={"sensor_control": {}})
    flow.hass = MagicMock()
    flow.hass.config_entries.async_update_entry = MagicMock()

    user_input = {
        "indoor_temperature_kind": "internal",
        "indoor_humidity_kind": "internal",
        "indoor_humidity_spike_enabled": False,
        "indoor_humidity_spike_rise_percent": 10,
        "indoor_humidity_spike_window_minutes": 5,
        "outdoor_temperature_kind": "internal",
        "outdoor_humidity_kind": "internal",
        "co2_kind": "none",
        # Indoor: external_abs — direct absolute humidity entity
        "indoor_abs_humidity_temperature_kind": "external_abs",
        "indoor_abs_humidity_temperature_entity": "sensor.my_abs_humidity",
        "indoor_abs_humidity_humidity_kind": "internal",
        # Outdoor: external_temp + external RH → derived
        "outdoor_abs_humidity_temperature_kind": "external_temp",
        "outdoor_abs_humidity_temperature_entity": "sensor.outdoor_temp",
        "outdoor_abs_humidity_humidity_kind": "external",
        "outdoor_abs_humidity_humidity_entity": "sensor.outdoor_hum",
    }

    persisted_section: dict = {}

    def _persist_side_effect(_flow, _options, section):
        persisted_section.update(deepcopy(section))

    with (
        patch(
            "custom_components.ramses_extras.framework.helpers.config.migration.get_migrated_feature_section",
            return_value={"devices": {}},
        ),
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow._persist_sensor_control_section",
            side_effect=_persist_side_effect,
        ),
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow.async_step_sensor_control_config",
            AsyncMock(return_value={"type": "form"}),
        ),
    ):
        await handle_internal_fan_sensors(flow, "32:123456", {}, {}, user_input)

    devices = persisted_section.get("devices", {})
    device_config = devices.get("32:123456", {})
    abs_inputs = device_config.get("abs_humidity_inputs", {})

    # Indoor: external_abs must be preserved (not reset to internal)
    indoor = abs_inputs.get("indoor_abs_humidity", {})
    assert indoor["temperature"] == {
        "kind": "external_abs",
        "entity_id": "sensor.my_abs_humidity",
    }
    # When external_abs is selected, humidity is forced to none
    assert indoor["humidity"] == {"kind": "none"}

    # Outdoor: external_temp must be preserved (not reset to internal)
    outdoor = abs_inputs.get("outdoor_abs_humidity", {})
    assert outdoor["temperature"] == {
        "kind": "external_temp",
        "entity_id": "sensor.outdoor_temp",
    }
    assert outdoor["humidity"] == {
        "kind": "external",
        "entity_id": "sensor.outdoor_hum",
    }


@pytest.mark.asyncio
async def test_handle_internal_fan_sensors_persists_internal_supply():
    """'internal_supply' for outdoor abs temperature must be saved.

    Units like Orcon measure the reported "outdoor" RH in the supply
    duct, so the pairing must be preserved through the combined form.
    """
    flow = MagicMock()
    flow._config_entry = MagicMock(options={"sensor_control": {}})
    flow.hass = MagicMock()
    flow.hass.config_entries.async_update_entry = MagicMock()

    user_input = {
        "indoor_temperature_kind": "internal",
        "indoor_humidity_kind": "internal",
        "indoor_humidity_spike_enabled": False,
        "indoor_humidity_spike_rise_percent": 10,
        "indoor_humidity_spike_window_minutes": 5,
        "outdoor_temperature_kind": "internal",
        "outdoor_humidity_kind": "internal",
        "co2_kind": "none",
        "indoor_abs_humidity_temperature_kind": "internal",
        "indoor_abs_humidity_humidity_kind": "internal",
        "outdoor_abs_humidity_temperature_kind": "internal_supply",
        "outdoor_abs_humidity_humidity_kind": "internal",
    }

    persisted_section: dict = {}

    def _persist_side_effect(_flow, _options, section):
        persisted_section.update(deepcopy(section))

    with (
        patch(
            "custom_components.ramses_extras.framework.helpers.config.migration.get_migrated_feature_section",
            return_value={"devices": {}},
        ),
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow._persist_sensor_control_section",
            side_effect=_persist_side_effect,
        ),
        patch(
            "custom_components.ramses_extras.features.sensor_control.config_flow.async_step_sensor_control_config",
            AsyncMock(return_value={"type": "form"}),
        ),
    ):
        await handle_internal_fan_sensors(flow, "32:123456", {}, {}, user_input)

    devices = persisted_section.get("devices", {})
    device_config = devices.get("32:123456", {})
    abs_inputs = device_config.get("abs_humidity_inputs", {})

    outdoor = abs_inputs.get("outdoor_abs_humidity", {})
    assert outdoor["temperature"] == {"kind": "internal_supply"}
    assert outdoor["humidity"] == {"kind": "internal"}

    # Indoor stays untouched by the outdoor-only option
    indoor = abs_inputs.get("indoor_abs_humidity", {})
    assert indoor["temperature"] == {"kind": "internal"}
