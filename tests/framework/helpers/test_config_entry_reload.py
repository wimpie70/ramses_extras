"""Tests for serialized config-entry reloads."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ramses_extras.const import (
    RELOAD_PENDING_KEY,
    RELOAD_QUEUED_KEY,
)
from custom_components.ramses_extras.framework.helpers.config_entry_reload import (
    async_request_config_entry_reload,
)


@pytest.mark.asyncio
async def test_reloads_are_serialized_and_a_queued_one_repeats(hass):
    """A change during a reload is not lost, nor reloaded concurrently."""
    entry = MagicMock()
    entry.entry_id = "test_entry"
    started = asyncio.Event()
    release = asyncio.Event()

    async def reload_once(_entry_id: str) -> None:
        started.set()
        await release.wait()

    reload_mock = AsyncMock(side_effect=reload_once)
    with (
        patch.object(hass.config_entries, "async_get_entry", return_value=entry),
        patch.object(hass.config_entries, "async_reload", new=reload_mock),
    ):
        async_request_config_entry_reload(hass, entry)
        await asyncio.wait_for(started.wait(), timeout=1)

        async_request_config_entry_reload(hass, entry)
        await asyncio.sleep(0)
        assert reload_mock.call_count == 1
        assert hass.data[RELOAD_PENDING_KEY] is True
        assert hass.data[RELOAD_QUEUED_KEY] is True

        release.set()
        await hass.async_block_till_done()

    assert reload_mock.call_count == 2
    assert RELOAD_PENDING_KEY not in hass.data
    assert RELOAD_QUEUED_KEY not in hass.data


@pytest.mark.asyncio
async def test_a_missing_entry_clears_the_reload_state(hass):
    """A removed/unloaded entry does not leave every later reload blocked."""
    entry = MagicMock()
    entry.entry_id = "missing_entry"
    with patch.object(hass.config_entries, "async_get_entry", return_value=None):
        async_request_config_entry_reload(hass, entry)
        await hass.async_block_till_done()

    assert RELOAD_PENDING_KEY not in hass.data
    assert RELOAD_QUEUED_KEY not in hass.data
