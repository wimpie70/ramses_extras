"""Tests for CO2 Control config flow."""

from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest

from custom_components.ramses_extras.features.co2_control.config_flow import (
    _get_device_settings_defaults,
    _persist_co2_control_settings,
    async_step_co2_control_config,
    async_validate_co2_config,
    get_co2_control_schema,
)


@pytest.fixture
def hass():
    """Mock Home Assistant instance."""
    hass = MagicMock()
    hass.states.get.return_value = MagicMock()
    return hass


def test_get_co2_control_schema(hass):
    """Test CO2 control schema generation."""
    schema = get_co2_control_schema(hass, "test_device")

    # Test default values
    assert schema({})["enabled"] is False
    assert schema({})["automation_enabled"] is False
    assert schema({})["default_threshold"] == 800
    assert schema({})["activation_hysteresis"] == 25
    assert schema({})["deactivation_hysteresis"] == -25

    # Test custom values
    data = {
        "enabled": True,
        "automation_enabled": True,
        "default_threshold": 1200,
        "activation_hysteresis": 150,
        "deactivation_hysteresis": -150,
    }
    result = schema(data)
    assert result["enabled"] is True
    assert result["automation_enabled"] is True
    assert result["default_threshold"] == 1200
    assert result["activation_hysteresis"] == 150
    assert result["deactivation_hysteresis"] == -150


def test_get_co2_control_schema_validation(hass):
    """Test CO2 control schema validation."""
    schema = get_co2_control_schema(hass, "test_device")

    # Test threshold validation
    with pytest.raises(probatio.Invalid):
        schema({"default_threshold": 300})  # Below min

    with pytest.raises(probatio.Invalid):
        schema({"default_threshold": 2500})  # Above max

    # Test activation hysteresis validation
    with pytest.raises(probatio.Invalid):
        schema({"activation_hysteresis": -10})  # Negative not allowed

    # Test deactivation hysteresis validation
    with pytest.raises(probatio.Invalid):
        schema({"deactivation_hysteresis": 10})  # Positive not allowed


@pytest.fixture
def mock_flow():
    """Mock flow object with the attributes the step function needs."""
    flow = MagicMock()
    flow.hass = MagicMock()
    flow._config_entry = MagicMock()
    flow._config_entry.options = {}
    flow._config_entry.data = {}
    flow._refresh_config_entry = MagicMock()
    flow._get_config_flow_helper = MagicMock()
    flow._get_persisted_matrix_state = MagicMock(return_value=None)
    flow._old_matrix_state = None
    flow._get_device_label = MagicMock(return_value="Test Fan")
    flow._extract_device_id = MagicMock(side_effect=lambda dev: dev.get("id"))
    flow._show_matrix_based_confirmation = AsyncMock(return_value=MagicMock())
    flow.async_show_form = MagicMock()
    flow._selected_feature = None
    flow._temp_matrix_state = None
    flow._co2_stage = None
    flow._co2_fan = None

    helper = MagicMock()
    helper.restore_matrix_state = MagicMock()
    helper.get_devices_for_feature_selection = MagicMock(
        return_value=[{"id": "32:153289"}]
    )
    helper._enabled = []
    helper.get_enabled_devices_for_feature = MagicMock(
        side_effect=lambda fid: list(helper._enabled)
    )

    def _set_enabled(fid, devices):
        helper._enabled = list(devices)

    helper.set_enabled_devices_for_feature = MagicMock(side_effect=_set_enabled)
    helper.get_feature_device_matrix_state = MagicMock(return_value={})
    flow._get_config_flow_helper.return_value = helper

    return flow


class TestCo2DeviceSettingsDefaults:
    def test_defaults_when_unset(self, mock_flow):
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["default_threshold"] == 800
        assert defaults["high_threshold"] == 1200
        assert defaults["priority_over_humidity"] is True

    def test_per_device_values(self, mock_flow):
        mock_flow._config_entry.options = {
            "co2_control": {
                "32_153289": {"default_threshold": 950, "high_threshold": 1400}
            }
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["default_threshold"] == 950
        assert defaults["high_threshold"] == 1400

    def test_global_fallback_for_pre_migration(self, mock_flow):
        mock_flow._config_entry.options = {"co2_control": {"default_threshold": 875}}
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["default_threshold"] == 875


class TestCo2PersistSettings:
    def test_writes_per_device_both_stores(self, mock_flow):
        _persist_co2_control_settings(
            mock_flow, "32:153289", {"default_threshold": 910}
        )
        options = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        assert options["co2_control"]["32_153289"]["default_threshold"] == 910
        canonical = options["ramses_extras"]["features"]["co2_control"]
        assert canonical["32_153289"]["default_threshold"] == 910

    def test_preserves_other_device_and_keys(self, mock_flow):
        mock_flow._config_entry.options = {
            "co2_control": {
                "32_153289": {"high_threshold": 1300},
                "32_999999": {"default_threshold": 700},
            }
        }
        _persist_co2_control_settings(
            mock_flow, "32:153289", {"default_threshold": 910}
        )
        options = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        assert options["co2_control"]["32_153289"]["high_threshold"] == 1300
        assert options["co2_control"]["32_999999"]["default_threshold"] == 700


class TestCo2FanFirstFlow:
    async def test_single_fan_skips_picker(self, mock_flow):
        mock_flow._co2_stage = None
        await async_step_co2_control_config(mock_flow, None)

        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        keys = {str(k) for k in schema.schema}
        assert {
            "enabled",
            "default_threshold",
            "high_threshold",
            "activation_hysteresis",
            "deactivation_hysteresis",
            "priority_over_humidity",
        } <= keys
        assert mock_flow._co2_fan == "32:153289"

    async def test_multi_fan_shows_picker_first(self, mock_flow):
        helper = mock_flow._get_config_flow_helper()
        helper.get_devices_for_feature_selection.return_value = [
            {"id": "32:153289"},
            {"id": "32:999999"},
        ]
        mock_flow._co2_stage = None
        await async_step_co2_control_config(mock_flow, None)

        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        keys = {str(k) for k in schema.schema}
        assert keys == {"fan"}

    async def test_submit_persists_and_enables(self, mock_flow):
        mock_flow._co2_stage = "settings"
        mock_flow._co2_fan = "32:153289"

        await async_step_co2_control_config(
            mock_flow,
            {
                "enabled": True,
                "default_threshold": 880,
                "high_threshold": 1350,
                "activation_hysteresis": 30,
                "deactivation_hysteresis": -30,
                "priority_over_humidity": False,
            },
        )

        helper = mock_flow._get_config_flow_helper()
        assert "32:153289" in helper._enabled
        options = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        dev = options["co2_control"]["32_153289"]
        assert dev["default_threshold"] == 880
        assert dev["high_threshold"] == 1350
        assert dev["priority_over_humidity"] is False

    async def test_disable_does_not_disturb_other_fan(self, mock_flow):
        helper = mock_flow._get_config_flow_helper()
        helper.get_devices_for_feature_selection.return_value = [
            {"id": "32:153289"},
            {"id": "32:999999"},
        ]
        helper._enabled = ["32:999999"]
        mock_flow._co2_stage = "settings"
        mock_flow._co2_fan = "32:153289"

        await async_step_co2_control_config(
            mock_flow,
            {
                "enabled": False,
                "default_threshold": 880,
                "high_threshold": 1350,
                "activation_hysteresis": 30,
                "deactivation_hysteresis": -30,
                "priority_over_humidity": True,
            },
        )
        assert "32:999999" in helper._enabled
        assert "32:153289" not in helper._enabled
