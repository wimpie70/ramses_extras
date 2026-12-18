"""Tests for pre-migration config backups."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ramses_extras.framework.helpers.config.backup import (
    MAX_BACKUPS_PER_ENTRY,
    async_backup_options_before_migration,
)

pytestmark = pytest.mark.asyncio


def _entry():
    entry = MagicMock()
    entry.entry_id = "abc123"
    entry.options = {"co2_control": {"high_threshold": 1300}}
    entry.data = {"enabled_features": {"co2_control": True}}
    return entry


async def test_writes_timestamped_snapshot():
    hass = MagicMock()
    entry = _entry()
    stored: dict = {}

    store = MagicMock()
    store.async_load = AsyncMock(return_value=None)

    async def _save(data):
        stored.update(data)

    store.async_save = AsyncMock(side_effect=_save)

    with patch(
        "custom_components.ramses_extras.framework.helpers.config.backup.Store",
        return_value=store,
    ):
        result = await async_backup_options_before_migration(
            hass, entry, ["co2_temp_settings_to_per_device"]
        )

    assert result is True
    backups = stored["entries"]["abc123"]["backups"]
    assert len(backups) == 1
    rec = backups[0]
    assert rec["migrations"] == ["co2_temp_settings_to_per_device"]
    assert rec["options"] == {"co2_control": {"high_threshold": 1300}}
    assert rec["data"] == {"enabled_features": {"co2_control": True}}
    assert rec["at"]
    # snapshot is a copy, not a reference
    assert rec["options"] is not entry.options


async def test_appends_and_caps_history():
    hass = MagicMock()
    entry = _entry()
    existing = {
        "entries": {
            "abc123": {
                "backups": [
                    {"at": f"2026-01-0{i}", "migrations": [], "options": {}, "data": {}}
                    for i in range(MAX_BACKUPS_PER_ENTRY)
                ]
            }
        }
    }
    store = MagicMock()
    store.async_load = AsyncMock(return_value=existing)
    store.async_save = AsyncMock()

    with patch(
        "custom_components.ramses_extras.framework.helpers.config.backup.Store",
        return_value=store,
    ):
        await async_backup_options_before_migration(hass, entry, ["x"])

    backups = store.async_save.call_args.args[0]["entries"]["abc123"]["backups"]
    assert len(backups) == MAX_BACKUPS_PER_ENTRY
    # oldest dropped, newest appended
    assert backups[-1]["migrations"] == ["x"]


async def test_failure_does_not_raise():
    hass = MagicMock()
    entry = _entry()
    store = MagicMock()
    store.async_load = AsyncMock(side_effect=RuntimeError("disk gone"))

    with patch(
        "custom_components.ramses_extras.framework.helpers.config.backup.Store",
        return_value=store,
    ):
        result = await async_backup_options_before_migration(hass, entry, ["x"])

    assert result is False
