"""Regression tests for issue 428 — re-online path defects.

Defect 2: stop_monitoring() unsubscribes the message handler but leaves
_client set, so a restart with the same client object never re-registers
and the monitor runs deaf for the rest of the boot.

Defect 1: update_device_message_received() gated re-online on the
internal fallback check instead of the loop's primary truth (pool
health entity), so a fallback misread blocked re-online forever.
"""

from unittest.mock import MagicMock

import pytest

from custom_components.ramses_extras.framework.helpers.transport_monitor import (
    TransportMonitor,
)


def _hass_mock():
    hass = MagicMock()
    hass.config_entries.async_entries.return_value = []
    return hass


class TestHandlerReregistration:
    """Defect 2 — the handler must survive a stop/start cycle."""

    @pytest.mark.asyncio
    async def test_handler_reregisters_after_stop_start_same_client(self):
        """stop/start with an unchanged client object must re-register.

        This is the exact boot-churn sequence from the dev instance:
        feature lifecycle stops and restarts the monitor several times
        during setup while the ramses_cc client object does not change.
        """
        monitor = TransportMonitor()
        coordinator = MagicMock()
        client = MagicMock()
        client.add_msg_handler = MagicMock(return_value=MagicMock())
        coordinator.client = client
        hass = _hass_mock()

        await monitor.start_monitoring(coordinator, hass)
        assert client.add_msg_handler.call_count == 1

        await monitor.stop_monitoring()
        assert monitor._msg_handler_unsub is None

        await monitor.start_monitoring(coordinator, hass)
        assert client.add_msg_handler.call_count == 2, (
            "handler was not re-registered after a stop/start cycle — "
            "the monitor runs deaf for the rest of the boot"
        )

        await monitor.stop_monitoring()

    @pytest.mark.asyncio
    async def test_no_double_registration_while_running(self):
        """A no-op refresh must not stack duplicate registrations."""
        monitor = TransportMonitor()
        coordinator = MagicMock()
        client = MagicMock()
        client.add_msg_handler = MagicMock(return_value=MagicMock())
        coordinator.client = client
        hass = _hass_mock()

        await monitor.start_monitoring(coordinator, hass)
        monitor._ensure_msg_handler(client)
        monitor._ensure_msg_handler(client)
        assert client.add_msg_handler.call_count == 1

        await monitor.stop_monitoring()

    @pytest.mark.asyncio
    async def test_rebind_on_client_change_still_works(self):
        """The original reload path: a new client object rebinds."""
        monitor = TransportMonitor()
        hass = _hass_mock()
        old_client = MagicMock()
        old_client.add_msg_handler = MagicMock(return_value=MagicMock())
        new_client = MagicMock()
        new_client.add_msg_handler = MagicMock(return_value=MagicMock())

        monitor._hass = hass
        monitor._ensure_msg_handler(old_client)
        monitor._ensure_msg_handler(new_client)

        assert old_client.add_msg_handler.call_count == 1
        assert new_client.add_msg_handler.call_count == 1
        assert monitor._client is new_client


class TestReonlineGateTruth:
    """Defect 1 — the gate must use the loop's resolution order."""

    def _setup(self, monitor):
        hass = _hass_mock()
        hass.loop = MagicMock()
        hass.loop.call_soon_threadsafe = MagicMock(
            side_effect=lambda func, coro, *a, **kw: coro.close()
        )
        monitor._hass = hass
        return hass

    def test_pool_entity_on_allows_reonline_despite_fallback_misread(self):
        """Pool entity ON must win over a fallback that misreads the pool."""
        monitor = TransportMonitor()
        self._setup(monitor)
        # Pool status entity exists and says the pool is online.
        monitor._pool_status_entity_id = "binary_sensor.pool_status"
        state = MagicMock()
        state.state = "on"
        monitor._hass.states.get.return_value = state
        # The fallback misreads (no coordinator at all -> False).
        monitor._coordinator = None

        monitor._device_states["32:153289"] = False
        monitor.update_device_message_received("32:153289")

        assert "32:153289" in monitor._last_device_reply_times, (
            "re-online blocked although the pool health entity — the "
            "primary truth — reports the transport online"
        )

    def test_pool_entity_off_blocks_reonline_despite_fallback_pass(self):
        """Pool entity OFF must win over a fallback that passes."""
        monitor = TransportMonitor()
        self._setup(monitor)
        monitor._pool_status_entity_id = "binary_sensor.pool_status"
        state = MagicMock()
        state.state = "off"
        monitor._hass.states.get.return_value = state
        # The fallback would pass: a connected child exists.
        mock_client = MagicMock()
        child = MagicMock()
        child.removed = False
        child.is_connected = True
        mock_client.engine.transport.children = [child]
        entry = MagicMock(runtime_data=MagicMock(client=mock_client))
        monitor._hass.config_entries.async_entries.return_value = [entry]

        monitor.update_device_message_received("32:153289")

        assert "32:153289" not in monitor._last_device_reply_times

    def test_fallback_used_when_pool_entity_unknown(self):
        """No pool entity data -> the internal check decides (unchanged)."""
        monitor = TransportMonitor()
        self._setup(monitor)
        monitor._pool_status_entity_id = "binary_sensor.pool_status"
        state = MagicMock()
        state.state = "unavailable"  # reload transient -> no data
        monitor._hass.states.get.return_value = state
        mock_client = MagicMock()
        child = MagicMock()
        child.removed = False
        child.is_connected = True
        mock_client.engine.transport.children = [child]
        entry = MagicMock(runtime_data=MagicMock(client=mock_client))
        monitor._hass.config_entries.async_entries.return_value = [entry]

        monitor.update_device_message_received("32:153289")

        assert "32:153289" in monitor._last_device_reply_times
