"""Tests for the sidebar panel and dashboard card manager."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ramses_extras.features.heating_control.const import (
    CARD_FILE,
    DASHBOARD_FILE,
)
from custom_components.ramses_extras.features.ramses_rf_ui import panel
from custom_components.ramses_extras.features.ramses_rf_ui.const import (
    ICONS_FILE,
    PANEL_ELEMENT,
    PANEL_FILE,
    PANEL_TITLE,
    PANEL_URL_PATH,
    STATIC_BASE,
    STATIC_URL,
)
from custom_components.ramses_extras.features.ramses_rf_ui.panel import (
    DATA_STATIC_SERVED,
    RamsesRfUi,
    find_cc_entry,
    frontend_hash,
)

CARD_URL = f"{STATIC_BASE}/heating_card/frontend"
DASHBOARD_URL = f"{STATIC_BASE}/heating_dashboard/frontend"


@pytest.fixture(autouse=True)
def heating_panel_assets():
    """Patch the registry as if the heating feature definition is loaded."""
    assets = [
        {
            "feature_id": "heating_control",
            "module": CARD_FILE,
            "folder": "heating_card",
            "option": "ramses_rf_ui_card",
        },
        {
            "feature_id": "heating_control",
            "module": DASHBOARD_FILE,
            "folder": "heating_dashboard",
            "option": "heating_control_dashboard",
        },
    ]
    with patch.object(panel.extras_registry, "get_panel_assets", return_value=assets):
        yield


def _hass(cc_entries: list[MagicMock] | None = None) -> MagicMock:
    """Return a Home Assistant mock with the given ramses_cc entries."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries.async_entries.side_effect = lambda domain: (
        cc_entries or [] if domain == "ramses_cc" else []
    )
    hass.http.async_register_static_paths = AsyncMock()
    hass.async_add_executor_job = AsyncMock(return_value="abc123")
    return hass


def _cc_entry() -> MagicMock:
    """Return a ramses_cc config entry mock."""
    entry = MagicMock()
    entry.domain = "ramses_cc"
    return entry


def _extras_entry(*, heating: bool = True, **options: bool) -> MagicMock:
    """Return a Ramses Extras config entry mock with options."""
    entry = MagicMock()
    entry.domain = "ramses_extras"
    entry.data = {"enabled_features": {"heating_control": heating}}
    entry.options = options
    return entry


def _shown(element: str) -> SimpleNamespace:
    """Return a panel as Home Assistant has it in its list."""
    return SimpleNamespace(config={"_panel_custom": {"name": element}})


class _Frontend:
    """Patches of the HA frontend calls the panel manager makes."""

    def __init__(self) -> None:
        """Start the patches."""
        self.frontend = patch.object(panel, "frontend")
        self.panel_custom = patch.object(panel, "panel_custom")
        self.dispatcher = patch.object(panel, "async_dispatcher_connect")

    def __enter__(self) -> Self:
        """Return the mocks as attributes."""
        self.fe = self.frontend.start()
        self.fe.DATA_PANELS = "frontend_panels"
        self.pc = self.panel_custom.start()
        self.pc.async_register_panel = AsyncMock()
        self.connect = self.dispatcher.start()
        self.unsub = MagicMock()
        self.connect.return_value = self.unsub
        return self

    def __exit__(self, *exc: object) -> None:
        """Stop the patches."""
        patch.stopall()


def test_frontend_hash_is_short_and_stable() -> None:
    # Act
    first, second = frontend_hash(), frontend_hash()

    # Assert
    assert first == second
    assert len(first) == 12
    int(first, 16)


def test_find_cc_entry() -> None:
    # Arrange
    entry = _cc_entry()

    # Act / Assert
    assert find_cc_entry(_hass([entry])) is entry
    assert find_cc_entry(_hass()) is None


def test_wanted_defaults_on_with_ramses_cc() -> None:
    # Arrange
    web = RamsesRfUi(_hass([_cc_entry()]), _extras_entry())

    # Act / Assert
    assert web.wanted() == ("ramses_cc", [ICONS_FILE, CARD_FILE, DASHBOARD_FILE])


def test_wanted_has_the_card_and_the_dashboard_each_by_itself() -> None:
    # Arrange
    for heating, card, dashboard, files in (
        (True, True, False, [CARD_FILE]),
        (True, False, True, [DASHBOARD_FILE]),
        (True, False, False, []),
        (False, True, True, []),
    ):
        extras = _extras_entry(
            heating=heating,
            ramses_rf_ui_card=card,
            heating_control_dashboard=dashboard,
        )

        # Act / Assert
        web = RamsesRfUi(_hass([_cc_entry()]), extras)
        assert web.wanted() == ("ramses_cc", [ICONS_FILE, *files])


def test_wanted_has_both_also_without_the_page_of_the_heating() -> None:
    # Arrange
    extras = _extras_entry(heating=True, heating_control_page=False)

    # Act / Assert
    web = RamsesRfUi(_hass([_cc_entry()]), extras)
    assert web.wanted() == ("ramses_cc", [ICONS_FILE, CARD_FILE, DASHBOARD_FILE])


def test_wanted_nothing_without_ramses_cc() -> None:
    # Arrange
    web = RamsesRfUi(_hass(), _extras_entry())

    # Act / Assert
    assert web.wanted() == (None, [])


async def test_start_serves_files_and_shows_panel_and_card() -> None:
    # Arrange
    hass = _hass([_cc_entry()])
    web = RamsesRfUi(hass, _extras_entry())

    # Act
    with _Frontend() as fe:
        await web.async_start()

        # Assert: files served once, panel and all scripts added
        hass.http.async_register_static_paths.assert_awaited_once()
        (paths,) = hass.http.async_register_static_paths.await_args.args
        assert [path.url_path for path in paths] == [
            STATIC_URL,
            CARD_URL,
            DASHBOARD_URL,
        ]
        assert hass.data[DATA_STATIC_SERVED] is True
        fe.pc.async_register_panel.assert_awaited_once()
        kwargs = fe.pc.async_register_panel.await_args.kwargs
        assert kwargs["frontend_url_path"] == PANEL_URL_PATH
        assert kwargs["require_admin"] is True
        added = {c.args[1] for c in fe.fe.add_extra_js_url.call_args_list}
    assert added == {
        f"{STATIC_URL}/{ICONS_FILE}?v=abc123&cc=ramses_cc",
        f"{CARD_URL}/{CARD_FILE}?v=abc123&cc=ramses_cc",
        f"{DASHBOARD_URL}/{DASHBOARD_FILE}?v=abc123&cc=ramses_cc",
    }
    assert web.as_dict()["panel_domain"] == "ramses_cc"


async def test_start_serves_files_only_once() -> None:
    # Arrange
    hass = _hass([_cc_entry()])
    hass.data[DATA_STATIC_SERVED] = True
    web = RamsesRfUi(hass, _extras_entry())

    # Act
    with _Frontend():
        await web.async_start()

    # Assert
    hass.http.async_register_static_paths.assert_not_awaited()


async def test_start_without_http_does_nothing() -> None:
    # Arrange
    hass = _hass([_cc_entry()])
    hass.http = None
    web = RamsesRfUi(hass, _extras_entry())

    # Act
    with _Frontend() as fe:
        await web.async_start()

        # Assert
        fe.pc.async_register_panel.assert_not_awaited()
    assert web.as_dict() == {"panel_domain": None, "js_urls": []}


async def test_the_dashboard_off_leaves_the_card() -> None:
    # Arrange: started with both, then one is turned off
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data[fe.fe.DATA_PANELS] = {PANEL_URL_PATH: object()}
        extras.options = {"heating_control_dashboard": False}

        # Act
        await web.async_sync()

        # Assert: at once, without a restart
        fe.fe.remove_extra_js_url.assert_called_once_with(
            hass, f"{DASHBOARD_URL}/{DASHBOARD_FILE}?v=abc123&cc=ramses_cc"
        )
    assert web.as_dict()["js_urls"] == [
        f"{CARD_URL}/{CARD_FILE}?v=abc123&cc=ramses_cc",
        f"{STATIC_URL}/{ICONS_FILE}?v=abc123&cc=ramses_cc",
    ]


async def test_the_heating_off_takes_only_the_card_and_dashboard_away() -> None:
    # Arrange: started with both, then the heating is turned off
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data[fe.fe.DATA_PANELS] = {PANEL_URL_PATH: object()}
        extras.data = {"enabled_features": {"heating_control": False}}

        # Act
        await web.async_sync()

        # Assert: the page stays, with its icon
        fe.fe.async_remove_panel.assert_not_called()
        removed = {c.args[1] for c in fe.fe.remove_extra_js_url.call_args_list}
    assert removed == {
        f"{CARD_URL}/{CARD_FILE}?v=abc123&cc=ramses_cc",
        f"{DASHBOARD_URL}/{DASHBOARD_FILE}?v=abc123&cc=ramses_cc",
    }
    assert web.as_dict() == {
        "panel_domain": "ramses_cc",
        "js_urls": [f"{STATIC_URL}/{ICONS_FILE}?v=abc123&cc=ramses_cc"],
    }


async def test_without_ramses_cc_there_is_nothing_to_show() -> None:
    # Arrange: it was there, and then its entry was removed
    cc_entries = [_cc_entry()]
    hass = _hass(cc_entries)
    web = RamsesRfUi(hass, _extras_entry())
    with _Frontend() as fe:
        await web.async_start()
        hass.data[fe.fe.DATA_PANELS] = {PANEL_URL_PATH: object()}
        cc_entries.clear()

        # Act
        await web.async_sync()

        # Assert
        fe.fe.async_remove_panel.assert_called_once_with(hass, PANEL_URL_PATH)
    assert web.as_dict() == {"panel_domain": None, "js_urls": []}


async def test_entry_change_resyncs_for_relevant_entries() -> None:
    # Arrange
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)
    other = MagicMock()
    other.domain = "light"

    # Act
    with patch.object(web, "async_sync", MagicMock()):
        web._on_entry_changed(MagicMock(), _cc_entry())
        web._on_entry_changed(MagicMock(), extras)
        web._on_entry_changed(MagicMock(), other)

    # Assert: only ramses_cc and our own entry
    assert hass.async_create_task.call_count == 2


async def test_stop_removes_everything() -> None:
    # Arrange
    hass = _hass([_cc_entry()])
    web = RamsesRfUi(hass, _extras_entry())
    with _Frontend() as fe:
        await web.async_start()
        hass.data[fe.fe.DATA_PANELS] = {PANEL_URL_PATH: object()}

        # Act
        web.async_stop()

        # Assert
        fe.unsub.assert_called_once_with()
        # The icon, the card and the dashboard
        assert fe.fe.remove_extra_js_url.call_count == 3
        fe.fe.async_remove_panel.assert_called_once_with(hass, PANEL_URL_PATH)
    assert web.as_dict() == {"panel_domain": None, "js_urls": []}


async def test_stop_keeps_the_panel_while_a_reload_is_pending() -> None:
    # Arrange: a started panel manager, with the reload flag on
    hass = _hass([_cc_entry()])
    web = RamsesRfUi(hass, _extras_entry())
    with _Frontend() as fe:
        await web.async_start()
        hass.data["frontend_panels"] = {PANEL_URL_PATH: object()}
        hass.data["ramses_extras_reload_pending"] = True

        # Act
        web.async_stop()

        # Assert: the panel is not removed
        assert not fe.fe.async_remove_panel.called


async def test_stop_removes_the_panel_without_a_reload() -> None:
    # Arrange
    hass = _hass([_cc_entry()])
    web = RamsesRfUi(hass, _extras_entry())
    with _Frontend() as fe:
        await web.async_start()
        hass.data["frontend_panels"] = {PANEL_URL_PATH: object()}

        # Act
        web.async_stop()

        # Assert
        assert fe.fe.async_remove_panel.called


async def test_sync_adopts_the_panel_that_survived_a_reload() -> None:
    # Arrange: the panel still registered from before the reload
    hass = _hass([_cc_entry()])
    hass.data["frontend_panels"] = {PANEL_URL_PATH: _shown(PANEL_ELEMENT)}
    hass.data["ramses_extras_reload_pending"] = True
    web = RamsesRfUi(hass, _extras_entry())
    with _Frontend() as fe:
        # Act
        await web.async_start()

        # Assert: no remove, no re-register, but the domain is adopted
        assert not fe.fe.async_remove_panel.called
        assert not fe.pc.async_register_panel.called
        assert web._panel_domain == "ramses_cc"


async def test_the_page_is_always_in_the_sidebar() -> None:
    # Arrange: whatever is on, and with what the switches that are no more
    # have left in the options and the features
    off = {"ramses_rf_ui": False, "heating_control": False}
    for data, options in (
        ({}, {}),
        ({"enabled_features": off}, {}),
        ({"enabled_features": off}, {"ramses_rf_ui_sidebar": False}),
        ({}, {"ramses_rf_ui_extras": False}),
        ({}, {"ramses_rf_ui_extras": True}),
    ):
        # The list of panels of Home Assistant itself
        hass = _hass([_cc_entry()])
        extras = _extras_entry(**options)
        extras.data = data
        with (
            patch.object(panel.frontend, "add_extra_js_url"),
            patch.object(panel, "async_dispatcher_connect"),
        ):
            # Act
            await RamsesRfUi(hass, extras).async_start()

        # Assert: all there is in the sidebar, as the browser gets it
        ((path, shown),) = hass.data[panel.frontend.DATA_PANELS].items()
        custom = shown.config["_panel_custom"]
        assert (path, shown.sidebar_title) == (PANEL_URL_PATH, PANEL_TITLE)
        assert shown.require_admin is True
        assert custom["name"] == PANEL_ELEMENT
        assert custom["module_url"] == (
            f"{STATIC_URL}/{PANEL_FILE}?v=abc123&cc=ramses_cc"
        )


def test_the_page_is_what_its_file_defines() -> None:
    # Arrange: the browser makes the element by its name
    text = (panel.FRONTEND_PATH / PANEL_FILE).read_text(encoding="utf-8")

    # Act / Assert
    assert f'customElements.define("{PANEL_ELEMENT}"' in text


async def test_the_same_panel_is_left_alone() -> None:
    # Arrange: someone can be looking at it
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data["frontend_panels"] = {PANEL_URL_PATH: _shown(PANEL_ELEMENT)}

        # Act: another option changed, then a reload of the entry
        extras.options = {"ramses_rf_ui_card": False}
        await web.async_sync()
        hass.data["ramses_extras_reload_pending"] = True
        web.async_stop()
        await RamsesRfUi(hass, extras).async_start()

        # Assert
        fe.fe.async_remove_panel.assert_not_called()
        assert fe.pc.async_register_panel.await_count == 1


async def test_a_panel_that_is_there_already_is_replaced() -> None:
    # Arrange: the list of panels of Home Assistant itself, which refuses
    # a second one at the same place
    hass = _hass([_cc_entry()])
    with (
        patch.object(panel.frontend, "add_extra_js_url"),
        patch.object(panel, "async_dispatcher_connect"),
    ):
        await RamsesRfUi(hass, _extras_entry()).async_start()

        # Act: started again, not by a reload, and with newer files
        hass.async_add_executor_job = AsyncMock(return_value="def456")
        await RamsesRfUi(hass, _extras_entry()).async_start()

    # Assert
    ((path, shown),) = hass.data[panel.frontend.DATA_PANELS].items()
    assert path == PANEL_URL_PATH
    assert "?v=def456&" in shown.config["_panel_custom"]["module_url"]


async def test_a_reload_adds_a_panel_that_is_not_there() -> None:
    # Arrange: ramses_cc was added just before the reload
    hass = _hass([_cc_entry()])
    hass.data["ramses_extras_reload_pending"] = True

    # Act
    with _Frontend() as fe:
        await RamsesRfUi(hass, _extras_entry()).async_start()

        # Assert
        assert fe.pc.async_register_panel.await_count == 1


async def test_the_page_stays_when_the_heating_is_turned_off() -> None:
    # Arrange: turning a feature off reloads the entry, without it
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data["frontend_panels"] = {PANEL_URL_PATH: _shown(PANEL_ELEMENT)}
        hass.data["ramses_extras_reload_pending"] = True
        extras.data = {"enabled_features": {"heating_control": False}}

        # Act
        web.async_stop()
        await RamsesRfUi(hass, extras).async_start()

        # Assert: whoever is looking at it does not see it go
        fe.fe.async_remove_panel.assert_not_called()
        assert fe.pc.async_register_panel.await_count == 1


def test_the_card_files_are_in_the_folder_that_is_served_for_them() -> None:
    features = panel.FRONTEND_PATH.parent.parent
    for name, folder in (
        (CARD_FILE, "heating_card"),
        (DASHBOARD_FILE, "heating_dashboard"),
    ):
        assert (features / folder / "frontend" / name).is_file()
        assert not (panel.FRONTEND_PATH / name).exists()


def test_frontend_hash_follows_the_files_of_the_other_features(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    shell = tmp_path / "ramses_rf_ui" / "frontend"
    other = tmp_path / "heating_control" / "frontend"
    shell.mkdir(parents=True)
    other.mkdir(parents=True)
    (other / "card.js").write_text("a", encoding="utf-8")
    monkeypatch.setattr(panel, "FRONTEND_PATH", shell)
    before = frontend_hash()

    # Act
    (other / "card.js").write_text("b", encoding="utf-8")

    # Assert
    assert frontend_hash() != before
