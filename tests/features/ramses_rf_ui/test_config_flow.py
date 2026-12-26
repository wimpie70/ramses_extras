"""Tests for the RAMSES RF UI options step and feature setup."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.ramses_extras.features import ramses_rf_ui
from custom_components.ramses_extras.features.ramses_rf_ui.config_flow import (
    async_step_ramses_rf_ui_config,
)
from custom_components.ramses_extras.features.ramses_rf_ui.const import (
    OPT_CARD,
    OPT_EXTRAS,
    OPT_SIDEBAR,
)
from custom_components.ramses_extras.features.ramses_rf_ui.layout import (
    DATA_KEY as LAYOUT_KEY,
)


def _flow(options: dict[str, object]) -> MagicMock:
    """Return an options flow mock whose entry has the options."""
    flow = MagicMock()
    flow._config_entry.options = options
    flow.async_step_main_menu = AsyncMock(return_value={"menu": True})
    flow.async_show_form.side_effect = lambda **kw: {"form": kw}
    return flow


async def test_step_shows_switches_with_current_values() -> None:
    # Arrange
    flow = _flow({OPT_SIDEBAR: False})

    # Act
    result = await async_step_ramses_rf_ui_config(flow, None)

    # Assert: the form, with the saved value and the defaults
    form = result["form"]
    assert form["step_id"] == "feature_ramses_rf_ui"
    assert form["data_schema"]({}) == {
        OPT_SIDEBAR: False,
        OPT_CARD: True,
        OPT_EXTRAS: False,
    }
    flow._refresh_config_entry.assert_called_once_with(flow.hass)


async def test_step_saves_switches_and_returns_to_menu() -> None:
    # Arrange
    flow = _flow({"other": 1})

    # Act
    result = await async_step_ramses_rf_ui_config(
        flow, {OPT_SIDEBAR: False, OPT_CARD: True, OPT_EXTRAS: True}
    )

    # Assert: other options kept
    assert result == {"menu": True}
    flow.hass.config_entries.async_update_entry.assert_called_once_with(
        flow._config_entry,
        options={
            "other": 1,
            OPT_SIDEBAR: False,
            OPT_CARD: True,
            OPT_EXTRAS: True,
        },
    )


def test_every_switch_has_its_text() -> None:
    # Arrange
    root = Path(ramses_rf_ui.__file__).parents[2] / "translations"

    for language in ("en", "nl"):
        text = (root / f"{language}.json").read_text(encoding="utf-8")

        # Act
        step = json.loads(text)["options"]["step"]["feature_ramses_rf_ui"]

        # Assert
        assert set(step["data"]) == {OPT_SIDEBAR, OPT_CARD, OPT_EXTRAS}


async def test_step_without_refresh_helper() -> None:
    # Arrange
    flow = _flow({})
    flow._refresh_config_entry = None

    # Act
    result = await async_step_ramses_rf_ui_config(flow, None)

    # Assert
    assert result["form"]["step_id"] == "feature_ramses_rf_ui"


async def test_create_feature_loads_layout_and_starts_panel() -> None:
    # Arrange
    hass = MagicMock()
    hass.data = {}
    entry = MagicMock()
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
