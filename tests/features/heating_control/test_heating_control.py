"""Tests for the Heating Control feature: its options step and its setup."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from custom_components.ramses_extras.config_flow import RamsesExtrasOptionsFlowHandler
from custom_components.ramses_extras.const import AVAILABLE_FEATURES
from custom_components.ramses_extras.features import heating_control
from custom_components.ramses_extras.features.heating_control.config_flow import (
    async_step_heating_control_config,
)
from custom_components.ramses_extras.features.heating_control.const import (
    DOMAIN,
    FEATURE_DEFINITION,
    OPT_CARD,
)
from custom_components.ramses_extras.features.ramses_rf_ui import const as rf_ui


def _flow(options: dict[str, object]) -> MagicMock:
    """Return an options flow mock whose entry has the options."""
    flow = MagicMock()
    flow._config_entry.options = options
    flow.async_step_main_menu = AsyncMock(return_value={"menu": True})
    flow.async_show_form.side_effect = lambda **kw: {"form": kw}
    return flow


async def test_step_shows_what_is_saved() -> None:
    # Arrange: on until the user says so
    for options, value in (({}, True), ({OPT_CARD: False}, False)):
        flow = _flow(options)

        # Act
        result = await async_step_heating_control_config(flow, None)

        # Assert
        form = result["form"]
        assert form["step_id"] == "feature_heating_control"
        assert form["data_schema"]({}) == {OPT_CARD: value}
        assert "Heating Control" in form["description_placeholders"]["info"]
        flow._refresh_config_entry.assert_called_once_with(flow.hass)


async def test_step_saves_and_returns_to_the_menu() -> None:
    # Arrange
    flow = _flow({"other": 1})

    # Act
    result = await async_step_heating_control_config(flow, {OPT_CARD: False})

    # Assert: other options kept
    assert result == {"menu": True}
    flow.hass.config_entries.async_update_entry.assert_called_once_with(
        flow._config_entry, options={"other": 1, OPT_CARD: False}
    )


async def test_step_without_refresh_helper() -> None:
    # Arrange
    flow = _flow({})
    flow._refresh_config_entry = None

    # Act
    result = await async_step_heating_control_config(flow, None)

    # Assert
    assert result["form"]["step_id"] == "feature_heating_control"


async def test_the_menu_entry_opens_and_saves_the_settings() -> None:
    # Arrange: the real options flow, with the entry that is picked in its menu
    hass = MagicMock()
    entry = MagicMock()
    entry.data = {"enabled_features": {"heating_control": True}}
    entry.options = {}
    hass.config_entries.async_get_entry.return_value = entry
    flow = RamsesExtrasOptionsFlowHandler(entry)
    flow.hass = hass

    # Act
    form = await flow.async_step_feature_heating_control()
    await flow.async_step_feature_heating_control({OPT_CARD: False})

    # Assert
    assert form["step_id"] == "feature_heating_control"
    assert form["data_schema"]({}) == {OPT_CARD: True}
    hass.config_entries.async_update_entry.assert_called_once_with(
        entry, options={OPT_CARD: False}
    )


def test_the_card_that_is_shown_is_the_one_that_is_switched() -> None:
    # The page and this feature each have the name of the option
    assert rf_ui.OPT_CARD == OPT_CARD


def test_the_texts() -> None:
    # Arrange
    root = Path(heating_control.__file__).parents[2] / "translations"

    for language in ("en", "nl"):
        # Act
        text = (root / f"{language}.json").read_text(encoding="utf-8")
        steps = json.loads(text)["options"]["step"]

        # Assert: also in the menu, and nothing is left of the page itself
        assert set(steps["feature_heating_control"]["data"]) == {OPT_CARD}
        menu = steps["main_menu"]["menu_options"]
        assert menu["feature_heating_control"].endswith(": Heating Control")
        assert "ramses_rf_ui_sidebar" not in text
        assert "feature_ramses_rf_ui" not in text


def test_the_feature() -> None:
    # Act
    feature = heating_control.create_heating_control_feature(MagicMock(), MagicMock())

    # Assert
    assert feature == {"feature_name": DOMAIN}
    assert FEATURE_DEFINITION["feature_id"] == DOMAIN
    assert AVAILABLE_FEATURES[DOMAIN]["name"] == "Heating Control"
