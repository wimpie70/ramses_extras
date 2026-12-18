"""Tests for the humidity_control config flow overrun settings."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.ramses_extras.features.humidity_control.config_flow import (
    _get_device_settings_defaults,
    _persist_overrun_settings,
    async_step_humidity_control_config,
)


@pytest.fixture
def mock_flow():
    """Create a mock flow object with the needed attributes."""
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

    helper = MagicMock()
    helper.restore_matrix_state = MagicMock()
    helper.get_devices_for_feature_selection = MagicMock(
        return_value=[{"id": "32:153289"}]
    )
    # Stateful enablement: set_enabled_devices_for_feature writes through
    helper._enabled = ["32:153289"]
    helper.get_enabled_devices_for_feature = MagicMock(
        side_effect=lambda fid: list(helper._enabled)
    )

    def _set_enabled(fid, devices):
        helper._enabled = list(devices)

    helper.set_enabled_devices_for_feature = MagicMock(side_effect=_set_enabled)
    helper.get_feature_device_matrix_state = MagicMock(return_value={})
    flow._get_config_flow_helper.return_value = helper

    return flow


class TestDeviceOverrunDefaults:
    """Reading defaults must use the same keys the entities write."""

    def test_defaults_when_unset(self, mock_flow):
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["overrun_minutes"] == 0
        assert defaults["overrun_speed"] == "medium"

    def test_defaults_from_legacy_store(self, mock_flow):
        mock_flow._config_entry.options = {
            "humidity_control": {
                "32_153289": {"overrun_minutes": 15, "overrun_speed": "low"}
            }
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["overrun_minutes"] == 15
        assert defaults["overrun_speed"] == "low"

    def test_defaults_from_canonical_store(self, mock_flow):
        mock_flow._config_entry.options = {
            "ramses_extras": {
                "features": {
                    "humidity_control": {
                        "32_153289": {"overrun_minutes": 30, "overrun_speed": "low"}
                    }
                }
            }
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["overrun_minutes"] == 30
        assert defaults["overrun_speed"] == "low"


class TestPersistOverrunSettings:
    """Writes must land in the same keys the entities use (both stores)."""

    def test_writes_both_stores(self, mock_flow):
        _persist_overrun_settings(
            mock_flow, "32:153289", {"overrun_minutes": 20.0, "overrun_speed": "low"}
        )

        mock_flow.hass.config_entries.async_update_entry.assert_called_once()
        options = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        assert options["humidity_control"]["32_153289"]["overrun_minutes"] == 20.0
        assert options["humidity_control"]["32_153289"]["overrun_speed"] == "low"
        canonical = options["ramses_extras"]["features"]["humidity_control"]
        assert canonical["32_153289"]["overrun_minutes"] == 20.0
        assert canonical["32_153289"]["overrun_speed"] == "low"

    def test_preserves_other_keys(self, mock_flow):
        mock_flow._config_entry.options = {
            "humidity_control": {
                "32_153289": {"relative_humidity_minimum": 40, "overrun_minutes": 5}
            }
        }
        _persist_overrun_settings(mock_flow, "32:153289", {"overrun_minutes": 25.0})

        options = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        device_cfg = options["humidity_control"]["32_153289"]
        assert device_cfg["overrun_minutes"] == 25.0
        assert device_cfg["relative_humidity_minimum"] == 40


class TestHumidityControlConfigStep:
    """Menu behaviour of the config step."""

    def _multi_fan(self, mock_flow):
        helper = mock_flow._get_config_flow_helper()
        helper.get_devices_for_feature_selection.return_value = [
            {"id": "32:153289"},
            {"id": "32:999999"},
        ]
        mock_flow._extract_device_id = MagicMock(side_effect=lambda dev: dev.get("id"))

    async def test_single_fan_skips_picker_and_shows_settings(self, mock_flow):
        """With one fan the first render is already the settings form."""
        mock_flow._humidity_stage = None
        await async_step_humidity_control_config(mock_flow, None)

        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        keys = {str(k) for k in schema.schema}
        assert {"enabled", "overrun_minutes", "overrun_speed"} <= keys
        assert mock_flow._humidity_fan == "32:153289"

    async def test_settings_submit_persists_and_finishes(self, mock_flow):
        mock_flow._humidity_stage = "settings"
        mock_flow._humidity_fan = "32:153289"

        await async_step_humidity_control_config(
            mock_flow,
            {"enabled": True, "overrun_minutes": 15, "overrun_speed": "low"},
        )

        options = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        device_cfg = options["humidity_control"]["32_153289"]
        assert device_cfg["overrun_minutes"] == 15.0
        assert device_cfg["overrun_speed"] == "low"
        canonical = options["ramses_extras"]["features"]["humidity_control"]
        assert canonical["32_153289"]["overrun_minutes"] == 15.0
        mock_flow._show_matrix_based_confirmation.assert_called_once()
        assert mock_flow._humidity_stage is None

    async def test_disable_toggle_removes_fan_from_enabled(self, mock_flow):
        mock_flow._humidity_stage = "settings"
        mock_flow._humidity_fan = "32:153289"

        await async_step_humidity_control_config(
            mock_flow,
            {"enabled": False, "overrun_minutes": 15, "overrun_speed": "low"},
        )

        helper = mock_flow._get_config_flow_helper()
        helper.set_enabled_devices_for_feature.assert_called_with(
            "humidity_control", []
        )

    async def test_multi_fan_first_render_is_picker(self, mock_flow):
        self._multi_fan(mock_flow)
        mock_flow._humidity_stage = None

        await async_step_humidity_control_config(mock_flow, None)

        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        assert any(str(k) == "fan" for k in schema.schema)

    async def test_multi_fan_settings_return_to_picker(self, mock_flow):
        self._multi_fan(mock_flow)
        helper = mock_flow._get_config_flow_helper()
        helper._enabled = ["32:153289", "32:999999"]
        mock_flow._humidity_stage = "settings"
        mock_flow._humidity_fan = "32:153289"

        await async_step_humidity_control_config(
            mock_flow,
            {"enabled": True, "overrun_minutes": 10, "overrun_speed": "medium"},
        )

        # back at the picker, not the confirmation
        assert mock_flow._humidity_stage == "pick_fan"
        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        assert any(str(k) == "fan" for k in schema.schema)

    async def test_picker_done_finishes_without_settings(self, mock_flow):
        self._multi_fan(mock_flow)
        helper = mock_flow._get_config_flow_helper()
        helper._enabled = ["32:153289", "32:999999"]
        mock_flow._humidity_stage = "pick_fan"

        await async_step_humidity_control_config(mock_flow, {"fan": "done"})

        mock_flow._show_matrix_based_confirmation.assert_called_once()
        mock_flow.hass.config_entries.async_update_entry.assert_not_called()

    async def test_no_fans_finishes_immediately(self, mock_flow):
        helper = mock_flow._get_config_flow_helper()
        helper.get_devices_for_feature_selection.return_value = []
        mock_flow._humidity_stage = None

        await async_step_humidity_control_config(mock_flow, None)

        mock_flow._show_matrix_based_confirmation.assert_called_once()

    async def test_settings_defaults_reflect_stored_values(self, mock_flow):
        mock_flow._config_entry.options = {
            "humidity_control": {
                "32_153289": {"overrun_minutes": 20, "overrun_speed": "low"}
            }
        }
        mock_flow._humidity_stage = "settings"
        mock_flow._humidity_fan = "32:153289"

        await async_step_humidity_control_config(mock_flow, None)

        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        defaults = {str(k): k.default() for k in schema.schema}
        assert defaults["overrun_minutes"] == 20
        assert defaults["overrun_speed"] == "low"
        assert defaults["enabled"] is True

    async def test_enable_toggle_preserves_other_enabled_fans(self, mock_flow):
        """Enabling one fan must not drop another fan's enablement."""
        self._multi_fan(mock_flow)
        helper = mock_flow._get_config_flow_helper()
        helper._enabled = ["32:999999"]
        mock_flow._humidity_stage = "settings"
        mock_flow._humidity_fan = "32:153289"

        await async_step_humidity_control_config(
            mock_flow,
            {"enabled": True, "overrun_minutes": 10, "overrun_speed": "medium"},
        )

        helper.set_enabled_devices_for_feature.assert_called_with(
            "humidity_control", ["32:153289", "32:999999"]
        )


class TestSpikeDefaults:
    """Spike defaults: new location first, deprecated sensor_control fallback
    for pre-migration configs (issue 365)."""

    def test_spike_defaults_when_unset(self, mock_flow):
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["spike_enabled"] is False
        assert defaults["spike_rise_percent"] == 10.0
        assert defaults["spike_window_minutes"] == 5
        assert defaults["spike_ignore_outdoor"] is False

    def test_spike_defaults_from_humidity_section(self, mock_flow):
        mock_flow._config_entry.options = {
            "humidity_control": {
                "32_153289": {
                    "spike_enabled": True,
                    "spike_rise_percent": 22.0,
                    "spike_window_minutes": 7,
                    "spike_ignore_outdoor": True,
                }
            }
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["spike_enabled"] is True
        assert defaults["spike_rise_percent"] == 22.0
        assert defaults["spike_window_minutes"] == 7
        assert defaults["spike_ignore_outdoor"] is True

    def test_spike_defaults_fallback_to_deprecated_sensor_control(self, mock_flow):
        """Pre-migration configs still surface their values in the form."""
        mock_flow._config_entry.options = {
            "ramses_extras": {
                "features": {
                    "sensor_control": {
                        "devices": {
                            "32:153289": {
                                "sources": {
                                    "indoor_humidity": {
                                        "kind": "internal",
                                        "spike_enabled": True,
                                        "spike_rise_percent": 18.0,
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["spike_enabled"] is True
        assert defaults["spike_rise_percent"] == 18.0
        # untouched keys fall back to defaults, not deprecated noise
        assert defaults["spike_window_minutes"] == 5

    def test_new_location_wins_over_deprecated(self, mock_flow):
        mock_flow._config_entry.options = {
            "humidity_control": {"32_153289": {"spike_rise_percent": 30.0}},
            "ramses_extras": {
                "features": {
                    "sensor_control": {
                        "devices": {
                            "32:153289": {
                                "sources": {
                                    "indoor_humidity": {"spike_rise_percent": 5.0}
                                }
                            }
                        }
                    }
                }
            },
        }
        defaults = _get_device_settings_defaults(mock_flow, "32:153289")
        assert defaults["spike_rise_percent"] == 30.0

    async def test_settings_schema_includes_spike_fields(self, mock_flow):
        mock_flow._humidity_stage = None
        await async_step_humidity_control_config(mock_flow, None)

        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        keys = {str(k) for k in schema.schema}
        assert {
            "spike_enabled",
            "spike_rise_percent",
            "spike_window_minutes",
            "spike_ignore_outdoor",
        } <= keys

    async def test_settings_submit_persists_spike_keys(self, mock_flow):
        mock_flow._humidity_stage = "settings"
        mock_flow._humidity_fan = "32:153289"
        helper = mock_flow._get_config_flow_helper()
        helper.get_enabled_devices_for_feature.return_value = ["32:153289"]

        await async_step_humidity_control_config(
            mock_flow,
            {
                "enabled": True,
                "overrun_minutes": 10,
                "overrun_speed": "medium",
                "spike_enabled": True,
                "spike_rise_percent": 20.0,
                "spike_window_minutes": 6,
                "spike_ignore_outdoor": True,
            },
        )

        options = mock_flow.hass.config_entries.async_update_entry.call_args.kwargs[
            "options"
        ]
        dev = options["humidity_control"]["32_153289"]
        assert dev["spike_enabled"] is True
        assert dev["spike_rise_percent"] == 20.0
        assert dev["spike_window_minutes"] == 6
        assert dev["spike_ignore_outdoor"] is True
