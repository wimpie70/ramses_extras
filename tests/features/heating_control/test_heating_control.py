"""Tests for the Heating Control feature: its options step and its setup."""

import json
from pathlib import Path
from types import SimpleNamespace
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
)
from custom_components.ramses_extras.features.heating_control.systems_tree import (
    heating_status,
)

# The page, the card, the dashboard and the schedules. By name: they are
# saved like this.
PAGE, CARD, DASHBOARD, SCHEDULES = PARTS = (
    "heating_control_page",
    "ramses_rf_ui_card",
    "heating_control_dashboard",
    "heating_control_schedules",
)


def _flow(options: dict[str, object]) -> MagicMock:
    """Return an options flow mock whose entry has the options."""
    flow = MagicMock()
    flow._config_entry.options = options
    flow.async_step_main_menu = AsyncMock(return_value={"menu": True})
    flow.async_show_form.side_effect = lambda **kw: {"form": kw}
    return flow


async def test_step_shows_what_is_saved() -> None:
    # Arrange: all on until the user says so, each by itself
    for options in (
        {},
        *({part: False} for part in PARTS),
        dict.fromkeys(PARTS, False),
    ):
        flow = _flow(options)

        # Act
        result = await async_step_heating_control_config(flow, None)

        # Assert
        form = result["form"]
        assert form["step_id"] == "feature_heating_control"
        assert form["data_schema"]({}) == dict.fromkeys(PARTS, True) | options
        assert "Heating Configuration" in form["description_placeholders"]["info"]
        flow._refresh_config_entry.assert_called_once_with(flow.hass)


async def test_step_saves_and_returns_to_the_menu() -> None:
    # Arrange
    for off in PARTS:
        chosen = {part: part != off for part in PARTS}
        flow = _flow({"other": 1})

        # Act
        result = await async_step_heating_control_config(flow, chosen)

        # Assert: other options kept
        assert result == {"menu": True}
        flow.hass.config_entries.async_update_entry.assert_called_once_with(
            flow._config_entry,
            options={"other": 1, **chosen},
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
    await flow.async_step_feature_heating_control({CARD: False})

    # Assert
    assert form["step_id"] == "feature_heating_control"
    assert form["data_schema"]({}) == dict.fromkeys(PARTS, True)
    hass.config_entries.async_update_entry.assert_called_once_with(
        entry, options={PAGE: True, CARD: False, DASHBOARD: True, SCHEDULES: True}
    )


def test_the_texts() -> None:
    # Arrange
    root = Path(heating_control.__file__).parents[2] / "translations"

    for language in ("en", "nl"):
        # Act
        text = (root / f"{language}.json").read_text(encoding="utf-8")
        steps = json.loads(text)["options"]["step"]

        # Assert: also in the menu, and nothing is left of the page itself
        settings = steps["feature_heating_control"]["data"]
        assert tuple(settings) == PARTS
        # What is asked when it is turned on has the same words
        sections = steps["features"]["sections"]
        assert sections["heating_control"]["data"] == settings
        menu = steps["main_menu"]["menu_options"]
        assert menu["feature_heating_control"].endswith(": Heating Configuration")
        assert "ramses_rf_ui_sidebar" not in text
        assert "feature_ramses_rf_ui" not in text


def test_the_feature() -> None:
    # Act
    feature = heating_control.create_heating_control_feature(MagicMock(), MagicMock())

    # Assert
    assert feature == {"feature_name": DOMAIN}
    assert FEATURE_DEFINITION["feature_id"] == DOMAIN
    assert AVAILABLE_FEATURES[DOMAIN]["name"] == "Heating Configuration"


def test_the_tree_names_the_schedules_while_they_are_on() -> None:
    # Arrange
    www = Path(heating_control.__file__).parent / "www" / DOMAIN
    for options, page, schedules in (
        ({}, True, True),
        ({SCHEDULES: False}, True, False),
        ({PAGE: False}, False, True),
    ):
        entry = SimpleNamespace(options=options)
        hass = SimpleNamespace(data={"ramses_extras": {"config_entry": entry}})

        # Act
        status = heating_status(hass)  # type: ignore[arg-type]

        # Assert: a module of this feature, that the card can load
        assert status["heating_enabled"] is page
        if not schedules:
            assert status["schedules"] is None
            continue
        assert status["schedules"]["feature_id"] == DOMAIN
        assert (www / status["schedules"]["module"]).is_file()
    # Without the feature there are none either
    disabled = FEATURE_DEFINITION["systems_tree_disabled"]
    assert disabled == {
        "heating_enabled": False,
        "heating_overview": None,
        "schedules": None,
    }


def test_the_tree_names_the_overview_while_the_page_is_on() -> None:
    # Arrange
    www = Path(heating_control.__file__).parent / "www" / DOMAIN
    for options, page in (({}, True), ({PAGE: False}, False), ({CARD: False}, True)):
        entry = SimpleNamespace(options=options)
        hass = SimpleNamespace(data={"ramses_extras": {"config_entry": entry}})

        # Act
        status = heating_status(hass)  # type: ignore[arg-type]

        # Assert: a module of this feature, that the panel can load
        if not page:
            assert status["heating_overview"] is None
            continue
        assert status["heating_overview"]["feature_id"] == DOMAIN
        assert (www / status["heating_overview"]["module"]).is_file()
