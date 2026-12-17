"""Tests for the humidity_control config flow overrun settings."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.ramses_extras.features.humidity_control.config_flow import (
    _get_device_overrun_defaults,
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
    helper.get_enabled_devices_for_feature = MagicMock(return_value=["32:153289"])
    helper.set_enabled_devices_for_feature = MagicMock()
    helper.get_feature_device_matrix_state = MagicMock(return_value={})
    flow._get_config_flow_helper.return_value = helper

    return flow


class TestDeviceOverrunDefaults:
    """Reading defaults must use the same keys the entities write."""

    def test_defaults_when_unset(self, mock_flow):
        defaults = _get_device_overrun_defaults(mock_flow, "32:153289")
        assert defaults["overrun_minutes"] == 0
        assert defaults["overrun_speed"] == "medium"

    def test_defaults_from_legacy_store(self, mock_flow):
        mock_flow._config_entry.options = {
            "humidity_control": {
                "32_153289": {"overrun_minutes": 15, "overrun_speed": "low"}
            }
        }
        defaults = _get_device_overrun_defaults(mock_flow, "32:153289")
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
        defaults = _get_device_overrun_defaults(mock_flow, "32:153289")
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
    """End-to-end step behaviour."""

    async def test_shows_form_with_device_fields(self, mock_flow):
        await async_step_humidity_control_config(mock_flow, None)

        mock_flow.async_show_form.assert_called_once()
        schema = mock_flow.async_show_form.call_args.kwargs["data_schema"]
        keys = {str(k) for k in schema.schema}
        assert "overrun_minutes_32_153289" in keys
        assert "overrun_speed_32_153289" in keys
        assert "enabled_devices" in keys

    async def test_submit_persists_per_device(self, mock_flow):
        await async_step_humidity_control_config(
            mock_flow,
            {
                "enabled_devices": ["32:153289"],
                "overrun_minutes_32_153289": 15,
                "overrun_speed_32_153289": "low",
            },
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
