"""Tests for the setup of the RAMSES RF UI feature."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ramses_extras.features import ramses_rf_ui
from custom_components.ramses_extras.features.ramses_rf_ui.layout import (
    DATA_KEY as LAYOUT_KEY,
)


@pytest.mark.parametrize("heating", [True, False])
async def test_create_feature_starts_all_with_the_heating_on_or_off(
    heating: bool,
) -> None:
    # Arrange
    hass = MagicMock()
    hass.data = {}
    entry = MagicMock()
    entry.data = {"enabled_features": {"heating_control": heating}}
    layout = MagicMock()
    layout.async_load = AsyncMock()
    feed = MagicMock()
    feed.async_start = AsyncMock()
    panel = MagicMock()
    panel.async_start = AsyncMock()

    # Act
    with (
        patch.object(ramses_rf_ui, "PanelLayout", return_value=layout),
        patch.object(ramses_rf_ui, "FakedSensorFeed", return_value=feed),
        patch.object(ramses_rf_ui, "RamsesRfUi", return_value=panel),
    ):
        result = await ramses_rf_ui.create_ramses_rf_ui_feature(hass, entry)

    # Assert: running, and all stopped on unload
    layout.async_load.assert_awaited_once()
    feed.async_start.assert_awaited_once()
    panel.async_start.assert_awaited_once()
    assert hass.data[LAYOUT_KEY] is layout
    assert result["ramses_rf_ui"] is panel
    unloads = [c.args[0] for c in entry.async_on_unload.call_args_list]
    assert panel.async_stop in unloads
    assert feed.async_stop in unloads
    for unload in unloads:
        if unload is not panel.async_stop:
            unload()
    assert LAYOUT_KEY not in hass.data
