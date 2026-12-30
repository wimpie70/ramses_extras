"""Tests for the web interface's health actions (health.py)."""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType, SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.ramses_extras.features.ramses_rf_ui.cc import CcApiError
from custom_components.ramses_extras.features.ramses_rf_ui.health import (
    CONF_SCHEMA,
    SZ_SUPPRESS_NOT_SEEN,
    SZ_SUPPRESS_WEAK_SIGNAL,
    UnknownDeviceError,
    active_weak_signals,
    async_keep_device,
    async_resolve_weak_signal,
    can_keep,
)

DEV = "04:123456"


def _coordinator(schema: dict[str, Any]) -> MagicMock:
    """Return a coordinator with one weak-signal device."""
    meta = SimpleNamespace(weak_signal="RSSI -92", weak_signal_dismissed=False)
    options = {CONF_SCHEMA: schema}
    coordinator = MagicMock()
    coordinator.discovery_manager.metadata = {DEV: meta}
    coordinator.options = options
    coordinator.entry.options = options
    coordinator.suppress_reload = 0

    def persist(options: dict[str, Any]) -> None:
        # As ramses_cc: take the credit, then save the options.
        coordinator.suppress_reload += 1
        coordinator.hass.config_entries.async_update_entry(
            coordinator.entry, options=options
        )

    coordinator.persist_options_no_reload = persist
    coordinator.async_save_client_state = AsyncMock()
    return coordinator


async def test_suppress_stores_flag_in_schema() -> None:
    """Suppress sets _suppress_weak_signal, saved without a reload."""
    # Arrange
    coordinator = _coordinator({DEV: {"_class": "TRV"}})

    # Act
    suppressed = await async_resolve_weak_signal(coordinator, DEV, "suppress")

    # Assert
    assert suppressed is True
    meta = coordinator.discovery_manager.metadata[DEV]
    assert meta.weak_signal is None
    assert coordinator.options[CONF_SCHEMA][DEV][SZ_SUPPRESS_WEAK_SIGNAL]
    assert coordinator.suppress_reload == 1
    update = coordinator.hass.config_entries.async_update_entry
    update.assert_called_once()
    saved = update.call_args.kwargs["options"]
    assert saved[CONF_SCHEMA][DEV][SZ_SUPPRESS_WEAK_SIGNAL] is True
    coordinator.async_save_client_state.assert_awaited_once()


async def test_dismiss_marks_dismissed_only() -> None:
    """Dismiss clears the warning and leaves the schema alone."""
    # Arrange
    coordinator = _coordinator({DEV: {"_class": "TRV"}})

    # Act
    suppressed = await async_resolve_weak_signal(coordinator, DEV, "dismiss")

    # Assert
    assert suppressed is False
    meta = coordinator.discovery_manager.metadata[DEV]
    assert meta.weak_signal is None
    assert meta.weak_signal_dismissed is True
    coordinator.hass.config_entries.async_update_entry.assert_not_called()
    assert coordinator.suppress_reload == 0
    coordinator.async_save_client_state.assert_awaited_once()


async def test_suppress_without_schema_entry_dismisses() -> None:
    """A device not in the schema is dismissed, not suppressed."""
    # Arrange
    coordinator = _coordinator({})

    # Act
    suppressed = await async_resolve_weak_signal(coordinator, DEV, "suppress")

    # Assert
    assert suppressed is False
    assert coordinator.discovery_manager.metadata[DEV].weak_signal_dismissed
    coordinator.hass.config_entries.async_update_entry.assert_not_called()


async def test_unknown_device_raises() -> None:
    """An unknown device raises UnknownDeviceError and saves nothing."""
    # Arrange
    coordinator = _coordinator({})

    # Act / Assert
    with pytest.raises(UnknownDeviceError):
        await async_resolve_weak_signal(coordinator, "04:999999", "dismiss")
    coordinator.async_save_client_state.assert_not_awaited()


def test_active_weak_signals_skips_dismissed() -> None:
    """Only warnings that are not dismissed are active."""
    # Arrange
    coordinator = MagicMock()
    coordinator.discovery_manager.metadata = {
        "04:000001": SimpleNamespace(
            weak_signal="RSSI -92", weak_signal_dismissed=False
        ),
        "04:000002": SimpleNamespace(
            weak_signal="RSSI -95", weak_signal_dismissed=True
        ),
        "04:000003": SimpleNamespace(
            weak_signal=None,
            weak_signal_dismissed=False,
        ),
    }

    # Act / Assert
    assert active_weak_signals(coordinator) == {"04:000001": "RSSI -92"}


def test_active_weak_signals_scan_off() -> None:
    """No discovery manager: no warnings."""
    # Arrange
    coordinator = MagicMock(discovery_manager=None)

    # Act / Assert
    assert active_weak_signals(coordinator) == {}


async def test_suppress_needs_a_ramses_cc_that_can_persist() -> None:
    # Arrange: a coordinator without persist_options_no_reload
    coordinator = _coordinator({DEV: {"_class": "TRV"}})
    del coordinator.persist_options_no_reload

    # Act / Assert: a clear error, nothing written
    with pytest.raises(CcApiError):
        await async_resolve_weak_signal(coordinator, DEV, "suppress")
    coordinator.hass.config_entries.async_update_entry.assert_not_called()


class _Status(StrEnum):
    """As the DiscoveryStatus of ramses_cc."""

    ACCEPTED = "accepted"
    LOST = "lost"


def _silent(
    schema: dict[str, Any], *, status: _Status = _Status.LOST, orphaned: str | None
) -> MagicMock:
    """Return a coordinator with a device that is silent for ten days."""
    coordinator = _coordinator(schema)
    manager = MagicMock(spec=["metadata", "days_to_keep"])
    manager.metadata = {DEV: SimpleNamespace(status=status, orphaned=orphaned)}
    manager.days_to_keep.return_value = 18
    coordinator.discovery_manager = manager
    return coordinator


@pytest.mark.parametrize(
    ("status", "orphaned"),
    [
        (_Status.LOST, None),
        (_Status.LOST, "not seen for 10 days"),
        (_Status.ACCEPTED, "not seen for 10 days"),
    ],
)
async def test_keep_a_silent_device(status: _Status, orphaned: str | None) -> None:
    """Keep takes the days of ramses_cc, saved without a reload."""
    # Arrange
    schema = {DEV: {"_class": "TRV"}, "04:000001": {"_class": "TRV"}}
    coordinator = _silent(schema, status=status, orphaned=orphaned)

    # Act
    await async_keep_device(coordinator, DEV)

    # Assert: it counts as accepted again, and only its own entry changed
    meta = coordinator.discovery_manager.metadata[DEV]
    assert meta.status is _Status.ACCEPTED
    assert meta.orphaned is None
    coordinator.discovery_manager.days_to_keep.assert_called_once_with(DEV)
    kept = {DEV: {"_class": "TRV", SZ_SUPPRESS_NOT_SEEN: 18}}
    expected = {CONF_SCHEMA: {**schema, **kept}}
    assert coordinator.options == expected
    update = coordinator.hass.config_entries.async_update_entry
    update.assert_called_once_with(coordinator.entry, options=expected)
    assert coordinator.suppress_reload == 1
    coordinator.async_save_client_state.assert_awaited_once()
    # The schema that was handed in is not changed on the way.
    assert SZ_SUPPRESS_NOT_SEEN not in schema[DEV]


@pytest.mark.parametrize("action", ["keep", "suppress"])
async def test_nothing_that_was_saved_meanwhile_is_lost(action: str) -> None:
    """The options of the coordinator are a copy, and can be behind."""
    # Arrange: another device and another option were saved since
    coordinator = _silent({DEV: {"_class": "TRV"}}, orphaned="not seen")
    coordinator.discovery_manager.metadata[DEV].weak_signal = "RSSI -92"
    saved = {
        CONF_SCHEMA: {DEV: {"_class": "TRV", "_owner": "me"}, "04:000001": {}},
        "scan_interval": 30,
    }
    coordinator.entry.options = MappingProxyType(saved)

    # Act
    if action == "keep":
        await async_keep_device(coordinator, DEV)
        added = {SZ_SUPPRESS_NOT_SEEN: 18}
    else:
        assert await async_resolve_weak_signal(coordinator, DEV, "suppress")
        added = {SZ_SUPPRESS_WEAK_SIGNAL: True}

    # Assert: all of it is saved, and the copy is up to date again
    dev_entry = {"_class": "TRV", "_owner": "me", **added}
    expected = {
        CONF_SCHEMA: {DEV: dev_entry, "04:000001": {}},
        "scan_interval": 30,
    }
    update = coordinator.hass.config_entries.async_update_entry
    update.assert_called_once_with(coordinator.entry, options=expected)
    assert coordinator.options == expected
    assert SZ_SUPPRESS_NOT_SEEN not in saved[CONF_SCHEMA][DEV]


@pytest.mark.parametrize("missing", ["options", "persist_options_no_reload"])
async def test_keep_needs_a_ramses_cc_that_can_save(missing: str) -> None:
    """It is refused before anything is changed."""
    # Arrange
    coordinator = _silent({DEV: {}}, orphaned="not seen")
    delattr(coordinator, missing)

    # Act / Assert
    with pytest.raises(CcApiError):
        await async_keep_device(coordinator, DEV)
    meta = coordinator.discovery_manager.metadata[DEV]
    assert (meta.status, meta.orphaned) == (_Status.LOST, "not seen")
    coordinator.async_save_client_state.assert_not_awaited()


async def test_keep_notes_when_the_status_changed() -> None:
    """A ramses_cc that keeps the time of a change gets to do so."""
    # Arrange
    coordinator = _silent({DEV: {}}, orphaned=None)
    meta = coordinator.discovery_manager.metadata[DEV]
    meta.set_status = MagicMock()

    # Act
    await async_keep_device(coordinator, DEV)

    # Assert
    meta.set_status.assert_called_once_with(_Status.ACCEPTED)


@pytest.mark.parametrize(
    ("schema", "device_id"),
    [({"04:999999": {}}, "04:999999"), ({}, DEV), ({DEV: None}, DEV)],
    ids=["not in the scan", "not in the schema", "no entry"],
)
async def test_keep_refuses_what_it_cannot_store(
    schema: dict[str, Any], device_id: str
) -> None:
    """Without a schema entry it would be reported again at once."""
    # Arrange
    coordinator = _silent(schema, orphaned="not seen")

    # Act / Assert: nothing is changed or saved
    with pytest.raises(UnknownDeviceError):
        await async_keep_device(coordinator, device_id)
    meta = coordinator.discovery_manager.metadata[DEV]
    assert (meta.status, meta.orphaned) == (_Status.LOST, "not seen")
    coordinator.hass.config_entries.async_update_entry.assert_not_called()
    coordinator.async_save_client_state.assert_not_awaited()


async def test_keep_needs_a_ramses_cc_that_can_keep() -> None:
    """Without days_to_keep the days would be over at once."""
    # Arrange
    coordinator = _silent({DEV: {}}, orphaned=None)
    assert can_keep(coordinator)
    del coordinator.discovery_manager.days_to_keep

    # Act / Assert
    assert not can_keep(coordinator)
    with pytest.raises(CcApiError):
        await async_keep_device(coordinator, DEV)
    assert coordinator.discovery_manager.metadata[DEV].status is _Status.LOST


async def test_keep_with_the_scan_off() -> None:
    """No discovery manager: no device to keep."""
    # Arrange
    coordinator = MagicMock(discovery_manager=None)

    # Act / Assert
    assert not can_keep(coordinator)
    with pytest.raises(UnknownDeviceError):
        await async_keep_device(coordinator, DEV)
