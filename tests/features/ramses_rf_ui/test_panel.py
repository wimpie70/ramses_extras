"""Tests for the sidebar panel and dashboard card manager."""

import asyncio
from types import SimpleNamespace
from typing import Any, Self
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.ramses_extras.features.ramses_rf_ui import panel
from custom_components.ramses_extras.features.ramses_rf_ui.const import (
    CARDS_FILE,
    EXTRAS_ELEMENT,
    EXTRAS_FILE,
    ICONS_FILE,
    OPT_CARD,
    OPT_EXTRAS,
    OPT_SIDEBAR,
    PANEL_ELEMENT,
    PANEL_FILE,
    PANEL_TITLE,
    PANEL_URL_PATH,
    STATIC_URL,
)
from custom_components.ramses_extras.features.ramses_rf_ui.panel import (
    DATA_STATIC_SERVED,
    RamsesRfUi,
    find_cc_entry,
    frontend_hash,
)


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
    assert web.wanted() == ("ramses_cc", True, True)


def test_wanted_follows_switches() -> None:
    # Arrange
    extras = _extras_entry(**{OPT_SIDEBAR: False, OPT_CARD: True})
    web = RamsesRfUi(_hass([_cc_entry()]), extras)

    # Act / Assert
    assert web.wanted() == ("ramses_cc", False, True)


def test_wanted_nothing_without_ramses_cc() -> None:
    # Arrange
    web = RamsesRfUi(_hass(), _extras_entry())

    # Act / Assert
    assert web.wanted() == (None, False, False)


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
    assert web.as_dict() == {"panel_domain": None, "js_urls": []}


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
    assert web.as_dict() == {"panel_domain": None, "js_urls": []}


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


async def test_the_sidebar_panel_shows_what_the_switch_says() -> None:
    # Arrange: the list of panels of Home Assistant itself
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)

    def sidebar() -> tuple[Any, ...]:
        """Return all there is in the sidebar, as the browser gets it."""
        ((path, shown),) = hass.data[panel.frontend.DATA_PANELS].items()
        custom = shown.config["_panel_custom"]
        return path, shown.sidebar_title, custom["name"], custom["module_url"]

    def expected(element: str, file: str) -> tuple[Any, ...]:
        """Return one place and one name, whatever it shows."""
        url = f"{STATIC_URL}/{file}?v=abc123&cc=ramses_cc"
        return PANEL_URL_PATH, PANEL_TITLE, element, url

    with (
        patch.object(panel.frontend, "add_extra_js_url"),
        patch.object(panel, "async_dispatcher_connect"),
    ):
        # Act / Assert: as after an update, then on, and off again
        await web.async_start()
        assert sidebar() == expected(PANEL_ELEMENT, PANEL_FILE)

        extras.options = {OPT_EXTRAS: True}
        await web.async_sync()
        assert sidebar() == expected(EXTRAS_ELEMENT, EXTRAS_FILE)
        (shown,) = hass.data[panel.frontend.DATA_PANELS].values()
        assert shown.require_admin is True

        extras.options = {OPT_EXTRAS: False}
        await web.async_sync()
        assert sidebar() == expected(PANEL_ELEMENT, PANEL_FILE)


async def test_the_page_is_never_missing_when_the_switch_changes() -> None:
    # Arrange: a browser that is on the page. It asks for the list of panels
    # again on a change, and leaves for the default dashboard when the page is
    # not in it
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    web = RamsesRfUi(hass, extras)
    seen: list[str | None] = []

    async def browser() -> None:
        """Look at the list whenever Home Assistant could answer."""
        while True:
            shown = hass.data[panel.frontend.DATA_PANELS].get(PANEL_URL_PATH)
            seen.append(shown and shown.config["_panel_custom"]["name"])
            await asyncio.sleep(0)

    with (
        patch.object(panel.frontend, "add_extra_js_url"),
        patch.object(panel, "async_dispatcher_connect"),
    ):
        await web.async_start()
        looking = asyncio.create_task(browser())
        await asyncio.sleep(0)

        # Act: on, and off again
        for on in (True, False):
            extras.options = {OPT_EXTRAS: on}
            await web.async_sync()
            await asyncio.sleep(0)
        looking.cancel()

    # Assert
    assert None not in seen
    assert list(dict.fromkeys(seen)) == [PANEL_ELEMENT, EXTRAS_ELEMENT]


async def test_no_panel_without_the_sidebar_switch() -> None:
    # Arrange
    hass = _hass([_cc_entry()])
    web = RamsesRfUi(hass, _extras_entry(**{OPT_EXTRAS: True, OPT_SIDEBAR: False}))

    # Act
    with _Frontend() as fe:
        await web.async_start()

        # Assert
        fe.pc.async_register_panel.assert_not_awaited()


async def test_the_same_panel_is_left_alone() -> None:
    # Arrange: someone can be looking at it
    hass = _hass([_cc_entry()])
    extras = _extras_entry(**{OPT_EXTRAS: True})
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data["frontend_panels"] = {PANEL_URL_PATH: _shown(EXTRAS_ELEMENT)}

        # Act: another option changed, then a reload of the entry
        extras.options = {OPT_EXTRAS: True, OPT_CARD: False}
        await web.async_sync()
        hass.data["ramses_extras_reload_pending"] = True
        web.async_stop()
        await RamsesRfUi(hass, extras).async_start()

        # Assert
        fe.fe.async_remove_panel.assert_not_called()
        assert fe.pc.async_register_panel.await_count == 1


async def test_a_switch_changed_with_a_reload_counts() -> None:
    # Arrange: a panel that stayed over a reload, as an import of all
    # options makes one
    for options, registered in (
        ({OPT_EXTRAS: True}, [EXTRAS_ELEMENT]),
        ({OPT_SIDEBAR: False}, []),
    ):
        hass = _hass([_cc_entry()])
        hass.data["frontend_panels"] = {PANEL_URL_PATH: _shown(PANEL_ELEMENT)}
        hass.data["ramses_extras_reload_pending"] = True

        # Act
        with _Frontend() as fe:
            await RamsesRfUi(hass, _extras_entry(**options)).async_start()

            # Assert
            fe.fe.async_remove_panel.assert_called_once_with(hass, PANEL_URL_PATH)
            calls = fe.pc.async_register_panel.await_args_list
        assert [c.kwargs["webcomponent_name"] for c in calls] == registered


async def test_the_feature_turned_off_removes_the_panel() -> None:
    # Arrange: turning a feature off reloads the entry, without it
    hass = _hass([_cc_entry()])
    extras = _extras_entry()
    extras.data = {"enabled_features": {"ramses_rf_ui": True}}
    web = RamsesRfUi(hass, extras)
    with _Frontend() as fe:
        await web.async_start()
        hass.data["frontend_panels"] = {PANEL_URL_PATH: _shown(PANEL_ELEMENT)}
        hass.data["ramses_extras_reload_pending"] = True
        extras.data = {"enabled_features": {"ramses_rf_ui": False}}

        # Act
        web.async_stop()

        # Assert: nothing would remove it later
        fe.fe.async_remove_panel.assert_called_once_with(hass, PANEL_URL_PATH)
