"""Tests for the Web Panel options step and feature setup."""

from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.ramses_extras.features import web_panel
from custom_components.ramses_extras.features.web_panel.config_flow import (
    async_step_web_panel_config,
)
from custom_components.ramses_extras.features.web_panel.const import (
    OPT_CARD,
    OPT_SIDEBAR,
)
from custom_components.ramses_extras.features.web_panel.layout import (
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
    result = await async_step_web_panel_config(flow, None)

    # Assert: the form, with the saved value and the default (on)
    form = result["form"]
    assert form["step_id"] == "feature_web_panel"
    assert form["data_schema"]({}) == {OPT_SIDEBAR: False, OPT_CARD: True}
    flow._refresh_config_entry.assert_called_once_with(flow.hass)


async def test_step_saves_switches_and_returns_to_menu() -> None:
    # Arrange
    flow = _flow({"other": 1})

    # Act
    result = await async_step_web_panel_config(
        flow, {OPT_SIDEBAR: False, OPT_CARD: True}
    )

    # Assert: other options kept
    assert result == {"menu": True}
    flow.hass.config_entries.async_update_entry.assert_called_once_with(
        flow._config_entry,
        options={"other": 1, OPT_SIDEBAR: False, OPT_CARD: True},
    )


async def test_step_without_refresh_helper() -> None:
    # Arrange
    flow = _flow({})
    flow._refresh_config_entry = None

    # Act
    result = await async_step_web_panel_config(flow, None)

    # Assert
    assert result["form"]["step_id"] == "feature_web_panel"


async def test_create_feature_loads_layout_and_starts_panel() -> None:
    # Arrange
    hass = MagicMock()
    hass.data = {}
    entry = MagicMock()
    layout = MagicMock()
    layout.async_load = AsyncMock()
    panel = MagicMock()
    panel.async_start = AsyncMock()

    # Act
    with (
        patch.object(web_panel, "PanelLayout", return_value=layout),
        patch.object(web_panel, "WebPanel", return_value=panel),
    ):
        result = await web_panel.create_web_panel_feature(hass, entry)

    # Assert: running, and both stopped on unload
    layout.async_load.assert_awaited_once()
    panel.async_start.assert_awaited_once()
    assert hass.data[LAYOUT_KEY] is layout
    assert result["web_panel"] is panel
    unloads = [c.args[0] for c in entry.async_on_unload.call_args_list]
    assert panel.async_stop in unloads
    for unload in unloads:
        if unload is not panel.async_stop:
            unload()
    assert LAYOUT_KEY not in hass.data
