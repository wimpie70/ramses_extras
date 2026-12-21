"""Tests for the web interface's weak-signal actions (health.py)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.ramses_extras.features.ramses_rf_ui.cc import CcApiError
from custom_components.ramses_extras.features.ramses_rf_ui.health import (
    CONF_SCHEMA,
    SZ_SUPPRESS_WEAK_SIGNAL,
    UnknownDeviceError,
    active_weak_signals,
    async_resolve_weak_signal,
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
