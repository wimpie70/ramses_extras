"""Tests for the sidebar panel and dashboard card manager."""

from typing import Self
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.ramses_extras.features.ramses_rf_ui import panel
from custom_components.ramses_extras.features.ramses_rf_ui.const import (
    CARDS_FILE,
    EXTRAS_ELEMENT,
    EXTRAS_FILE,
    EXTRAS_URL_PATH,
    ICONS_FILE,
    OPT_CARD,
    OPT_EXTRAS,
    OPT_SIDEBAR,
    PANEL_URL_PATH,
    STATIC_URL,
)
from custom_components.ramses_extras.features.ramses_rf_ui.panel import (
    DATA_STATIC_SERVED,
    RamsesRfUi,
    find_cc_entry,
    frontend_hash,
)

# What as_dict() says when nothing is shown.
NOTHING = {"panel_domain": None, "extras_domain": None, "js_urls": []}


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


def _extras_entry(**options: bool) -> MagicMock:
    """Return a Ramses Extras config entry mock with options."""
    entry = MagicMock()
    entry.domain = "ramses_extras"
    entry.options = options
    return entry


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
    assert web.wanted() == ("ramses_cc", True, True, False)


def test_wanted_follows_switches() -> None:
    # Arrange
    extras = _extras_entry(**{OPT_SIDEBAR: False, OPT_CARD: True})
    web = RamsesRfUi(_hass([_cc_entry()]), extras)

    # Act / Assert
    assert web.wanted() == ("ramses_cc", False, True, False)


def test_wanted_nothing_without_ramses_cc() -> None:
    # Arrange
    web = RamsesRfUi(_hass(), _extras_entry())

    # Act / Assert
    assert web.wanted() == (None, False, False, False)


async def test_start_serves_files_and_shows_panel_and_card() -> None:
    # Arrange
    hass = _hass([_cc_entry()])
    web = RamsesRfUi(hass, _extras_entry())

    # Act
    with _Frontend() as fe:
        await web.async_start()

        # Assert: files served once, panel and both scripts added
        hass.http.async_register_static_paths.assert_awaited_once()
        assert hass.data[DATA_STATIC_SERVED] is True
        fe.pc.async_register_panel.assert_awaited_once()
        kwargs = fe.pc.async_register_panel.await_args.kwargs
        assert kwargs["frontend_url_path"] == PANEL_URL_PATH
        assert kwargs["require_admin"] is True
        added = {c.args[1] for c in fe.fe.add_extra_js_url.call_args_list}
    assert added == {
        f"{STATIC_URL}/{ICONS_FILE}?v=abc123&cc=ramses_cc",
        f"{STATIC_URL}/{CARDS_FILE}?v=abc123&cc=ramses_cc",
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
    assert web.as_dict() == NOTHING


async def test_sync_switches_off_panel_and_card() -> None:
    # Arrange: started with both on, then both switched off
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data[fe.fe.DATA_PANELS] = {PANEL_URL_PATH: object()}
        extras.options = {OPT_SIDEBAR: False, OPT_CARD: False}

        # Act
        await web.async_sync()

        # Assert
        fe.fe.async_remove_panel.assert_called_once_with(hass, PANEL_URL_PATH)
        assert fe.fe.remove_extra_js_url.call_count == 2
    assert web.as_dict() == NOTHING


async def test_sync_card_only() -> None:
    # Arrange
    extras = _extras_entry(**{OPT_SIDEBAR: False})
    web = RamsesRfUi(_hass([_cc_entry()]), extras)

    # Act
    with _Frontend() as fe:
        await web.async_start()

        # Assert
        fe.pc.async_register_panel.assert_not_awaited()
    # With the icon set: the dashboard has the RAMSES icon too.
    assert web.as_dict()["js_urls"] == sorted(
        f"{STATIC_URL}/{name}?v=abc123&cc=ramses_cc"
        for name in (CARDS_FILE, ICONS_FILE)
    )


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
        assert fe.fe.remove_extra_js_url.call_count == 2
        fe.fe.async_remove_panel.assert_called_once_with(hass, PANEL_URL_PATH)
    assert web.as_dict() == NOTHING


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
    hass.data["frontend_panels"] = {PANEL_URL_PATH: object()}
    hass.data["ramses_extras_reload_pending"] = True
    web = RamsesRfUi(hass, _extras_entry())
    with _Frontend() as fe:
        # Act
        await web.async_start()

        # Assert: no remove, no re-register, but the domain is adopted
        assert not fe.fe.async_remove_panel.called
        assert not fe.pc.async_register_panel.called
        assert web.as_dict()["panel_domain"] == "ramses_cc"


async def test_the_extras_panel_is_there_only_when_switched_on() -> None:
    # Arrange: the panel of all components switched on, the other one off
    hass = _hass([_cc_entry()])
    extras = _extras_entry(**{OPT_EXTRAS: True, OPT_SIDEBAR: False})
    web = RamsesRfUi(hass, extras)

    # Act
    with _Frontend() as fe:
        await web.async_start()

        # Assert: its own place in the sidebar, for administrators only
        fe.pc.async_register_panel.assert_awaited_once()
        kwargs = fe.pc.async_register_panel.await_args.kwargs
    assert kwargs["frontend_url_path"] == EXTRAS_URL_PATH != PANEL_URL_PATH
    assert kwargs["webcomponent_name"] == EXTRAS_ELEMENT
    assert kwargs["module_url"] == (f"{STATIC_URL}/{EXTRAS_FILE}?v=abc123&cc=ramses_cc")
    assert kwargs["require_admin"] is True
    assert web.as_dict()["extras_domain"] == "ramses_cc"
    assert web.as_dict()["panel_domain"] is None


async def test_the_extras_switch_flipped_leaves_the_other_panel() -> None:
    # Arrange: only the heat and ventilation panel, as after an update
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        register = fe.pc.async_register_panel
        shown = {PANEL_URL_PATH: object()}
        hass.data[fe.fe.DATA_PANELS] = shown
        assert register.await_count == 1

        # Act: on
        extras.options = {OPT_EXTRAS: True}
        await web.async_sync()

        # Assert: added next to it, which is not touched
        assert register.await_count == 2
        kwargs = register.await_args.kwargs
        assert kwargs["frontend_url_path"] == EXTRAS_URL_PATH
        fe.fe.async_remove_panel.assert_not_called()

        # Act: and off again
        shown[EXTRAS_URL_PATH] = object()
        extras.options = {OPT_EXTRAS: False}
        await web.async_sync()

        # Assert: only this one goes
        fe.fe.async_remove_panel.assert_called_once_with(hass, EXTRAS_URL_PATH)
        assert register.await_count == 2
    assert web.as_dict()["panel_domain"] == "ramses_cc"
    assert web.as_dict()["extras_domain"] is None


async def test_both_panels_survive_a_reload() -> None:
    # Arrange: both shown, and an options change that reloads the entry
    hass = _hass([_cc_entry()])
    extras = _extras_entry(**{OPT_EXTRAS: True})
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data["frontend_panels"] = {
            PANEL_URL_PATH: object(),
            EXTRAS_URL_PATH: object(),
        }
        hass.data["ramses_extras_reload_pending"] = True

        # Act: unloaded and set up again
        web.async_stop()
        again = RamsesRfUi(hass, extras)
        await again.async_start()

        # Assert: whoever is looking at one of them stays there
        fe.fe.async_remove_panel.assert_not_called()
        assert fe.pc.async_register_panel.await_count == 2
    assert again.as_dict()["panel_domain"] == "ramses_cc"
    assert again.as_dict()["extras_domain"] == "ramses_cc"


async def test_a_switch_turned_off_during_a_reload_removes_its_panel() -> None:
    # Arrange: the panels stayed over a reload, one is not wanted any more
    hass = _hass([_cc_entry()])
    hass.data["frontend_panels"] = {
        PANEL_URL_PATH: object(),
        EXTRAS_URL_PATH: object(),
    }
    hass.data["ramses_extras_reload_pending"] = True
    web = RamsesRfUi(hass, _extras_entry(**{OPT_EXTRAS: False}))

    # Act
    with _Frontend() as fe:
        await web.async_start()

        # Assert
        fe.fe.async_remove_panel.assert_called_once_with(hass, EXTRAS_URL_PATH)


async def test_the_feature_turned_off_removes_the_panels() -> None:
    # Arrange: turning a feature off reloads the entry, without it
    hass = _hass([_cc_entry()])
    extras = _extras_entry(**{OPT_EXTRAS: True})
    extras.data = {"enabled_features": {"ramses_rf_ui": True}}
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data["frontend_panels"] = {
            PANEL_URL_PATH: object(),
            EXTRAS_URL_PATH: object(),
        }
        hass.data["ramses_extras_reload_pending"] = True
        extras.data = {"enabled_features": {"ramses_rf_ui": False}}

        # Act
        web.async_stop()

        # Assert: nothing would remove them later
        removed = [c.args[1] for c in fe.fe.async_remove_panel.call_args_list]
    assert removed == [PANEL_URL_PATH, EXTRAS_URL_PATH]
