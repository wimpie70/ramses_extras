"""Tests for temp_control fan-first per-device config flow."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.ramses_extras.features.temp_control.config_flow import (
    _get_device_settings_defaults,
    _persist_temp_control_settings,
    async_step_temp_control_config,
)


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
    flow._tempctrl_stage = None
    flow._tempctrl_fan = None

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


class TestDeviceSettingsDefaults:
    def test_defaults_when_unset(self, mock_flow):
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["comfort_delta_activate"] == 1.0
        assert defaults["comfort_delta_deactivate"] == 0.5
        assert defaults["min_outdoor_temp"] == 10.0
        assert defaults["default_desired_speed"] == "high"
        assert defaults["dewpoint_guard_enabled"] is False

    def test_per_device_values_win(self, mock_flow):
        mock_flow._config_entry.options = {
            "temp_control": {
                "32_153289": {"comfort_delta_activate": 2.0, "min_supply_temp": 7.0}
            }
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["comfort_delta_activate"] == 2.0
        assert defaults["min_supply_temp"] == 7.0

    def test_global_fallback_for_pre_migration(self, mock_flow):
        mock_flow._config_entry.options = {
            "temp_control": {"comfort_delta_activate": 2.5}
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["comfort_delta_activate"] == 2.5

    def test_canonical_store(self, mock_flow):
        mock_flow._config_entry.options = {
            "ramses_extras": {
                "features": {"temp_control": {"32_153289": {"min_outdoor_temp": 5.0}}}
            }
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["min_outdoor_temp"] == 5.0


class TestPersistTempControlSettings:
    def test_writes_per_device_both_stores(self, mock_flow):
        _persist_temp_control_settings(
            mock_flow, "32:153289", {"comfort_delta_activate": 2.0}
        )
        opts = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        assert opts["temp_control"]["32_153289"]["comfort_delta_activate"] == 2.0
        canonical = opts["ramses_extras"]["features"]["temp_control"]
        assert canonical["32_153289"]["comfort_delta_activate"] == 2.0

    def test_preserves_other_devices_and_keys(self, mock_flow):
        mock_flow._config_entry.options = {
            "temp_control": {
                "32_153289": {"desired_speed": "low"},
                "32_999999": {"comfort_delta_activate": 1.5},
            }
        }
        _persist_temp_control_settings(
            mock_flow, "32:153289", {"comfort_delta_activate": 2.0}
        )
        opts = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        # entity-written state survives
        assert opts["temp_control"]["32_153289"]["desired_speed"] == "low"
        assert opts["temp_control"]["32_153289"]["comfort_delta_activate"] == 2.0
        assert opts["temp_control"]["32_999999"]["comfort_delta_activate"] == 1.5

    def test_persist_calls_refresh(self, mock_flow):
        _persist_temp_control_settings(mock_flow, "32:153289", {})
        mock_flow._refresh_config_entry.assert_called()


class TestTempFanFirstFlow:
    async def test_single_fan_skips_picker(self, mock_flow):
        mock_flow._tempctrl_stage = None
        await async_step_temp_control_config(mock_flow, None)

        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        keys = {str(k) for k in schema.schema}
        assert {
            "enabled",
            "comfort_delta_activate",
            "min_outdoor_temp",
            "default_desired_speed",
            "dewpoint_guard_enabled",
            "min_supply_temp",
        } <= keys
        assert mock_flow._tempctrl_fan == "32:153289"

    async def test_multi_fan_shows_picker_first(self, mock_flow):
        helper = mock_flow._get_config_flow_helper()
        helper.get_devices_for_feature_selection.return_value = [
            {"id": "32:153289"},
            {"id": "32:999999"},
        ]
        mock_flow._tempctrl_stage = None
        await async_step_temp_control_config(mock_flow, None)

        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        keys = {str(k) for k in schema.schema}
        assert keys == {"fan"}

    async def test_submit_persists_per_device_and_enables(self, mock_flow):
        mock_flow._tempctrl_stage = "settings"
        mock_flow._tempctrl_fan = "32:153289"

        await async_step_temp_control_config(
            mock_flow,
            {
                "enabled": True,
                "comfort_delta_activate": 2.0,
                "comfort_delta_deactivate": 1.0,
                "cooling_delta_activate": 1.5,
                "cooling_delta_deactivate": 0.8,
                "min_outdoor_temp": 12.0,
                "min_bypass_mode_interval_seconds": 240,
                "default_desired_speed": "low",
                "dewpoint_guard_enabled": True,
                "dewpoint_margin_c": 1.5,
                "supply_cooler_delta_activate": 1.2,
                "supply_cooler_delta_deactivate": 0.6,
                "min_supply_temp": 8.0,
            },
        )

        helper = mock_flow._get_config_flow_helper()
        assert "32:153289" in helper._enabled
        opts = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        dev = opts["temp_control"]["32_153289"]
        assert dev["comfort_delta_activate"] == 2.0
        assert dev["min_outdoor_temp"] == 12.0
        assert dev["default_desired_speed"] == "low"
        assert dev["dewpoint_guard_enabled"] is True
        assert dev["min_supply_temp"] == 8.0

    async def test_disable_does_not_disturb_other_fan(self, mock_flow):
        helper = mock_flow._get_config_flow_helper()
        helper.get_devices_for_feature_selection.return_value = [
            {"id": "32:153289"},
            {"id": "32:999999"},
        ]
        helper._enabled = ["32:999999"]
        mock_flow._tempctrl_stage = "settings"
        mock_flow._tempctrl_fan = "32:153289"

        await async_step_temp_control_config(
            mock_flow,
            {
                "enabled": False,
                "comfort_delta_activate": 2.0,
                "comfort_delta_deactivate": 1.0,
                "cooling_delta_activate": 1.5,
                "cooling_delta_deactivate": 0.8,
                "min_outdoor_temp": 12.0,
                "min_bypass_mode_interval_seconds": 240,
                "default_desired_speed": "low",
                "dewpoint_guard_enabled": False,
                "dewpoint_margin_c": 1.5,
                "supply_cooler_delta_activate": 1.2,
                "supply_cooler_delta_deactivate": 0.6,
                "min_supply_temp": 8.0,
            },
        )
        assert "32:999999" in helper._enabled
        assert "32:153289" not in helper._enabled
