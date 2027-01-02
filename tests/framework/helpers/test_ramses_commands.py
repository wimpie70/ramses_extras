"""Tests for Ramses Commands helper."""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest
from homeassistant.exceptions import ServiceValidationError
from ramses_rf.exceptions import CommandInvalid
from ramses_tx.exceptions import CommandInvalid as TxCommandInvalid

from custom_components.ramses_extras.framework.helpers import ramses_cc_api
from custom_components.ramses_extras.framework.helpers.ramses_commands import (
    CommandResult,
    DeviceCommandManager,
    RamsesCommands,
    create_ramses_commands,
)


@pytest.fixture
def hass():
    """Mock Home Assistant."""
    hass = MagicMock()

    def _swallow_coro(coro, *args, **kwargs):
        coro.close()
        return MagicMock()

    hass.async_create_task = MagicMock(side_effect=_swallow_coro)
    hass.async_create_background_task = MagicMock(side_effect=_swallow_coro)
    return hass


@pytest.fixture
def ramses_commands(hass):
    """RamsesCommands instance."""
    patch_path = (
        "custom_components.ramses_extras.framework.helpers."
        "ramses_commands.get_command_registry"
    )
    with patch(patch_path) as mock_registry:
        mock_reg = MagicMock()
        mock_registry.return_value = mock_reg
        # Setup common commands
        mock_reg.get_command.side_effect = lambda cmd: {
            "fan_high": {
                "code": "22F1",
                "verb": "I",
                "payload": "000307",
                "description": "High",
            },
            "fan_low": {
                "code": "22F1",
                "verb": "I",
                "payload": "000107",
                "description": "Low",
            },
            "fan_bypass_open": {
                "code": "22F7",
                "verb": "W",
                "payload": "00C8EF",
                "description": "Open bypass",
            },
            "fan_bypass_close": {
                "code": "22F7",
                "verb": "W",
                "payload": "0000EF",
                "description": "Close bypass",
            },
            "fan_bypass_auto": {
                "code": "22F7",
                "verb": "W",
                "payload": "00FFEF",
                "description": "Set bypass to auto mode",
            },
        }.get(cmd)
        mock_reg.get_registered_commands.return_value = {"fan_high": {}, "fan_low": {}}
        return RamsesCommands(hass)


class TestCommandResult:
    """Test CommandResult dataclass."""

    def test_init(self):
        """Test initialization."""
        result = CommandResult(
            success=True,
            error_message="none",
            response_data={"val": 1},
            queued=False,
            execution_time=0.1,
        )
        assert result.success is True
        assert result.error_message == "none"
        assert result.response_data == {"val": 1}
        assert result.queued is False
        assert result.execution_time == 0.1


class TestDeviceCommandManager:
    """Test DeviceCommandManager class."""

    @pytest.mark.asyncio
    async def test_send_command_to_device_immediate(self, ramses_commands):
        """Test immediate command execution."""
        manager = DeviceCommandManager(ramses_commands)
        ramses_commands._send_packet = AsyncMock(return_value=True)

        cmd_def = {"code": "1234", "verb": "W", "payload": "00", "description": "Test"}
        result = await manager.send_command_to_device("32_123456", cmd_def)

        assert result.success is True
        assert result.queued is False
        assert manager._command_stats["total_commands"] == 1
        assert manager._command_stats["successful_commands"] == 1

    @pytest.mark.asyncio
    async def test_send_command_to_device_queued(self, ramses_commands):
        """Test command queuing due to rate limiting."""
        manager = DeviceCommandManager(ramses_commands)
        manager._min_interval = 10.0  # Force queuing
        ramses_commands._send_packet = AsyncMock(return_value=True)

        cmd_def = {"code": "1234", "verb": "W", "payload": "00", "description": "Test"}

        # First command - immediate
        await manager.send_command_to_device("32_123456", cmd_def)

        # Second command - should be queued
        result = await manager.send_command_to_device("32_123456", cmd_def)

        assert result.success is True
        assert result.queued is True
        assert manager._command_stats["queued_commands"] == 1
        assert "32_123456" in manager._queues
        assert manager._queues["32_123456"].qsize() == 1

    @pytest.mark.asyncio
    async def test_execute_command_error(self, ramses_commands):
        """Test command execution error handling."""
        manager = DeviceCommandManager(ramses_commands)
        ramses_commands._send_packet = AsyncMock(
            side_effect=Exception("Execution failed")
        )

        cmd_def = {"code": "1234", "verb": "W", "payload": "00", "description": "Test"}
        result = await manager._execute_command("32_123456", cmd_def, 10.0)

        assert result.success is False
        assert "Execution failed" in result.error_message

    def test_get_queue_statistics(self, ramses_commands):
        """Test statistics generation."""
        manager = DeviceCommandManager(ramses_commands)
        manager._command_stats = {
            "total_commands": 10,
            "successful_commands": 8,
            "failed_commands": 2,
            "queued_commands": 5,
            "total_execution_time": 1.0,
        }
        stats = manager.get_queue_statistics()
        assert stats["command_statistics"]["total_commands"] == 10
        assert stats["command_statistics"]["success_rate_percent"] == 80.0
        assert stats["command_statistics"]["average_execution_time"] == 0.1


class TestRamsesCommands:
    """Test RamsesCommands class."""

    @pytest.mark.asyncio
    async def test_send_fan_command_success(self, ramses_commands, hass):
        """Test successful fan command."""
        ramses_commands._send_packet = AsyncMock(return_value=True)
        result = await ramses_commands.send_fan_command("32_123456", "fan_high")

        assert result.success is True
        ramses_commands._send_packet.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_fan_command_not_found(self, ramses_commands):
        """Test fan command not found in registry."""
        result = await ramses_commands.send_fan_command("32_123456", "invalid_command")
        assert result.success is False
        assert "not found" in result.error_message

    @pytest.mark.asyncio
    async def test_send_command(self, ramses_commands):
        """Test generic send_command."""
        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            return_value=CommandResult(success=True)
        )
        result = await ramses_commands.send_command("32_123456", "fan_low")

        assert result.success is True
        ramses_commands._device_manager.send_command_to_device.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_bypass_command_also_sends_2411_param(self, ramses_commands):
        """fan_bypass_* commands must also send the 2411/4B parameter.

        Some Orcon HRC units drive the bypass via 2411 param 4B rather than
        22F7, so send_command fires both legs.  The 2411 send is best-effort
        and must not override the primary 22F7 result.
        """
        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            return_value=CommandResult(success=True)
        )
        ramses_commands.set_fan_param = AsyncMock(
            return_value=CommandResult(success=True)
        )

        cases = {
            "fan_bypass_open": 1,
            "fan_bypass_close": 2,
            "fan_bypass_auto": 0,
        }
        for command_name, expected_value in cases.items():
            ramses_commands.set_fan_param.reset_mock()
            result = await ramses_commands.send_command("32_123456", command_name)

            assert result.success is True
            ramses_commands.set_fan_param.assert_awaited_once_with(
                "32_123456", "4B", expected_value
            )

    @pytest.mark.asyncio
    async def test_send_bypass_command_2411_failure_does_not_fail_command(
        self, ramses_commands
    ):
        """A best-effort 2411/4B failure must not fail the 22F7 bypass send."""
        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            return_value=CommandResult(success=True)
        )
        ramses_commands.set_fan_param = AsyncMock(
            return_value=CommandResult(success=False, error_message="broker not found")
        )

        result = await ramses_commands.send_command("32_123456", "fan_bypass_open")

        # Primary 22F7 result is preserved
        assert result.success is True
        ramses_commands.set_fan_param.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_send_bypass_command_2411_raises_does_not_fail_command(
        self, ramses_commands
    ):
        """An exception from the 2411 leg must not propagate."""
        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            return_value=CommandResult(success=True)
        )
        ramses_commands.set_fan_param = AsyncMock(side_effect=RuntimeError("boom"))

        result = await ramses_commands.send_command("32_123456", "fan_bypass_close")

        assert result.success is True
        ramses_commands.set_fan_param.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_send_bypass_command_primary_failure_skips_2411(
        self, ramses_commands
    ):
        """A failed/rejected primary bypass write must not attempt 2411/4B."""
        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            return_value=CommandResult(success=False, error_message="rejected")
        )
        ramses_commands.set_fan_param = AsyncMock(
            return_value=CommandResult(success=True)
        )

        result = await ramses_commands.send_command("32_123456", "fan_bypass_open")

        assert result.success is False
        ramses_commands.set_fan_param.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_send_non_bypass_command_does_not_send_2411(self, ramses_commands):
        """Non-bypass commands must not trigger the 2411/4B leg."""
        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            return_value=CommandResult(success=True)
        )
        ramses_commands.set_fan_param = AsyncMock(
            return_value=CommandResult(success=True)
        )

        result = await ramses_commands.send_command("32_123456", "fan_high")

        assert result.success is True
        ramses_commands.set_fan_param.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_send_packet_success(self, ramses_commands, hass):
        """Test low-level packet sending via coordinator (new API)."""
        # Mock the coordinator and client with async_send_raw_command (PR 1176)
        mock_coordinator = MagicMock()
        mock_client = MagicMock()
        mock_cmd = MagicMock()
        mock_client.create_cmd = MagicMock(return_value=mock_cmd)
        mock_client.async_send_raw_command = AsyncMock()
        # async_send_cmd absent — simulates ramses_rf >= 0.61 (PR 1176)
        del mock_client.async_send_cmd
        mock_client.hgi.id = "18:000001"
        mock_coordinator.client = mock_client

        cmd_def = {
            "code": "22F1",
            "verb": "I",
            "payload": "000307",
            "description": "High",
        }

        # Mock helper methods
        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch.object(
                ramses_commands, "_get_bound_rem_device", return_value="18:111111"
            ),
        ):
            success = await ramses_commands._send_packet("32_123456", cmd_def)
            assert success is True
            mock_client.create_cmd.assert_called_once_with(
                device_id="32:123456",
                verb="I",
                code="22F1",
                payload="000307",
                from_id="18:111111",
            )
            mock_client.async_send_raw_command.assert_called_once_with(mock_cmd)

    @pytest.mark.asyncio
    async def test_send_packet_fallback_old_api(self, ramses_commands, hass):
        """Test low-level packet sending falls back to async_send_cmd on
        older ramses_rf (pre-PR 1176, no async_send_raw_command)."""
        mock_coordinator = MagicMock()
        mock_client = MagicMock()
        mock_cmd = MagicMock()
        mock_client.create_cmd = MagicMock(return_value=mock_cmd)
        mock_client.async_send_cmd = AsyncMock()
        # async_send_raw_command absent — simulates older ramses_rf
        del mock_client.async_send_raw_command
        mock_client.hgi.id = "18:000001"
        mock_coordinator.client = mock_client

        cmd_def = {
            "code": "22F7",
            "verb": "W",
            "payload": "00C8EF",
            "description": "Open bypass",
        }

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch.object(
                ramses_commands, "_get_bound_rem_device", return_value="18:111111"
            ),
        ):
            success = await ramses_commands._send_packet("32_123456", cmd_def)
            assert success is True
            mock_client.async_send_cmd.assert_called_once_with(mock_cmd)

    @pytest.mark.asyncio
    async def test_send_packet_failure(self, ramses_commands, hass):
        """Test packet sending failure."""
        # Mock coordinator with failing client
        mock_coordinator = MagicMock()
        mock_client = MagicMock()
        mock_client.create_cmd = MagicMock(
            side_effect=Exception("Command creation failed")
        )
        mock_coordinator.client = mock_client

        cmd_def = {
            "code": "22F1",
            "verb": "I",
            "payload": "000307",
            "description": "High",
        }

        with patch.object(
            ramses_commands, "_get_ramses_cc_coordinator", return_value=mock_coordinator
        ):
            success = await ramses_commands._send_packet("32_123456", cmd_def)
            assert success is False

    @pytest.mark.asyncio
    async def test_send_packet_coordinator_not_found(self, ramses_commands, hass):
        """Test packet sending when ramses_cc coordinator is not available."""
        cmd_def = {
            "code": "22F1",
            "verb": "I",
            "payload": "000307",
            "description": "High",
        }

        with patch.object(
            ramses_commands, "_get_ramses_cc_coordinator", return_value=None
        ):
            success = await ramses_commands._send_packet("32_123456", cmd_def)
            assert success is False

    @pytest.mark.asyncio
    async def test_get_bound_rem_device(self, ramses_commands, hass):
        """Test getting bound REM device."""
        mock_device = MagicMock()
        mock_device.get_bound_rem.return_value = "18:123456"

        mock_broker = MagicMock()
        mock_broker.get_device.return_value = mock_device

        entry = MagicMock(runtime_data=mock_broker)
        hass.config_entries.async_entries.return_value = [entry]

        result = await ramses_commands._get_bound_rem_device("32:153289")
        assert result == "18:123456"

    def test_get_available_commands(self, ramses_commands):
        """Test getting available commands."""
        commands = ramses_commands.get_available_commands()
        assert "fan_high" in commands

    def test_get_command_description(self, ramses_commands):
        """Test getting command description."""
        desc = ramses_commands.get_command_description("fan_high")
        assert desc == "High"

        assert ramses_commands.get_command_description("invalid") == ""

    def test_get_queue_statistics(self, ramses_commands):
        """Test statistics delegation."""
        ramses_commands._device_manager.get_queue_statistics = MagicMock(
            return_value={"stat": 1}
        )
        assert ramses_commands.get_queue_statistics() == {"stat": 1}

    @pytest.mark.asyncio
    async def test_send_fan_command_strategy(self, ramses_commands, hass):
        """Test fan mode command routes through device.set_fan_mode() (strategy)."""
        mock_device = MagicMock()
        mock_device.set_fan_mode = AsyncMock()

        mock_device_registry = MagicMock()
        mock_device_registry.device_by_id = {"32:153289": mock_device}

        mock_client = MagicMock()
        mock_client.device_registry = mock_device_registry

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        with patch.object(
            ramses_commands,
            "_get_ramses_cc_coordinator",
            return_value=mock_coordinator,
        ):
            result = await ramses_commands.send_fan_command("32_153289", "fan_high")

        assert result.success is True
        mock_device.set_fan_mode.assert_called_once_with("high")

    @pytest.mark.asyncio
    async def test_send_fan_command_strategy_fallback(self, ramses_commands, hass):
        """Test fan mode command falls back to raw packet when device has no
        set_fan_mode (older ramses_rf or non-HVAC device)."""
        mock_client = MagicMock()
        mock_client.create_cmd = MagicMock(return_value=MagicMock())
        mock_client.async_send_raw_command = AsyncMock()
        del mock_client.async_send_cmd
        mock_client.hgi.id = "18:000001"
        # No device_registry — strategy path unavailable
        mock_client.device_registry = None

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch.object(
                ramses_commands, "_get_bound_rem_device", return_value="18:111111"
            ),
        ):
            result = await ramses_commands.send_fan_command("32_123456", "fan_high")

        # Should fall back to raw packet and succeed
        assert result.success is True
        mock_client.async_send_raw_command.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_fan_command_non_strategy(self, ramses_commands, hass):
        """Test non-strategy fan command (bypass) uses raw packet path."""
        mock_client = MagicMock()
        mock_client.create_cmd = MagicMock(return_value=MagicMock())
        mock_client.async_send_raw_command = AsyncMock()
        del mock_client.async_send_cmd
        mock_client.hgi.id = "18:000001"
        mock_client.device_registry = None

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch.object(
                ramses_commands, "_get_bound_rem_device", return_value="18:111111"
            ),
        ):
            result = await ramses_commands.send_fan_command(
                "32_123456", "fan_bypass_open"
            )

        assert result.success is True
        mock_client.async_send_raw_command.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_command_routes_fan_mode_via_strategy(
        self, ramses_commands, hass
    ):
        """Test send_command routes 22F1 names through device.set_fan_mode()."""
        mock_device = MagicMock()
        mock_device.set_fan_mode = AsyncMock()

        mock_device_registry = MagicMock()
        mock_device_registry.device_by_id = {"32:153289": mock_device}

        mock_client = MagicMock()
        mock_client.device_registry = mock_device_registry

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        with patch.object(
            ramses_commands,
            "_get_ramses_cc_coordinator",
            return_value=mock_coordinator,
        ):
            result = await ramses_commands.send_command("32_153289", "fan_high")

        assert result.success is True
        mock_device.set_fan_mode.assert_called_once_with("high")

    @pytest.mark.asyncio
    async def test_send_command_fan_mode_raw_fallback(self, ramses_commands, hass):
        """Test send_command falls back to raw packet without a strategy."""
        mock_client = MagicMock()
        mock_client.create_cmd = MagicMock(return_value=MagicMock())
        mock_client.async_send_raw_command = AsyncMock()
        del mock_client.async_send_cmd
        mock_client.hgi.id = "18:000001"
        mock_client.device_registry = None

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch.object(
                ramses_commands, "_get_bound_rem_device", return_value="18:111111"
            ),
        ):
            result = await ramses_commands.send_command("32_123456", "fan_high")

        assert result.success is True
        mock_client.async_send_raw_command.assert_called_once()

    @pytest.mark.asyncio
    async def test_dispatch_command_non_fan_mode_uses_raw_packet(
        self, ramses_commands, hass
    ):
        """Test non-22F1 commands bypass the strategy path entirely."""
        with (
            patch.object(
                ramses_commands, "_send_fan_mode_via_strategy"
            ) as mock_strategy,
            patch.object(
                ramses_commands, "_send_packet", return_value=True
            ) as mock_packet,
        ):
            cmd_def = {"code": "22F7", "verb": "W", "payload": "00C8EF"}
            result = await ramses_commands._dispatch_command(
                "32_123456", cmd_def, "fan_bypass_open"
            )

        assert result.success is True
        mock_strategy.assert_not_called()
        mock_packet.assert_called_once_with("32_123456", cmd_def)

    @pytest.mark.asyncio
    async def test_send_command_bypass_via_intent(self, ramses_commands, hass):
        """fan_bypass_* routes through the SET_BYPASS_POSITION intent when
        the ramses_rf builder emits a valid 3-byte 22F7 payload."""
        from ramses_rf.enums import Action

        mock_device = MagicMock()
        mock_device.get_bound_rem.return_value = "37:170000"

        mock_device_registry = MagicMock()
        mock_device_registry.device_by_id = {"32:153289": mock_device}

        mock_dispatcher = MagicMock()
        mock_dispatcher.send = AsyncMock()

        mock_client = MagicMock()
        mock_client.device_registry = mock_device_registry
        mock_client.dispatcher = mock_dispatcher

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        ok_dto = MagicMock()
        ok_dto.payload = "00C8EF"  # the fixed 3-byte payload

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch(
                "ramses_rf.commands.builders.hvac.build_set_bypass_position",
                return_value=ok_dto,
            ),
        ):
            result = await ramses_commands.send_command("32_153289", "fan_bypass_open")

        assert result.success is True
        mock_dispatcher.send.assert_called_once()
        intent = mock_dispatcher.send.call_args.args[0]
        assert intent.action == Action.SET_BYPASS_POSITION
        assert intent.data["bypass_mode"] == "on"
        assert intent.src.id == "37:170000"
        assert intent.dst.id == "32:153289"
        mock_client.async_send_raw_command.assert_not_called()

    @pytest.mark.asyncio
    async def test_send_command_bypass_intent_uses_hgi_fallback_src(
        self, ramses_commands, hass
    ):
        """Without a bound REM, the bypass intent sources from the HGI."""
        mock_device = MagicMock()
        mock_device.get_bound_rem.return_value = None
        mock_device.hgi.id = "18:000001"

        mock_device_registry = MagicMock()
        mock_device_registry.device_by_id = {"32:153289": mock_device}

        mock_dispatcher = MagicMock()
        mock_dispatcher.send = AsyncMock()

        mock_client = MagicMock()
        mock_client.device_registry = mock_device_registry
        mock_client.dispatcher = mock_dispatcher

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        ok_dto = MagicMock()
        ok_dto.payload = "00FFEF"  # the fixed 3-byte payload

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch(
                "ramses_rf.commands.builders.hvac.build_set_bypass_position",
                return_value=ok_dto,
            ),
        ):
            result = await ramses_commands.send_command("32_153289", "fan_bypass_auto")

        assert result.success is True
        mock_dispatcher.send.assert_called_once()
        intent = mock_dispatcher.send.call_args.args[0]
        assert intent.data["bypass_mode"] == "auto"
        assert intent.src.id == "18:000001"

    @pytest.mark.asyncio
    async def test_send_command_bypass_intent_fallback_old_builder(
        self, ramses_commands, hass
    ):
        """bypass falls back to raw packet when the builder still emits a
        2-byte 22F7 payload (ramses_rf < 0.60.10)."""
        mock_device = MagicMock()
        mock_device.get_bound_rem.return_value = "37:170000"

        mock_device_registry = MagicMock()
        mock_device_registry.device_by_id = {"32:123456": mock_device}

        mock_dispatcher = MagicMock()
        mock_dispatcher.send = AsyncMock()

        mock_client = MagicMock()
        mock_client.create_cmd = MagicMock(return_value=MagicMock())
        mock_client.async_send_raw_command = AsyncMock()
        del mock_client.async_send_cmd
        mock_client.hgi.id = "18:000001"
        mock_client.device_registry = mock_device_registry
        mock_client.dispatcher = mock_dispatcher

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        short_dto = MagicMock()
        short_dto.payload = "00C8"  # the broken 2-byte payload

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch(
                "ramses_rf.commands.builders.hvac.build_set_bypass_position",
                return_value=short_dto,
            ),
            patch.object(
                ramses_commands, "_get_bound_rem_device", return_value="18:111111"
            ),
        ):
            result = await ramses_commands.send_command("32_123456", "fan_bypass_open")

        assert result.success is True
        mock_dispatcher.send.assert_not_called()
        mock_client.async_send_raw_command.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_command_bypass_api_rejection_no_raw_fallback(
        self, ramses_commands, hass
    ):
        """A public API validation rejection is not retried as a raw packet."""
        set_bypass = AsyncMock(
            side_effect=ServiceValidationError("bound remote required")
        )

        def api_function(name):
            return set_bypass if name == "async_set_bypass_position" else None

        mock_device = MagicMock()
        mock_device_registry = MagicMock()
        mock_device_registry.device_by_id = {"32:153289": mock_device}

        mock_client = MagicMock()
        mock_client.device_registry = mock_device_registry

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch.object(ramses_cc_api, "api_function", side_effect=api_function),
            patch.object(
                ramses_commands, "_send_packet", new=AsyncMock(return_value=True)
            ) as mock_packet,
        ):
            result = await ramses_commands.send_command("32_153289", "fan_bypass_open")

        assert result.success is False
        assert "bound remote required" in result.error_message
        set_bypass.assert_awaited_once()
        mock_packet.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "send_error",
        [
            CommandInvalid("bound remote required"),
            TxCommandInvalid("invalid bypass command"),
            TimeoutError("send timeout"),
        ],
    )
    async def test_send_command_bypass_dispatcher_failure_no_raw_fallback(
        self, ramses_commands, hass, send_error
    ):
        """Policy and transport failures are not retried as raw packets."""
        mock_device = MagicMock()
        mock_device.get_bound_rem.return_value = "37:170000"

        mock_device_registry = MagicMock()
        mock_device_registry.device_by_id = {"32:153289": mock_device}

        mock_dispatcher = MagicMock()
        mock_dispatcher.send = AsyncMock(side_effect=send_error)

        mock_client = MagicMock()
        mock_client.device_registry = mock_device_registry
        mock_client.dispatcher = mock_dispatcher

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        ok_dto = MagicMock()
        ok_dto.payload = "00C8EF"

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch.object(ramses_cc_api, "api_function", return_value=None),
            patch(
                "ramses_rf.commands.builders.hvac.build_set_bypass_position",
                return_value=ok_dto,
            ),
            patch.object(
                ramses_commands, "_send_packet", new=AsyncMock(return_value=True)
            ) as mock_packet,
        ):
            result = await ramses_commands.send_command("32_153289", "fan_bypass_open")

        assert result.success is False
        assert str(send_error) in result.error_message
        mock_dispatcher.send.assert_awaited_once()
        mock_packet.assert_not_called()

    @pytest.mark.asyncio
    async def test_send_command_bypass_builder_rejection_no_raw_fallback(
        self, ramses_commands, hass
    ):
        """A builder validation error is not retried as a raw packet."""
        mock_device = MagicMock()
        mock_device.get_bound_rem.return_value = "37:170000"

        mock_device_registry = MagicMock()
        mock_device_registry.device_by_id = {"32:153289": mock_device}

        mock_client = MagicMock()
        mock_client.device_registry = mock_device_registry
        mock_client.dispatcher = MagicMock()

        mock_coordinator = MagicMock()
        mock_coordinator.client = mock_client

        with (
            patch.object(
                ramses_commands,
                "_get_ramses_cc_coordinator",
                return_value=mock_coordinator,
            ),
            patch.object(ramses_cc_api, "api_function", return_value=None),
            patch(
                "ramses_rf.commands.builders.hvac.build_set_bypass_position",
                side_effect=ValueError("invalid bypass mode"),
            ),
            patch.object(
                ramses_commands, "_send_packet", new=AsyncMock(return_value=True)
            ) as mock_packet,
        ):
            result = await ramses_commands.send_command("32_153289", "fan_bypass_open")

        assert result.success is False
        assert "invalid bypass mode" in result.error_message
        mock_packet.assert_not_called()


class TestGetRamsesCommands:
    """Test the shared RamsesCommands instance helper."""

    def test_returns_same_instance(self, hass):
        """Test get_ramses_commands caches the instance in hass.data."""
        from custom_components.ramses_extras.framework.helpers.ramses_commands import (
            get_ramses_commands,
        )

        hass.data = {}
        first = get_ramses_commands(hass)
        second = get_ramses_commands(hass)
        assert first is second
        assert hass.data["ramses_extras"]["ramses_commands"] is first

    def test_creates_instance_when_missing(self, hass):
        """Test a new instance is created on first use."""
        from custom_components.ramses_extras.framework.helpers.ramses_commands import (
            RamsesCommands,
            get_ramses_commands,
        )

        hass.data = {}
        commands = get_ramses_commands(hass)
        assert isinstance(commands, RamsesCommands)
        assert commands.hass is hass


class TestSelfSendTracking:
    """Test the self-send suppression used by the remote observer."""

    @pytest.mark.asyncio
    async def test_send_command_records_self_sent(self, ramses_commands):
        """Test a successful send is recorded for observer suppression."""
        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            return_value=CommandResult(success=True)
        )
        await ramses_commands.send_command("32_153289", "fan_high")
        assert ramses_commands.was_command_recently_sent("32:153289", "fan_high")

    @pytest.mark.asyncio
    async def test_recorded_before_dispatch(self, ramses_commands):
        """The self-sent record exists while the send is still in flight.

        The RF echo can be observed (and handled by the remote-packet
        listener) before send_command_to_device returns; pre-arming the
        record makes that echo recognizable (issue 290).
        """
        observed_during_send = []

        async def _capture(*args, **kwargs):
            observed_during_send.append(
                ramses_commands.was_command_recently_sent("32:153289", "fan_high")
            )
            return CommandResult(success=True)

        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            side_effect=_capture
        )
        await ramses_commands.send_command("32_153289", "fan_high")
        assert observed_during_send == [True]

    @pytest.mark.asyncio
    async def test_failed_send_recorded_then_expires(self, ramses_commands):
        """A failed send still pre-arms the record; it expires within 5s."""
        ramses_commands._device_manager.send_command_to_device = AsyncMock(
            return_value=CommandResult(success=False, error_message="x")
        )
        await ramses_commands.send_command("32_153289", "fan_high")
        assert ramses_commands.was_command_recently_sent("32:153289", "fan_high")
        ramses_commands._self_sent[("32:153289", "fan_high")] = time.monotonic() - 10.0
        assert not ramses_commands.was_command_recently_sent("32:153289", "fan_high")

    def test_was_command_recently_sent_window_expires(self, ramses_commands):
        """Test old entries fall outside the match window."""
        ramses_commands._self_sent[("32:153289", "fan_high")] = time.monotonic() - 10.0
        assert not ramses_commands.was_command_recently_sent("32:153289", "fan_high")

    def test_was_command_recently_sent_other_command(self, ramses_commands):
        """Test a different command name does not match."""
        ramses_commands._self_sent[("32:153289", "fan_high")] = time.monotonic()
        assert not ramses_commands.was_command_recently_sent("32:153289", "fan_low")


@pytest.mark.asyncio
async def test_update_fan_params_success(ramses_commands, hass):
    """Test successful fan params update."""
    mock_broker = MagicMock()
    entry = MagicMock(runtime_data=mock_broker)
    hass.config_entries.async_entries.return_value = [entry]
    hass.services.async_call = AsyncMock()

    with patch.object(ramses_commands, "_device_supports_2411", return_value=True):
        result = await ramses_commands.update_fan_params("32_123456", "18_654321")

    assert result.success is True
    hass.services.async_call.assert_called_once_with(
        "ramses_cc",
        "update_fan_params",
        {"device_id": "32:123456", "from_id": "18:654321"},
        blocking=False,
        context=None,
    )


@pytest.mark.asyncio
async def test_update_fan_params_no_broker(ramses_commands, hass):
    """Test fan params update when broker not found."""
    hass.data = {"ramses_cc": {}}

    with (
        patch.object(
            ramses_commands,
            "_wait_for_ramses_cc_coordinator",
            new=AsyncMock(return_value=None),
        ),
        patch.object(ramses_commands, "_device_supports_2411", return_value=True),
    ):
        result = await ramses_commands.update_fan_params("32_123456")

    assert result.success is False
    assert "broker not found" in result.error_message


@pytest.mark.asyncio
async def test_update_fan_params_error(ramses_commands, hass):
    """Test fan params update error handling."""
    mock_broker = MagicMock()
    hass.services.async_call = AsyncMock(side_effect=RuntimeError("Update failed"))
    entry = MagicMock(runtime_data=mock_broker)
    hass.config_entries.async_entries.return_value = [entry]

    with patch.object(ramses_commands, "_device_supports_2411", return_value=True):
        result = await ramses_commands.update_fan_params("32_123456")

    assert result.success is False
    assert "Update failed" in result.error_message


@pytest.mark.asyncio
async def test_update_fan_params_blocked_when_device_not_found(ramses_commands, hass):
    """Ensure fan param refresh is skipped when device can't be found."""
    entry = MagicMock(runtime_data=MagicMock())
    hass.config_entries.async_entries.return_value = [entry]

    with (
        patch.object(
            ramses_commands, "_device_supports_2411", return_value=None
        ) as mock_supports,
    ):
        result = await ramses_commands.update_fan_params("01_150000")

    mock_supports.assert_called_once()
    assert result.success is False
    assert "not found in ramses_rf" in result.error_message


@pytest.mark.asyncio
async def test_update_fan_params_allowed_when_2411_flag_false(ramses_commands, hass):
    """Fan param refresh proceeds even when supports_2411 is False.

    The supports_2411 flag defaults to False and only becomes True after
    the device receives a 2411 message.  Blocking on False creates a
    chicken-and-egg: the refresh is the mechanism that triggers 2411
    messages.  So False (device found, no 2411 yet) must be allowed
    through; only None (device not found) is blocked.
    """
    mock_broker = MagicMock()
    hass.services.async_call = AsyncMock()

    entry = MagicMock(runtime_data=mock_broker)
    hass.config_entries.async_entries.return_value = [entry]

    with (
        patch.object(
            ramses_commands, "_device_supports_2411", return_value=False
        ) as mock_supports,
    ):
        result = await ramses_commands.update_fan_params("32_123456")

    mock_supports.assert_called_once()
    assert result.success is True
    hass.services.async_call.assert_called_once()


@pytest.mark.asyncio
async def test__device_supports_2411_uses_device_flag(ramses_commands):
    """Verify helper reads supports_2411 attribute."""

    mock_device = MagicMock()
    type(mock_device).supports_2411 = PropertyMock(return_value=True)

    with patch.object(ramses_commands, "_get_ramses_device", return_value=mock_device):
        assert await ramses_commands._device_supports_2411("32:123456") is True

    type(mock_device).supports_2411 = PropertyMock(return_value=False)
    with patch.object(ramses_commands, "_get_ramses_device", return_value=mock_device):
        assert await ramses_commands._device_supports_2411("32:123456") is False

    with patch.object(ramses_commands, "_get_ramses_device", return_value=None):
        assert await ramses_commands._device_supports_2411("32:123456") is None


@pytest.mark.asyncio
async def test_set_fan_param_success(ramses_commands, hass):
    """Test successful fan param setting."""
    mock_broker = MagicMock()
    entry = MagicMock(runtime_data=mock_broker)
    hass.config_entries.async_entries.return_value = [entry]
    hass.services.async_call = AsyncMock()

    result = await ramses_commands.set_fan_param(
        "32_123456", "01", "value", "18_654321"
    )

    assert result.success is True
    hass.services.async_call.assert_called_once_with(
        "ramses_cc",
        "set_fan_param",
        {
            "device_id": "32:123456",
            "param_id": "01",
            "value": "value",
            "from_id": "18:654321",
        },
        blocking=True,
        context=None,
    )


@pytest.mark.asyncio
async def test_set_fan_param_no_broker(ramses_commands, hass):
    """Test fan param setting when broker not found."""
    hass.data = {"ramses_cc": {}}

    with patch.object(
        ramses_commands,
        "_wait_for_ramses_cc_coordinator",
        new=AsyncMock(return_value=None),
    ):
        result = await ramses_commands.set_fan_param("32_123456", "01", "value")

    assert result.success is False
    assert "broker not found" in result.error_message


@pytest.mark.asyncio
async def test_set_fan_param_error(ramses_commands, hass):
    """Test fan param setting error handling."""
    mock_broker = MagicMock()
    hass.services.async_call = AsyncMock(side_effect=RuntimeError("Set failed"))
    entry = MagicMock(runtime_data=mock_broker)
    hass.config_entries.async_entries.return_value = [entry]

    result = await ramses_commands.set_fan_param("32_123456", "01", "value")

    assert result.success is False
    assert "Set failed" in result.error_message


def test_create_ramses_commands(hass):
    """Test factory function."""
    patch_path = (
        "custom_components.ramses_extras.framework.helpers."
        "ramses_commands.get_command_registry"
    )
    with patch(patch_path):
        instance = create_ramses_commands(hass)
        assert isinstance(instance, RamsesCommands)
