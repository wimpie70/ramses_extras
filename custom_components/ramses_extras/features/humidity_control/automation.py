"""Humidity Control Automation.

This module contains the automation logic for humidity control functionality,
migrated from the original humidity_automation.py but organized within the
feature-centric architecture.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from fnmatch import fnmatch
from typing import Any, cast

from homeassistant.core import Event, HomeAssistant, State
from homeassistant.helpers import entity_registry
from homeassistant.helpers.event import async_call_later, async_track_time_interval

from custom_components.ramses_extras.const import DOMAIN
from custom_components.ramses_extras.framework.base_classes.base_automation import (
    ExtrasBaseAutomation,
)
from custom_components.ramses_extras.framework.helpers.config.migration import (
    get_migrated_feature_section,
)
from custom_components.ramses_extras.framework.helpers.config.model import (
    CONFIG_DEVICES_KEY,
    SENSOR_CONTROL_AREA_SENSORS_KEY,
)
from custom_components.ramses_extras.framework.helpers.device.core import (
    find_ramses_device,
    get_device_type,
)
from custom_components.ramses_extras.framework.helpers.fan_speed_arbiter import (
    get_fan_speed_arbiter,
)
from custom_components.ramses_extras.framework.helpers.ramses_commands import (
    get_ramses_commands,
)
from custom_components.ramses_extras.framework.helpers.zone_demand import (
    DemandSource,
    get_zone_demand_registry,
)
from custom_components.ramses_extras.framework.helpers.zones import get_zone_registry

from .config import HumidityConfig
from .const import FEATURE_DEFINITION
from .services import HumidityServices

_LOGGER = logging.getLogger(__name__)


def is_supported_humidity_device(hass: HomeAssistant, device_id: str) -> bool:
    normalized_device_id = device_id.replace("_", ":")
    device = find_ramses_device(hass, normalized_device_id)
    device_type = get_device_type(device)
    return bool(device_type == "HvacVentilator")


class HumidityAutomationManager(ExtrasBaseAutomation):
    """Manages humidity control automation logic.

    This class implements the decision logic from the original humidity automation
    but uses the framework's base automation class for consistency.
    """

    def __init__(self, hass: HomeAssistant, config_entry: Any) -> None:
        """Initialize humidity automation manager.

        :param hass: Home Assistant instance
        :param config_entry: Configuration entry
        """
        super().__init__(
            hass=hass,
            feature_id=cast(str, FEATURE_DEFINITION["feature_id"]),
            binary_sensor=None,  # Will be set when entities are available
            debounce_seconds=0,  # No debouncing needed - event-driven approach
        )

        self.config_entry = config_entry
        self.config = HumidityConfig(hass, config_entry)
        self.services = HumidityServices(hass, config_entry)

        self._zone_demand_registry = get_zone_demand_registry(hass)
        self._humidity_demand_zones: dict[str, set[str]] = {}

        # Initialize Ramses commands for direct device control
        self.ramses_commands = get_ramses_commands(hass)
        self.fan_speed_arbiter = get_fan_speed_arbiter(hass)

        # Humidity-specific state tracking
        self._dehumidify_active = False
        self._automation_active = False
        self._last_decision_state: dict[str, Any] | None = None
        self._decision_history: list[dict[str, Any]] = []
        self._latest_sensor_control_context: dict[str, dict[str, Any] | None] = {}
        self._area_history: dict[str, dict[str, list[dict[str, float]]]] = {}
        self._active_area_spikes: dict[str, list[dict[str, Any]] | dict[str, Any]] = {}
        self._area_spike_check_handles: dict[str, Callable[[], None]] = {}
        # Indoor humidity spike detection (mirrors area sensor spike tracking)
        self._indoor_history: dict[str, list[dict[str, float]]] = {}
        self._active_indoor_spikes: dict[str, dict[str, Any]] = {}
        self._indoor_spike_check_handles: dict[str, Callable[[], None]] = {}

        self._balance_switch_retry_handles: dict[str, asyncio.Handle] = {}
        self._balance_switch_retry_attempts: dict[str, int] = {}

        # Overrun tracking: after a boost ends, keep the fan running at a
        # configurable (lower) speed for a configurable time.  Each boost
        # trigger (area sensor or indoor) gets its own overrun demand and
        # end timer so concurrent overruns can run at different speeds and
        # durations per area — the fan speed arbiter resolves them exactly
        # like cross-feature demands.  ``minutes_source`` records whether
        # the duration came from the device-level entity or the area config
        # so the entity kill-switch only cancels default-governed overruns.
        # device_id -> {overrun_key: {"speed", "minutes", "minutes_source",
        # "trigger"}}
        self._overrun_states: dict[str, dict[str, dict[str, Any]]] = {}
        # device_id -> {overrun_key: cancel_callback}
        self._overrun_timer_handles: dict[str, dict[str, Callable[[], None]]] = {}
        self._last_boost_triggers: dict[str, list[dict[str, Any]]] = {}

        # Re-entrancy guard: prevent concurrent _process_automation_logic runs
        # for the same device (state changes from our own commands would
        # otherwise re-trigger the automation in a tight loop)
        self._processing_devices: set[str] = set()

        # Recently-processed guard: when a batch of RF packets arrives,
        # multiple entity state changes fire within the same millisecond.
        # Without debounce_seconds > 0, each one triggers a full automation
        # run.  This guard skips redundant runs that arrive within a short
        # window of the last successful processing for the same device.
        self._last_processed_time: dict[str, float] = {}
        self._process_cooldown_seconds = 2.0

        # Performance tracking
        self._decision_count = 0
        self._active_cycles = 0

        # CO2 priority coordination
        self.co2_manager = None
        self._paused_for_co2 = False

        _LOGGER.info("Enhanced Humidity Control automation initialized")
        _LOGGER.debug("Feature enabled status: %s", self._is_feature_enabled())

    def _cancel_balance_switch_retry(self, device_id: str) -> None:
        handle = self._balance_switch_retry_handles.pop(device_id, None)
        if handle is not None:
            handle.cancel()
        self._balance_switch_retry_attempts.pop(device_id, None)

    def _schedule_balance_switch_retry(self, device_id: str) -> None:
        attempts = int(self._balance_switch_retry_attempts.get(device_id, 0)) + 1
        self._balance_switch_retry_attempts[device_id] = attempts

        delay_seconds = min(2**attempts, 30)

        existing = self._balance_switch_retry_handles.get(device_id)
        if existing is not None and not existing.cancelled():
            return

        def _callback() -> None:
            self._balance_switch_retry_handles.pop(device_id, None)
            self.hass.async_create_task(self._async_retry_balance_switch(device_id))

        self._balance_switch_retry_handles[device_id] = self.hass.loop.call_later(
            delay_seconds,
            _callback,
        )

    async def _async_retry_balance_switch(self, device_id: str) -> None:
        try:
            entity_states = await self._get_device_entity_states(device_id)
        except ValueError as err:
            msg = str(err)
            if any(
                k in msg for k in ("not found", "state unavailable", "state unknown")
            ):
                _LOGGER.debug(
                    "Balance switch retry for %s deferred (entities not ready): %s",
                    device_id,
                    err,
                )
                self._schedule_balance_switch_retry(device_id)
                return
            _LOGGER.error("Balance switch retry failed for %s: %s", device_id, err)
            self._cancel_balance_switch_retry(device_id)
            return

        self._cancel_balance_switch_retry(device_id)
        await self._process_automation_logic(device_id, entity_states)

    def _is_feature_enabled(self) -> bool:
        """Check if humidity_control feature is enabled in config."""
        try:
            domain_data = self.hass.data.get(DOMAIN, {})
            enabled_features = domain_data.get("enabled_features")
            if not isinstance(enabled_features, dict):
                enabled_features = (
                    self.config_entry.options.get("enabled_features")
                    or self.config_entry.data.get("enabled_features")
                    or {}
                )

            return enabled_features.get("humidity_control", False) is True
        except Exception as e:
            _LOGGER.warning("Could not check feature status: %s", e)
            return False

    def _generate_entity_patterns(self) -> list[str]:
        """Generate entity patterns for humidity control.

        :return: List of entity patterns to listen for
        """
        patterns = [
            # Default feature sensors (absolute humidity)
            "sensor.indoor_absolute_humidity_*",
            "sensor.outdoor_absolute_humidity_*",
            # Humidity control entities
            "number.relative_humidity_minimum_*",
            "number.relative_humidity_maximum_*",
            "number.absolute_humidity_offset_*",
            "switch.dehumidify_*",
            # Ramses CC sensor entities (both old and new naming)
            "sensor.*_indoor_humidity",
            "sensor.fan_*_indoor_humidity",
        ]

        devices = self._get_sensor_control_devices()
        for device_section in devices.values():
            if not isinstance(device_section, dict):
                continue
            area_sensors = device_section.get(SENSOR_CONTROL_AREA_SENSORS_KEY)
            if not isinstance(area_sensors, list):
                continue
            for item in area_sensors:
                if not isinstance(item, dict):
                    continue
                temp_entity = str(item.get("temperature_entity") or "").strip()
                humidity_entity = str(item.get("humidity_entity") or "").strip()
                if temp_entity:
                    patterns.append(temp_entity)
                if humidity_entity:
                    patterns.append(humidity_entity)

        _LOGGER.debug(
            "Generated %s entity patterns for humidity control",
            len(patterns),
        )
        _LOGGER.debug("Entity patterns: %s", patterns)
        return patterns

    def _extract_device_id(self, entity_id: str) -> str | None:
        device_id = super()._extract_device_id(entity_id)
        if isinstance(device_id, str) and device_id:
            return device_id

        for raw_device_id, device_section in self._get_sensor_control_devices().items():
            if not isinstance(device_section, dict):
                continue
            area_sensors = device_section.get(SENSOR_CONTROL_AREA_SENSORS_KEY)
            if not isinstance(area_sensors, list):
                continue
            for item in area_sensors:
                if not isinstance(item, dict):
                    continue
                if entity_id in {
                    str(item.get("temperature_entity") or "").strip(),
                    str(item.get("humidity_entity") or "").strip(),
                }:
                    return str(raw_device_id).replace(":", "_")

        return None

    def _get_sensor_control_devices(self) -> dict[str, Any]:
        merged_config = dict(self.config_entry.data or {})
        merged_config.update(self.config_entry.options or {})
        sensor_control_section = get_migrated_feature_section(
            merged_config,
            "sensor_control",
        )
        devices = sensor_control_section.get(CONFIG_DEVICES_KEY)
        return devices if isinstance(devices, dict) else {}

    async def _check_any_device_ready(self) -> bool:
        """Check if any device has all required humidity control entities ready.

        :return: True if at least one device is ready
        """
        # Check if feature is still enabled first
        if not self._is_feature_enabled():
            _LOGGER.debug("Humidity control feature disabled, stopping device checks")
            return False

        _LOGGER.debug("Checking whether any device is ready for %s", self.feature_id)
        _LOGGER.debug("Entity patterns being checked: %s", self.entity_patterns)

        # Use the humidity-specific entity patterns
        patterns = self.entity_patterns

        # Find any entities that match our patterns
        for pattern in patterns:
            if "*" in pattern:
                entity_type = pattern.split(".")[0]
                entities = self.hass.states.async_all(entity_type)
                matching_entities = [
                    state for state in entities if fnmatch(state.entity_id, pattern)
                ]
            elif (state := self.hass.states.get(pattern)) is not None:
                matching_entities = [state]
            else:
                matching_entities = []

            if matching_entities:
                _LOGGER.debug(
                    "Found %d matching entities for pattern %s",
                    len(matching_entities),
                    pattern,
                )
                # Check each matching entity's device has all required entities
                for entity_state in matching_entities:
                    device_id = self._extract_device_id(entity_state.entity_id)
                    _LOGGER.debug(
                        "Checking device_id=%s from entity %s",
                        device_id,
                        entity_state.entity_id,
                    )
                    if device_id:
                        validation_result = await self._validate_device_entities(
                            device_id
                        )
                        _LOGGER.debug(
                            "Validation result for %s: %s",
                            device_id,
                            validation_result,
                        )
                        if validation_result:
                            _LOGGER.info(
                                "Humidity control: device %s has all %s entities ready",
                                device_id,
                                self.feature_id,
                            )
                            return True
                    else:
                        _LOGGER.warning(
                            "Could not extract device_id from %s",
                            entity_state.entity_id,
                        )
            else:
                _LOGGER.debug("No matching entities found for pattern %s", pattern)

        return False

    async def _validate_device_entities(self, device_id: str) -> bool:
        """Validate all required entities exist for a humidity control device.

        :param device_id: Device identifier
        :return: True if all entities exist, False otherwise
        """
        from custom_components.ramses_extras.framework.helpers.entity.core import (
            get_feature_entity_mappings,
            get_required_entity_ids_for_feature_device,
        )

        entity_mappings = await get_feature_entity_mappings(
            self.feature_id,
            device_id,
            self.hass,
        )
        required_entity_ids = await get_required_entity_ids_for_feature_device(
            self.feature_id,
            device_id,
        )
        missing_entities = []

        # Get entity registry
        registry = entity_registry.async_get(self.hass)

        _LOGGER.debug("Validating entities for device_id=%s", device_id)

        # Check entities from required_entities (created by humidity_control feature)
        for expected_entity_id in required_entity_ids:
            # Check entity registry instead of states
            entity_entry = registry.async_get(expected_entity_id)
            if not entity_entry:
                _LOGGER.debug("Missing entity: %s", expected_entity_id)
                missing_entities.append(expected_entity_id)

        # Check entities from entity_mappings (created by default feature)
        for state_name, expected_entity_id in entity_mappings.items():
            # Check entity registry instead of states
            entity_entry = registry.async_get(expected_entity_id)
            if not entity_entry:
                _LOGGER.debug("Missing mapped entity: %s", expected_entity_id)
                missing_entities.append(expected_entity_id)

        if missing_entities:
            # Only log missing entities once per device to avoid log spam
            # Store missing entities per device to track what we've already logged
            if not hasattr(self, "_logged_missing_entities"):
                self._logged_missing_entities: dict[str, list[str]] = {}

            device_key = f"{device_id}_{self.feature_id}"
            already_logged = self._logged_missing_entities.get(device_key)

            if already_logged != missing_entities:
                _LOGGER.debug(
                    "Device %s: Missing %s entities - %s",
                    device_id,
                    self.feature_id,
                    missing_entities,
                )
                self._logged_missing_entities[device_key] = missing_entities
            return False

        return True

    async def _get_device_entity_states(self, device_id: str) -> dict[str, Any]:
        """Get all entity states for a humidity control device.

        :param device_id: Device identifier (e.g., "32_153289")
        :return: Dictionary with entity state values (numeric or boolean)
        :raises ValueError: If any entity is unavailable or has invalid values
        """
        states: dict[str, Any] = {}

        from custom_components.ramses_extras.framework.helpers.entity.core import (
            get_feature_entity_mappings,
        )

        # Base mappings from feature definition (centralized helper)
        state_mappings = await get_feature_entity_mappings(
            self.feature_id,
            device_id,
            self.hass,
        )

        # Optional context from sensor_control via WebSocket helper to align
        # indoor_rh with the same indoor_humidity source used elsewhere.
        sensor_ctx = await self._get_sensor_control_context(device_id)
        self._latest_sensor_control_context[device_id] = sensor_ctx
        if sensor_ctx:
            metric_mappings = cast(dict[str, str], sensor_ctx.get("mappings") or {})
            indoor_humidity_entity = metric_mappings.get("indoor_humidity")
            if indoor_humidity_entity:
                state_mappings["indoor_rh"] = indoor_humidity_entity

        for state_name, entity_id in state_mappings.items():
            state = self.hass.states.get(entity_id)

            if not state:
                raise ValueError(f"Entity {entity_id} not found")

            if state.state in ["unavailable", "unknown"]:
                raise ValueError(f"Entity {entity_id} state {state.state}")

            entity_type = self._extract_entity_type_from_id(entity_id)
            value = self._convert_entity_state(entity_type, state.state)
            states[state_name] = value

        return states

    async def _get_sensor_control_context(
        self, device_id: str
    ) -> dict[str, Any] | None:
        """Get merged mappings + abs_humidity_inputs from sensor_control.

        Uses the same WebSocket command as the frontend so that humidity_control
        benefits from the exact same resolver logic as the cards.
        """
        try:
            if not self._is_sensor_control_enabled():
                return None

            from custom_components.ramses_extras.framework.helpers.websocket_base import (  # noqa: E501
                GetEntityMappingsCommand,
            )

            cmd = GetEntityMappingsCommand(
                self.hass,
                self.feature_id,
                overlay_provider=self._get_sensor_control_overlay,
            )

            class MockConnection:  # pragma: no cover - simple data holder
                def __init__(self) -> None:
                    self.result: dict[str, Any] | None = None

                def send_result(self, msg_id: str, result: dict[str, Any]) -> None:
                    self.result = result

            connection = MockConnection()
            msg = {
                "id": "humidity_control_sensor_context",
                "device_id": device_id,
            }

            await cmd.execute(cast(Any, connection), msg)

            if not connection.result or not connection.result.get("success"):
                _LOGGER.warning(
                    "Failed to get sensor_control context for %s", device_id
                )
                return None

            return connection.result
        except Exception as err:  # pragma: no cover - defensive logging
            _LOGGER.error(
                "Error getting sensor_control context for %s: %s", device_id, err
            )
            return None

    def _get_device_type_for_sensor_control(self, device_id: str) -> str | None:
        devices = self.hass.data.get(DOMAIN, {}).get("devices", [])
        target_colon = str(device_id).replace("_", ":")

        for device in devices:
            if isinstance(device, dict):
                raw_id = device.get("device_id")
                device_type = device.get("type")
            else:
                raw_id = device
                device_type = getattr(device, "_SLUG", None) or getattr(
                    device, "type", None
                )

            if raw_id is None:
                continue

            if isinstance(raw_id, str):
                resolved_id = raw_id
            else:
                resolved_id = None
                for attr in ("id", "device_id", "_id", "name"):
                    if hasattr(raw_id, attr):
                        value = getattr(raw_id, attr)
                        if value is not None:
                            resolved_id = str(value)
                            break
                if resolved_id is None:
                    resolved_id = str(raw_id)

            if resolved_id and resolved_id.replace("_", ":") == target_colon:
                return str(device_type) if device_type else None

        return None

    async def _get_sensor_control_overlay(
        self, device_id: str, base_mappings: dict[str, str]
    ) -> dict[str, Any]:
        try:
            from custom_components.ramses_extras.features.sensor_control import (
                resolver as sensor_control_resolver,
            )

            device_type = self._get_device_type_for_sensor_control(device_id)
            if not device_type:
                return {}

            resolver = sensor_control_resolver.SensorControlResolver(self.hass)
            sensor_result = await resolver.resolve_entity_mappings(
                device_id, device_type
            )

            merged_mappings = base_mappings.copy()
            merged_mappings.update(sensor_result["mappings"])

            return {
                "mappings": merged_mappings,
                "sources": sensor_result["sources"],
                "raw_internal": sensor_result.get("raw_internal"),
                "abs_humidity_inputs": sensor_result.get("abs_humidity_inputs", {}),
                "area_sensors": sensor_result.get("area_sensors", []),
                "aggregation": sensor_result.get("aggregation"),
            }
        except Exception as err:
            _LOGGER.error(
                "Failed to apply sensor_control overlays for %s: %s",
                device_id,
                err,
                exc_info=True,
            )
            return {}

    def _is_sensor_control_enabled(self) -> bool:
        """Check if sensor_control feature is enabled.

        :return: True if sensor_control is enabled, False otherwise
        """
        try:
            config_entry = self.hass.data.get(DOMAIN, {}).get("config_entry")
            if not config_entry:
                return False

            enabled_features = (
                config_entry.data.get("enabled_features")
                or config_entry.options.get("enabled_features")
                or {}
            )

            return bool(enabled_features.get("sensor_control", False))
        except Exception:
            return False

    async def start(self) -> None:
        """Start the humidity control automation.

        Initializes automation and begins monitoring.
        """
        _LOGGER.info("Starting humidity control automation")

        # Check if humidity_control feature is enabled
        if not self._is_feature_enabled():
            _LOGGER.info(
                "Humidity control feature is not enabled, skipping automation start"
            )
            return

        _LOGGER.debug("Humidity control feature is enabled, proceeding with startup")

        # Load configuration
        await self.config.async_load()

        _LOGGER.debug("Configuration loaded, starting base automation")

        self._automation_active = True
        try:
            await super().start()
        except Exception:
            self._automation_active = False
            raise

        _LOGGER.info("Humidity control automation started")

    async def _on_homeassistant_started(self, event: Event | None) -> None:
        await super()._on_homeassistant_started(event)
        if not self._automation_active or not self._is_feature_enabled():
            for active_device_id in list(self._humidity_demand_zones):
                self._sync_zone_demands(active_device_id, None)
            return
        await self._reconcile_startup_states()

    async def stop(self) -> None:
        _LOGGER.info("Stopping humidity control automation")

        self._automation_active = False
        for device_id in list(self._overrun_states):
            await self._cancel_overrun(device_id)
        for device_id in list(self._active_area_spikes):
            self._clear_active_area_spike(device_id)

        for device_id in list(self._active_indoor_spikes):
            self._clear_active_indoor_spike(device_id)

        for device_id in list(self._humidity_demand_zones):
            self._sync_zone_demands(device_id, None)

        devices_with_demands = self.fan_speed_arbiter.get_all_devices_with_demands()
        for device_id in devices_with_demands:
            demands = self.fan_speed_arbiter.get_active_demands(device_id)
            humidity_demands = [d for d in demands if d.feature_id == self.feature_id]
            if humidity_demands:
                _LOGGER.debug(
                    "Clearing humidity control fan demand for device %s",
                    device_id,
                )
                await self.fan_speed_arbiter.async_clear_demand(
                    device_id,
                    feature_id=self.feature_id,
                )

        await super().stop()

        _LOGGER.info("Humidity control automation stopped")

    async def _process_automation_logic(
        self, device_id: str, entity_states: Mapping[str, float | bool]
    ) -> None:
        """Process humidity control automation logic for a device.

        :param device_id: Device identifier
        :param entity_states: Validated entity state values (float or bool)
        """
        # Re-entrancy guard: skip if already processing this device
        if device_id in self._processing_devices:
            _LOGGER.debug("Already processing %s, skipping re-entrant call", device_id)
            return

        # Recently-processed guard: skip if we processed this device within
        # the cooldown window.  When a batch of RF packets arrives, multiple
        # entity state changes fire within the same millisecond; without
        # this guard each one triggers a full automation run even though
        # the underlying device state hasn't meaningfully changed.
        now_mono = time.monotonic()
        last_processed = self._last_processed_time.get(device_id, 0.0)
        if (now_mono - last_processed) < self._process_cooldown_seconds:
            _LOGGER.debug(
                "Recently processed %s (%.1fs ago), skipping redundant run",
                device_id,
                now_mono - last_processed,
            )
            return

        self._processing_devices.add(device_id)
        try:
            await self._process_automation_logic_inner(device_id, entity_states)
            self._last_processed_time[device_id] = time.monotonic()
        finally:
            self._processing_devices.discard(device_id)

    async def _process_automation_logic_inner(
        self, device_id: str, entity_states: Mapping[str, float | bool]
    ) -> None:
        """Inner automation logic (called under re-entrancy guard)."""
        if not self._automation_active or not self._is_feature_enabled():
            self._sync_zone_demands(device_id, None)
            return

        if self.fan_speed_arbiter.is_manual_override_active(device_id):
            self._sync_zone_demands(device_id, None)
            _LOGGER.debug(
                "Manual override active - skipping humidity control logic for %s",
                device_id,
            )
            return

        if not self.fan_speed_arbiter.is_extras_control_enabled(device_id):
            self._sync_zone_demands(device_id, None)
            _LOGGER.debug(
                "Extras control disabled - skipping humidity control logic for %s",
                device_id,
            )
            return

        # Check transport availability before processing
        if not self.is_device_transport_available(device_id):
            self._sync_zone_demands(device_id, None)
            _LOGGER.debug(
                "Transport unavailable - skipping humidity control logic for %s",
                device_id,
            )
            return

        # Check if switch is manually OFF - if so,
        #  don't run automation but keep switch state
        switch_state = entity_states.get("dehumidify")
        if switch_state is not None:
            switch_is_on = bool(switch_state)

            # If switch is OFF, stop automation but don't turn the switch off
            #  (it's already off)
            if not switch_is_on:
                # Idempotency check: if there are no active humidity demands
                # and dehumidify is not active, skip the command-sending
                # stop sequence.  This prevents an avalanche where each
                # command timeout (returning success=True) triggers another
                # run that sends another command, filling the send buffer.
                # The indicator is still set OFF (cheap, deduped by the
                # binary sensor's set_state guard).
                active_demands = self.fan_speed_arbiter.get_active_demands(device_id)
                has_humidity_demand = any(
                    d.feature_id == self.feature_id for d in active_demands
                )
                if not has_humidity_demand and not self._dehumidify_active:
                    _LOGGER.debug(
                        "Switch is OFF for device %s - already stopped, "
                        "skipping redundant command send",
                        device_id,
                    )
                    self._clear_active_area_spike(device_id)
                    self._sync_zone_demands(device_id, None)
                    await self._set_indicator_off(device_id)
                    return

                _LOGGER.info(
                    "Switch is OFF for device %s - clearing fan demand",
                    device_id,
                )
                # Always clear fan demand when switch is OFF, regardless of
                # dehumidify_active
                # This ensures fan returns to AUTO even if dehum wasn't active
                await self._stop_dehumidification_without_switch_change(device_id)
                self._clear_active_area_spike(device_id)
                self._sync_zone_demands(device_id, None)
                # Just update binary sensor to reflect inactive state
                await self._set_indicator_off(device_id)
                return

        # Switch is ON - run automation

        try:
            # Extract humidity values (these should be float)
            indoor_abs = float(entity_states.get("indoor_abs", 0.0))
            outdoor_abs = float(entity_states.get("outdoor_abs", 0.0))
            indoor_rh = float(entity_states.get("indoor_rh", 0.0))
            min_humidity = float(entity_states.get("min_humidity", 40.0))
            max_humidity = float(entity_states.get("max_humidity", 60.0))
            offset = float(entity_states.get("offset", 0.0))

            # Calculate decision with proper relative humidity logic
            decision = await self._evaluate_humidity_conditions(
                device_id,
                indoor_rh,
                indoor_abs,
                outdoor_abs,
                min_humidity,
                max_humidity,
                offset,
            )

            # Remember the triggers of the latest boost so the overrun can
            # keep the associated zone demands alive while it runs.
            decision_triggers = decision.get("active_triggers")
            if decision_triggers:
                self._last_boost_triggers[device_id] = list(decision_triggers)

            device_overruns = self._overrun_states.get(device_id) or {}
            start_overrun = (
                decision["action"] == "stop"
                and decision.get("humidity_role", "neutral") != "veto"
                and not device_overruns
                and bool(self._build_overrun_plan(device_id))
                and self._has_active_boost_demand(device_id)
            )

            # While an overrun is active (or about to start), retain the
            # zone demands of the still-running overrun triggers so zone
            # valves would stay open for the areas that triggered the boost.
            overrun_triggers: list[dict[str, Any]] | None = None
            if device_overruns:
                overrun_triggers = [
                    entry["trigger"]
                    for entry in device_overruns.values()
                    if entry.get("trigger")
                ] or None
            elif start_overrun:
                overrun_triggers = self._last_boost_triggers.get(device_id)
            if overrun_triggers:
                zone_decision = {**decision, "active_triggers": overrun_triggers}
            else:
                zone_decision = decision
            self._sync_zone_demands(device_id, zone_decision)

            # Apply decision
            if decision["action"] == "dehumidify":
                # Activate dehumidification: set fan HIGH, binary sensor ON
                await self._cancel_overrun(device_id)
                await self._activate_dehumidification(device_id, decision)
            elif decision["action"] == "stop":
                role = decision.get("humidity_role", "neutral")
                if role == "veto":
                    # Ventilating would make humidity worse — veto other
                    # features' ventilation demands.  A veto always wins
                    # over a running or pending overrun.
                    await self._cancel_overrun(device_id)
                    await self._set_fan_veto_and_binary_off(device_id, decision)
                elif device_overruns:
                    # Overrun in progress — the demands are already applied;
                    # the end timers clear them.  Setting the device-level
                    # minutes entity to 0 is a kill-switch for the overruns
                    # that use it as their source — area-configured overruns
                    # are unaffected because they do not track the entity.
                    if self._get_overrun_minutes(device_id) <= 0:
                        default_keys = [
                            key
                            for key, entry in device_overruns.items()
                            if entry.get("minutes_source") == "default"
                        ]
                        for key in default_keys:
                            await self._cancel_overrun(device_id, key)
                        device_overruns = self._overrun_states.get(device_id) or {}
                        if not device_overruns:
                            await self._clear_demand_and_binary_off(device_id, decision)
                elif start_overrun:
                    await self._start_overrun(device_id, decision)
                else:
                    # Neutral: humidity is fine, step aside and let other
                    # features (temp_control, co2_control) decide fan speed.
                    await self._clear_demand_and_binary_off(device_id, decision)

            # Update indicator based on decision
            await self._update_automation_status(device_id, decision)

        except Exception as e:
            _LOGGER.error("Automation logic error: %s", e)

    def _sync_zone_demands(
        self, device_id: str, decision: dict[str, Any] | None
    ) -> None:
        # TODO(zones): zone-steering (area trigger -> zone_id -> zone demand)
        # is verified by unit tests and code review only — it still needs
        # validation against real DIY-zone hardware measurements before the
        # zoned path can be considered field-proven.
        new_zones: set[str] = set()
        triggers: Any = None
        if isinstance(decision, dict):
            triggers = decision.get("active_triggers")

        triggers_list: list[dict[str, Any]] = []
        fan_zone_ids: set[str] = set()
        if isinstance(triggers, list):
            has_unzoned_trigger = False
            for item in triggers:
                if not isinstance(item, dict):
                    continue
                triggers_list.append(item)
                zone_id = str(item.get("zone_id") or "").strip()
                if zone_id:
                    new_zones.add(zone_id)
                else:
                    has_unzoned_trigger = True

            # An unzoned trigger is a house-level demand: it applies to
            # every configured zone, even alongside zoned triggers.
            if has_unzoned_trigger:
                zone_registry = get_zone_registry(self.hass)
                all_zones = zone_registry.get_zones_for_fan(device_id)
                for zone in all_zones:
                    zid = str(zone.get("zone_id") or "").strip()
                    if zid:
                        fan_zone_ids.add(zid)
                new_zones.update(fan_zone_ids)

        prev_zones = self._humidity_demand_zones.get(device_id, set())
        for zone_id in sorted(prev_zones - new_zones):
            self._zone_demand_registry.clear_demand(
                device_id, zone_id, DemandSource.HUMIDITY
            )

        if not new_zones:
            self._humidity_demand_zones.pop(device_id, None)
            return

        metadata_base: dict[str, Any] = {}
        if isinstance(decision, dict):
            metadata_base["control_mode"] = decision.get("control_mode")
            metadata_base["action"] = decision.get("action")

        for item in triggers_list:
            metadata = {
                **metadata_base,
                "area_id": item.get("area_id"),
                "label": item.get("label"),
                "rise_percent": item.get("rise_percent"),
                "current_rh": item.get("current_rh"),
                "current_abs": item.get("current_abs"),
                "baseline_abs": item.get("baseline_abs"),
            }

            zone_id = str(item.get("zone_id") or "").strip()
            if zone_id:
                self._zone_demand_registry.set_demand(
                    device_id,
                    zone_id,
                    DemandSource.HUMIDITY,
                    True,
                    metadata=metadata,
                )
                continue

            for zid in sorted(fan_zone_ids):
                self._zone_demand_registry.set_demand(
                    device_id,
                    zid,
                    DemandSource.HUMIDITY,
                    True,
                    metadata=metadata,
                )

        self._humidity_demand_zones[device_id] = new_zones

    async def _reconcile_startup_states(self) -> None:
        device_ids: set[str] = set()
        for state in self.hass.states.async_all("switch"):
            if not state.entity_id.startswith("switch.dehumidify_"):
                continue
            device_id = self._extract_device_id(state.entity_id)
            if device_id:
                device_ids.add(device_id)

        for device_id in sorted(device_ids):
            if not is_supported_humidity_device(self.hass, device_id):
                _LOGGER.debug(
                    "Skipping startup reconciliation for non-humidity device %s",
                    device_id,
                )
                continue

            try:
                entity_states = await self._get_device_entity_states(device_id)
            except ValueError as err:
                _LOGGER.debug(
                    "Skipping startup reconciliation for %s: %s", device_id, err
                )
                continue

            if not bool(entity_states.get("dehumidify")):
                await self._enforce_switch_off_state(device_id)
                await self._set_indicator_off(device_id)
                continue

            await self._process_automation_logic(device_id, entity_states)

    async def _enforce_switch_off_state(self, device_id: str) -> None:
        _LOGGER.info(
            "Balance switch OFF for %s - clearing humidity control fan demand",
            device_id,
        )
        await self._cancel_overrun(device_id)
        success = await self.fan_speed_arbiter.async_clear_demand(
            device_id,
            feature_id=self.feature_id,
        )
        _LOGGER.debug("Fan demand cleared for %s: success=%s", device_id, success)
        if not success:
            _LOGGER.warning(
                "Failed to enforce OFF balance state for device %s during startup",
                device_id,
            )
        self._dehumidify_active = False

    async def _set_indicator_off(self, device_id: str) -> None:
        """Set indicator to OFF when switch is off or automation stops."""
        try:
            entity_id = f"binary_sensor.dehumidifying_active_{device_id}"
            binary_sensor_entity = (
                self.hass.data.get("ramses_extras", {})
                .get("entities", {})
                .get(entity_id)
            )

            if binary_sensor_entity:
                binary_sensor_entity.set_state(
                    False, self._build_indicator_attributes(device_id, None)
                )
                _LOGGER.debug("Set indicator OFF for device %s", device_id)
            else:
                _LOGGER.warning(
                    "Binary sensor entity %s not found for setting off",
                    entity_id,
                )
        except Exception as e:
            _LOGGER.error("Failed to set indicator off for %s: %s", device_id, e)

    async def _evaluate_humidity_conditions(
        self,
        device_id: str,
        indoor_rh: float,
        indoor_abs: float,
        outdoor_abs: float,
        min_humidity: float,
        max_humidity: float,
        offset: float,
    ) -> dict[str, Any]:
        """Evaluate humidity conditions and make dehumidification decision.

        This implements proper decision logic with relative humidity priority.

        :param device_id: Device identifier
        :param indoor_rh: Indoor relative humidity
        :param indoor_abs: Indoor absolute humidity
        :param outdoor_abs: Outdoor absolute humidity
        :param min_humidity: Minimum relative humidity threshold
        :param max_humidity: Maximum relative humidity threshold
        :param offset: Humidity offset adjustment
        :return: Decision dictionary with action and reasoning
        """
        # Read all configured area sensors up front so the effective indoor
        # values can be aggregated before the threshold checks below.
        area_sensor_states = self._get_area_sensor_states(device_id)
        self._update_area_sensor_history(device_id, area_sensor_states)

        # Keep the pre-aggregation baseline: per-source spike/high-humidity
        # detection compares each area against "the rest of the house", so it
        # must not use the aggregated value (which may BE the area's own
        # reading under max/weighted strategies).
        baseline_indoor_rh = indoor_rh
        baseline_indoor_abs = indoor_abs

        indoor_rh, indoor_abs, indoor_source = self._aggregate_indoor_values(
            device_id, indoor_rh, indoor_abs, area_sensor_states
        )

        humidity_diff = outdoor_abs - indoor_abs
        adjusted_diff = humidity_diff + offset
        decision: dict[str, Any] = {
            "action": "stop",  # Default action
            "reasoning": [],
            "values": {
                "indoor_rh": indoor_rh,
                "indoor_abs": indoor_abs,
                "indoor_source": indoor_source,
                "outdoor_abs": outdoor_abs,
                "humidity_diff": humidity_diff,  # outdoor - indoor
                "adjusted_diff": adjusted_diff,
                "min_humidity": min_humidity,
                "max_humidity": max_humidity,
                "offset": offset,
            },
            "confidence": 0.0,
            "control_mode": "idle",
            # humidity_role determines how the arbiter treats this decision:
            #  "demand"  – wants ventilation (dehumidify)
            #  "veto"    – ventilating would make humidity worse, block others
            #  "neutral" – humidity is fine, let other features decide
            "humidity_role": "neutral",
        }

        # PRIORITY 1: High humidity check (relative humidity threshold) - ORIGINAL LOGIC
        if indoor_rh > max_humidity:
            if indoor_abs > outdoor_abs + offset:  # ORIGINAL COMPARISON
                decision["action"] = "dehumidify"
                decision["humidity_role"] = "demand"
                decision["reasoning"].append(
                    f"High indoor RH: {indoor_rh:.1f}% > {max_humidity:.1f}% "
                    f"with indoor abs ({indoor_abs:.2f}) > outdoor abs "
                    f"({outdoor_abs:.2f}) + offset ({offset:.2f})"
                )
                decision["confidence"] = 0.9
                decision["control_mode"] = "balance"
            elif abs(indoor_abs - outdoor_abs) <= offset:
                # About equal — ventilating won't help but won't hurt much.
                # Step aside and let temp_control / co2_control decide.
                decision["action"] = "stop"
                decision["humidity_role"] = "neutral"
                decision["reasoning"].append(
                    f"High indoor RH: {indoor_rh:.1f}% > {max_humidity:.1f}% "
                    f"but indoor abs ({indoor_abs:.2f}) ~= outdoor abs "
                    f"({outdoor_abs:.2f}) (within offset {offset:.2f})"
                )
                decision["confidence"] = 0.6
            else:
                # Outside is significantly wetter — veto ventilation.
                decision["action"] = "stop"
                decision["humidity_role"] = "veto"
                decision["reasoning"].append(
                    f"High indoor RH: {indoor_rh:.1f}% > {max_humidity:.1f}% "
                    f"but indoor abs ({indoor_abs:.2f}) <= outdoor abs "
                    f"({outdoor_abs:.2f}) + offset ({offset:.2f})"
                )
                decision["confidence"] = 0.6

        # PRIORITY 2: Low humidity check (relative humidity threshold) - ORIGINAL LOGIC
        elif indoor_rh < min_humidity:
            if indoor_abs < outdoor_abs - offset:  # ORIGINAL COMPARISON
                decision["action"] = "dehumidify"  # Bring in humid air
                decision["humidity_role"] = "demand"
                decision["reasoning"].append(
                    f"Low indoor RH: {indoor_rh:.1f}% < {min_humidity:.1f}% "
                    f"with indoor abs ({indoor_abs:.2f}) < outdoor abs "
                    f"({outdoor_abs:.2f}) - offset ({offset:.2f})"
                )
                decision["confidence"] = 0.8
                decision["control_mode"] = "balance"
            elif abs(indoor_abs - outdoor_abs) <= offset:
                # About equal — ventilating won't change much. Step aside.
                decision["action"] = "stop"
                decision["humidity_role"] = "neutral"
                decision["reasoning"].append(
                    f"Low indoor RH: {indoor_rh:.1f}% < {min_humidity:.1f}% "
                    f"but indoor abs ({indoor_abs:.2f}) ~= outdoor abs "
                    f"({outdoor_abs:.2f}) (within offset {offset:.2f})"
                )
                decision["confidence"] = 0.7
            else:
                # Outside is significantly drier — veto ventilation.
                decision["action"] = "stop"
                decision["humidity_role"] = "veto"
                decision["reasoning"].append(
                    f"Low indoor RH: {indoor_rh:.1f}% < {min_humidity:.1f}% "
                    f"but indoor abs ({indoor_abs:.2f}) >= outdoor abs "
                    f"({outdoor_abs:.2f}) - offset ({offset:.2f})"
                )
                decision["confidence"] = 0.7

        # PRIORITY 3: In acceptable range - Stay at normal speed
        else:
            decision["action"] = "stop"
            decision["humidity_role"] = "neutral"
            decision["reasoning"].append(
                f"Humidity in acceptable range (RH: {indoor_rh:.1f}%, "
                f"range: {min_humidity:.1f}% - {max_humidity:.1f}%)"
            )
            decision["confidence"] = 1.0

        # Additional checks for extreme absolute values
        if indoor_abs > 15.0:  # High absolute humidity
            decision["confidence"] = min(1.0, decision["confidence"] + 0.1)
            decision["reasoning"].append(
                f"High indoor absolute humidity: {indoor_abs:.1f} g/m³"
            )

        # Get indoor humidity spike configuration from sensor_control context
        sensor_ctx = self._latest_sensor_control_context.get(device_id) or {}
        sources = sensor_ctx.get("sources", {})
        indoor_humidity_source = sources.get("indoor_humidity", {})
        spike_config = {
            "enabled": bool(indoor_humidity_source.get("spike_enabled", False)),
            "spike_rise_percent": float(
                indoor_humidity_source.get("spike_rise_percent", 10.0)
            ),
            "spike_window_minutes": int(
                indoor_humidity_source.get("spike_window_minutes", 5)
            ),
            "spike_ignore_outdoor": bool(
                indoor_humidity_source.get("spike_ignore_outdoor", False)
            ),
        }

        # Evaluate area spikes (against the baseline indoor reading, not the
        # aggregated value — see comment above).
        active_spikes = self._evaluate_active_area_spikes(
            device_id=device_id,
            outdoor_abs=outdoor_abs,
            offset=offset,
            max_humidity=max_humidity,
            area_sensor_states=area_sensor_states,
        )
        detected_spikes = self._detect_area_spikes(
            device_id=device_id,
            indoor_abs=baseline_indoor_abs,
            outdoor_abs=outdoor_abs,
            offset=offset,
            max_humidity=max_humidity,
            area_sensor_states=area_sensor_states,
        )
        detected_high_humidity = self._detect_area_high_humidity(
            device_id=device_id,
            indoor_abs=baseline_indoor_abs,
            outdoor_abs=outdoor_abs,
            offset=offset,
            max_humidity=max_humidity,
            area_sensor_states=area_sensor_states,
        )
        combined_spikes = self._merge_area_spikes(
            active_spikes, [*detected_spikes, *detected_high_humidity]
        )

        # Evaluate indoor humidity spike — the spike trackers and history
        # belong to the primary (baseline) source, so use pre-aggregation
        # values here as well.
        active_indoor_spike = self._evaluate_active_indoor_spike(
            device_id=device_id,
            indoor_abs=baseline_indoor_abs,
            indoor_rh=baseline_indoor_rh,
            outdoor_abs=outdoor_abs,
            offset=offset,
            max_humidity=max_humidity,
            spike_ignore_outdoor=bool(spike_config.get("spike_ignore_outdoor", False)),
        )
        detected_indoor_spike = self._detect_indoor_spike(
            device_id=device_id,
            indoor_abs=baseline_indoor_abs,
            indoor_rh=baseline_indoor_rh,
            outdoor_abs=outdoor_abs,
            offset=offset,
            max_humidity=max_humidity,
            spike_config=spike_config,
        )

        # Use either active or detected indoor spike
        indoor_spike = active_indoor_spike or detected_indoor_spike

        if indoor_spike:
            self._active_indoor_spikes[device_id] = indoor_spike
            self._schedule_indoor_spike_recheck(
                device_id, int(indoor_spike.get("check_interval_minutes", 5))
            )
            decision = {
                "action": "dehumidify",
                "reasoning": [
                    (
                        "Indoor humidity spike detected: "
                        f"{indoor_spike['rise_percent']:.1f}% rise above baseline "
                        f"({indoor_spike['baseline_abs']:.2f} -> "
                        f"{indoor_spike['current_abs']:.2f} g/m³)"
                    )
                ],
                "values": {
                    **decision["values"],
                    "active_indoor_spike": True,
                    "indoor_baseline_abs": indoor_spike["baseline_abs"],
                    "indoor_rise_percent": indoor_spike["rise_percent"],
                },
                "confidence": 1.0,
                "control_mode": "spike_boost",
                "active_trigger": indoor_spike,
                "active_triggers": [indoor_spike],
            }
            # Clear area spikes when indoor spike takes over
            self._clear_active_area_spike(device_id)
        elif combined_spikes:
            self._set_active_area_spikes(device_id, combined_spikes)
            self._schedule_area_spike_recheck(
                device_id,
                min(
                    int(item.get("check_interval_minutes") or 1)
                    for item in combined_spikes
                ),
            )
            primary_spike = combined_spikes[0]
            trigger_labels = [
                str(item.get("label") or item.get("area_id"))
                for item in combined_spikes
            ]
            if primary_spike.get("trigger_kind") == "high_humidity":
                primary_detail = (
                    f"{primary_spike['label']} RH "
                    f"{float(primary_spike['current_rh']):.1f}% exceeds max "
                    f"{max_humidity:.1f}%"
                )
            else:
                primary_detail = (
                    f"{primary_spike['label']} is "
                    f"{primary_spike['rise_percent']:.1f}% above baseline"
                )
            decision = {
                "action": "dehumidify",
                "reasoning": [
                    (
                        "Area humidity demand for "
                        f"{', '.join(trigger_labels)}; primary trigger "
                        f"{primary_detail}"
                    )
                ],
                "values": {
                    **decision["values"],
                    "active_area_sensor": primary_spike.get("area_id"),
                    "active_area_abs": primary_spike["current_abs"],
                    "active_area_baseline_abs": primary_spike.get("baseline_abs"),
                    "active_area_rise_percent": primary_spike.get("rise_percent"),
                },
                "confidence": 1.0,
                "control_mode": "spike_boost",
                "active_trigger": primary_spike,
                "active_triggers": combined_spikes,
            }
            self._clear_active_indoor_spike(device_id)
        else:
            self._clear_active_area_spike(device_id)
            self._clear_active_indoor_spike(device_id)

        # Record decision
        self._decision_count += 1
        self._decision_history.append(decision)

        # Keep only recent decisions
        if len(self._decision_history) > 100:
            self._decision_history.pop(0)

        prev_action = (
            self._decision_history[-2]["action"]
            if len(self._decision_history) >= 2
            else None
        )
        if decision["action"] != prev_action and decision["reasoning"]:
            reasoning = "; ".join(decision["reasoning"])
            _LOGGER.debug(
                "Decision for %s: %s/%s (conf=%.2f, diff=%.2f, RH=%.1f%%): %s",
                device_id,
                decision["action"],
                decision.get("humidity_role", "?"),
                decision["confidence"],
                decision["values"]["adjusted_diff"],
                indoor_rh,
                reasoning,
            )

        return decision

    async def _async_handle_state_change(
        self, entity_id: str, old_state: State | None, new_state: State | None
    ) -> None:
        """Handle state changes with automation-specific processing.

        This method provides the async processing logic that derived classes
        can extend or override for feature-specific needs.

        :param entity_id: Entity that changed state
        :param old_state: Previous state (if any)
        :param new_state: New state
        """
        # State change handling - logging removed to reduce log volume

        # Skip if the state value didn't actually change
        if (
            new_state is not None
            and old_state is not None
            and old_state.state == new_state.state
        ):
            return

        # Check if feature is still enabled first
        if not self._is_feature_enabled():
            _LOGGER.debug(
                "Feature %s disabled, ignoring state change for %s",
                self.feature_id,
                entity_id,
            )
            return

        # Handle balance switch changes immediately (bypass validation cooldown)
        if "switch.dehumidify_" in entity_id:
            device_id = self._extract_device_id(entity_id)
            if device_id:
                new_switch_state = new_state.state if new_state else "unknown"
                _LOGGER.info(
                    "Balance switch changed for %s: %s -> processing immediately",
                    device_id,
                    new_switch_state,
                )
                try:
                    entity_states = await self._get_device_entity_states(device_id)
                    _LOGGER.debug(
                        "Balance switch %s: dehumidify=%s",
                        device_id,
                        entity_states.get("dehumidify"),
                    )
                    # An explicit switch toggle must not be swallowed by the
                    # processing cooldown of an unrelated sensor update.
                    self._last_processed_time.pop(device_id, None)
                    await self._process_automation_logic(device_id, entity_states)
                    self._cancel_balance_switch_retry(device_id)
                except ValueError as err:
                    msg = str(err)
                    if any(
                        k in msg
                        for k in ("not found", "state unavailable", "state unknown")
                    ):
                        _LOGGER.debug(
                            "Balance switch change for %s deferred "
                            "(entities not ready): %s",
                            device_id,
                            err,
                        )
                        self._schedule_balance_switch_retry(device_id)
                    else:
                        _LOGGER.error(
                            "Error processing balance switch change for %s: %s",
                            device_id,
                            err,
                        )
                except Exception as e:
                    _LOGGER.error(
                        "Error processing balance switch change for %s: %s",
                        device_id,
                        e,
                    )
                return

        # Call parent implementation for other entities
        await super()._async_handle_state_change(entity_id, old_state, new_state)

    async def _activate_dehumidification(
        self, device_id: str, decision: dict[str, Any]
    ) -> None:
        """Activate dehumidification for a device.

        :param device_id: Device identifier
        :param decision: Decision information
        """
        if self._dehumidify_active:
            return  # Already active

        try:
            success = await self.fan_speed_arbiter.async_set_demand(
                device_id,
                feature_id=self.feature_id,
                source_id="humidity_control",
                requested_speed="fan_high",
                priority=20,
                reason="humidity_dehumidify",
                metadata=decision,
            )
            if success:
                self._dehumidify_active = True
                switch_success = await self.services.async_activate_dehumidification(
                    device_id
                )
                if not switch_success:
                    self._dehumidify_active = False
                    rollback = await self.fan_speed_arbiter.async_clear_demand(
                        device_id,
                        feature_id=self.feature_id,
                        source_id="humidity_control",
                    )
                    if not rollback:
                        _LOGGER.warning(
                            "Failed to roll back fan state after switch activation "
                            "failure for device %s",
                            device_id,
                        )
                    return
            else:
                _LOGGER.warning(
                    "Failed to set fan speed to high for device %s",
                    device_id,
                )
                await self.services.async_deactivate_dehumidification(device_id)
                self._dehumidify_active = False

            self._active_cycles += 1

            # Log activation
            reasoning = "; ".join(decision["reasoning"])
            _LOGGER.info("Dehumidification activated: %s", reasoning)

        except Exception as e:
            _LOGGER.error("Failed to activate dehumidification: %s", e)

    def _get_overrun_minutes(self, device_id: str) -> float:
        """Return the configured overrun duration in minutes (0 = disabled)."""
        device_key = device_id.replace(":", "_")
        entity_id = f"number.overrun_minutes_{device_key}"
        state = self.hass.states.get(entity_id)
        if state and state.state not in ("unavailable", "unknown"):
            try:
                return max(0.0, float(state.state))
            except ValueError, TypeError:
                pass
        return 0.0

    def _get_overrun_speed(self, device_id: str) -> str:
        """Return the configured overrun fan speed command name."""
        device_key = device_id.replace(":", "_")
        entity_id = f"select.overrun_speed_{device_key}"
        state = self.hass.states.get(entity_id)
        if state and state.state in ("low", "medium"):
            return f"fan_{state.state}"
        return "fan_medium"

    def _has_active_boost_demand(self, device_id: str) -> bool:
        """Return True if humidity control currently boosts this device."""
        demands = self.fan_speed_arbiter.get_active_demands(device_id)
        return any(
            demand.feature_id == self.feature_id
            and demand.requested_speed == "fan_high"
            for demand in demands
        )

    async def _cancel_overrun(self, device_id: str, key: str | None = None) -> None:
        """Cancel running or pending overruns for a device.

        :param device_id: Device identifier
        :param key: When given, cancel only that overrun; otherwise all.
        """
        device_handles = self._overrun_timer_handles.get(device_id) or {}
        device_states = self._overrun_states.get(device_id) or {}
        keys = [key] if key is not None else list(device_states)
        for overrun_key in keys:
            handle = device_handles.pop(overrun_key, None)
            if handle is not None:
                handle()
            entry = device_states.pop(overrun_key, None)
            if entry is None:
                continue
            # Clear the overrun's own demand slot — unlike the v1 shared
            # slot, per-area demands are not implicitly overwritten by a
            # subsequent boost/veto, so cancellation must be explicit.
            await self.fan_speed_arbiter.async_clear_demand(
                device_id,
                feature_id=self.feature_id,
                source_id=f"humidity_overrun:{overrun_key}",
            )
        if not device_states:
            self._overrun_states.pop(device_id, None)
            self._overrun_timer_handles.pop(device_id, None)

    def _resolve_overrun_params(
        self, device_id: str, trigger: dict[str, Any] | None
    ) -> tuple[float, str, str]:
        """Resolve the overrun minutes/speed for one boost trigger.

        Area sensor config may carry ``overrun_minutes``/``overrun_speed``
        overrides; otherwise the device-level entities apply.

        :param device_id: Device identifier
        :param trigger: Boost trigger dict (or None for the fallback)
        :return: (minutes, fan speed command, minutes source) where the
            source is ``"area"`` for a config override or ``"default"``.
        """
        minutes_cfg = trigger.get("overrun_minutes") if trigger else None
        if minutes_cfg is not None:
            try:
                minutes = max(0.0, float(minutes_cfg))
                minutes_source = "area"
            except ValueError, TypeError:
                minutes = self._get_overrun_minutes(device_id)
                minutes_source = "default"
        else:
            minutes = self._get_overrun_minutes(device_id)
            minutes_source = "default"

        speed_cfg = str(trigger.get("overrun_speed") or "") if trigger else ""
        if speed_cfg in ("low", "medium"):
            speed = f"fan_{speed_cfg}"
        else:
            speed = self._get_overrun_speed(device_id)
        return minutes, speed, minutes_source

    def _build_overrun_plan(self, device_id: str) -> list[dict[str, Any]]:
        """Build the per-trigger overrun plan for a device.

        Every trigger of the ending boost gets its own overrun demand and
        timer, so concurrent overruns can run at different speeds and
        durations per area.  Without retained triggers (e.g. the boost
        started before a restart) a single default-keyed entry preserves
        the device-level behaviour.

        :param device_id: Device identifier
        :return: Plan entries with key/minutes/speed/minutes_source/trigger,
            excluding entries that resolve to zero minutes.
        """
        triggers = list(self._last_boost_triggers.get(device_id) or [])
        if not triggers:
            minutes, speed, minutes_source = self._resolve_overrun_params(
                device_id, None
            )
            if minutes <= 0:
                return []
            return [
                {
                    "key": "indoor",
                    "minutes": minutes,
                    "speed": speed,
                    "minutes_source": minutes_source,
                    "trigger": None,
                }
            ]

        plan: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        for trigger in triggers:
            key = str(trigger.get("area_id") or "indoor")
            if key in seen_keys:
                continue
            seen_keys.add(key)
            minutes, speed, minutes_source = self._resolve_overrun_params(
                device_id, trigger
            )
            if minutes <= 0:
                continue
            plan.append(
                {
                    "key": key,
                    "minutes": minutes,
                    "speed": speed,
                    "minutes_source": minutes_source,
                    "trigger": trigger,
                }
            )
        return plan

    async def _start_overrun(self, device_id: str, decision: dict[str, Any]) -> None:
        """Start the post-boost overrun for a device.

        The fan keeps running at the configured (lower) speed for the
        configured number of minutes after a boost ends, similar to the
        built-in overrun of e.g. Orcon humidity control.  Each trigger of
        the boost gets its own demand slot (``humidity_overrun:<key>``) and
        end timer; the arbiter resolves concurrent overruns by highest
        speed exactly like cross-feature demands.

        :param device_id: Device identifier
        :param decision: Decision information
        """
        plan = self._build_overrun_plan(device_id)
        if not plan:
            await self._clear_demand_and_binary_off(device_id, decision)
            return

        started: list[str] = []
        try:
            # Post the overrun demands before clearing the boost slot:
            # while the boost demand is still active it wins the resolution,
            # so no intermediate-speed commands reach the fan.  Clearing the
            # boost slot afterwards resolves straight to the winning overrun
            # speed in a single step.
            for entry in plan:
                success = await self.fan_speed_arbiter.async_set_demand(
                    device_id,
                    feature_id=self.feature_id,
                    requested_speed=entry["speed"],
                    source_id=f"humidity_overrun:{entry['key']}",
                    priority=10,
                    reason="humidity_overrun",
                    metadata={
                        **decision,
                        "trigger_area_id": entry["key"],
                    },
                )
                if not success:
                    _LOGGER.warning(
                        "Failed to start humidity overrun %s for device %s",
                        entry["key"],
                        device_id,
                    )
                    continue

                device_states = self._overrun_states.setdefault(device_id, {})
                device_states[entry["key"]] = {
                    "speed": entry["speed"],
                    "minutes": entry["minutes"],
                    "minutes_source": entry["minutes_source"],
                    "trigger": entry["trigger"],
                }

                def _on_timer(_: datetime, key: str = entry["key"]) -> None:
                    def _create_task() -> None:
                        self.hass.async_create_task(
                            self._async_overrun_finished(device_id, key)
                        )

                    self.hass.loop.call_soon_threadsafe(_create_task)

                device_handles = self._overrun_timer_handles.setdefault(device_id, {})
                device_handles[entry["key"]] = async_call_later(
                    self.hass,
                    timedelta(minutes=entry["minutes"]),
                    _on_timer,
                )
                started.append(
                    f"{entry['key']}={entry['speed']}/{entry['minutes']:.0f}m"
                )

            if not started:
                await self._clear_demand_and_binary_off(device_id, decision)
                return

            # The v1 overrun overwrote the boost demand's own slot; the
            # per-area slots do not, so the boost demand must be cleared
            # explicitly or the fan would stay at boost speed forever.
            await self.fan_speed_arbiter.async_clear_demand(
                device_id,
                feature_id=self.feature_id,
                source_id="humidity_control",
            )

            self._dehumidify_active = False
            _LOGGER.info(
                "Humidity overrun started for %s: %s",
                device_id,
                ", ".join(started),
            )

        except Exception as e:
            _LOGGER.error("Failed to start humidity overrun: %s", e)

    async def _async_overrun_finished(self, device_id: str, key: str) -> None:
        """Finish one overrun: clear its fan demand and re-evaluate.

        Other areas' overruns may still be running — only when the last
        one ends are the retained triggers dropped and conditions
        re-evaluated.

        :param device_id: Device identifier
        :param key: Overrun key (area id or ``"indoor"``)
        """
        device_states = self._overrun_states.get(device_id) or {}
        device_handles = self._overrun_timer_handles.get(device_id) or {}
        state = device_states.pop(key, None)
        device_handles.pop(key, None)
        if not device_states:
            self._overrun_states.pop(device_id, None)
            self._overrun_timer_handles.pop(device_id, None)
        if state is None:
            return

        # Only clear the demand if it is still our overrun demand — a
        # newer boost or veto may have replaced it in the meantime.
        demands = self.fan_speed_arbiter.get_active_demands(device_id)
        overrun_active = any(
            demand.feature_id == self.feature_id and demand.reason == "humidity_overrun"
            for demand in demands
        )
        if overrun_active:
            success = await self.fan_speed_arbiter.async_clear_demand(
                device_id,
                feature_id=self.feature_id,
                source_id=f"humidity_overrun:{key}",
            )
            if not success:
                _LOGGER.warning(
                    "Failed to clear humidity overrun demand %s for device %s",
                    key,
                    device_id,
                )

        remaining = self._overrun_states.get(device_id) or {}
        if remaining:
            # Other overruns still run — keep their zone demands alive and
            # refresh the indicator: nothing re-evaluates the automation
            # while spikes are inactive, so the stepped-down overrun_speed
            # attribute would otherwise go stale until the final expiry.
            remaining_triggers = [
                entry["trigger"] for entry in remaining.values() if entry.get("trigger")
            ]
            self._sync_zone_demands(
                device_id,
                {"active_triggers": remaining_triggers} if remaining_triggers else None,
            )
            await self._update_automation_status(
                device_id,
                {
                    "action": "stop",
                    "reasoning": [f"Overrun {key} finished"],
                    "confidence": 1.0,
                },
            )
        else:
            self._sync_zone_demands(device_id, None)
            self._last_boost_triggers.pop(device_id, None)
        _LOGGER.info("Humidity overrun %s finished for %s", key, device_id)

        # Re-evaluate immediately once the last overrun ends: humidity may
        # have risen again in the meantime, in which case the normal
        # decision logic takes over.  While other overruns still run, the
        # demand change alone is enough.
        if self._overrun_states.get(device_id):
            return
        if not self._automation_active or not self._is_feature_enabled():
            await self._set_indicator_off(device_id)
            return
        if not self.is_device_transport_available(device_id):
            # The overrun was a timed commitment: its completion must not
            # be gated on transport state.  The demands are already cleared
            # above (the arbiter still applies the resulting fan_auto —
            # safe-direction commands are never blocked) — but the gated
            # evaluation below would return early and leave the indicator
            # on forever.  Finish the logical state machine now; normal
            # control resumes once the device proves liveness again.
            _LOGGER.info(
                "Completing humidity overrun for %s while transport is "
                "unavailable - fan command is best-effort",
                device_id,
            )
            self._dehumidify_active = False
            self._clear_active_area_spike(device_id)
            self._clear_active_indoor_spike(device_id)
            await self._set_indicator_off(device_id)
            return
        try:
            entity_states = await self._get_device_entity_states(device_id)
        except ValueError as err:
            _LOGGER.debug("Skipping post-overrun evaluation for %s: %s", device_id, err)
            await self._set_indicator_off(device_id)
            return
        await self._process_automation_logic(device_id, entity_states)

    async def _deactivate_dehumidification(
        self, device_id: str, decision: dict[str, Any]
    ) -> None:
        """Deactivate dehumidification for a device.

        :param device_id: Device identifier
        :param decision: Decision information
        """
        if not self._dehumidify_active:
            return  # Already inactive

        try:
            success = await self.fan_speed_arbiter.async_clear_demand(
                device_id,
                feature_id=self.feature_id,
                source_id="humidity_control",
            )
            if not success:
                _LOGGER.warning(
                    "Failed to set fan to auto mode for device %s",
                    device_id,
                )
            self._dehumidify_active = False
            await self.services.async_deactivate_dehumidification(device_id)

            reasoning = "; ".join(decision["reasoning"])
            _LOGGER.info("Dehumidification deactivated: %s", reasoning)

        except Exception as e:
            _LOGGER.error("Failed to deactivate dehumidification: %s", e)

    async def _set_fan_low_and_binary_off(
        self, device_id: str, decision: dict[str, Any]
    ) -> None:
        """Set fan to low speed and turn off binary sensor (don't touch switch).

        :param device_id: Device identifier
        :param decision: Decision information
        """
        try:
            was_dehumidify_active = self._dehumidify_active
            success = await self.fan_speed_arbiter.async_set_demand(
                device_id,
                feature_id=self.feature_id,
                source_id="humidity_control",
                requested_speed="fan_low",
                priority=5,
                reason="humidity_balance_idle",
                metadata=decision,
            )
            if not success:
                _LOGGER.warning(
                    "Failed to set fan to low mode for device %s",
                    device_id,
                )

            self._dehumidify_active = False
            if decision.get("control_mode") != "spike_boost":
                self._clear_active_area_spike(device_id)
                self._clear_active_indoor_spike(device_id)

            if was_dehumidify_active:
                reasoning = "; ".join(decision["reasoning"])
                _LOGGER.info(
                    "Fan set to LOW mode (humidity balancing stopped): %s",
                    reasoning,
                )

        except Exception as e:
            _LOGGER.error("Failed to set fan to auto mode: %s", e)

    async def _set_fan_veto_and_binary_off(
        self, device_id: str, decision: dict[str, Any]
    ) -> None:
        """Veto ventilation: block other features from ventilating.

        Used when ventilating would make humidity worse (e.g. outside is
        wetter than inside while indoor RH is already high).
        Sets a veto demand with high priority so the arbiter overrides
        any temp_control / co2_control ventilation requests.

        :param device_id: Device identifier
        :param decision: Decision information
        """
        try:
            was_dehumidify_active = self._dehumidify_active
            success = await self.fan_speed_arbiter.async_set_demand(
                device_id,
                feature_id=self.feature_id,
                source_id="humidity_control",
                requested_speed="fan_low",
                priority=100,
                reason="humidity_veto",
                is_veto=True,
                metadata=decision,
            )
            if not success:
                _LOGGER.warning(
                    "Failed to set fan veto for device %s",
                    device_id,
                )

            self._dehumidify_active = False
            if decision.get("control_mode") != "spike_boost":
                self._clear_active_area_spike(device_id)
                self._clear_active_indoor_spike(device_id)

            if was_dehumidify_active:
                reasoning = "; ".join(decision["reasoning"])
                _LOGGER.info(
                    "Humidity veto (blocking ventilation): %s",
                    reasoning,
                )

        except Exception as e:
            _LOGGER.error("Failed to set fan veto: %s", e)

    async def _clear_demand_and_binary_off(
        self, device_id: str, decision: dict[str, Any]
    ) -> None:
        """Neutral: clear humidity demand and let other features decide.

        Used when humidity is within range or about equal between inside
        and outside.  Does not set any fan speed — steps aside so
        temp_control / co2_control can decide.

        :param device_id: Device identifier
        :param decision: Decision information
        """
        try:
            was_dehumidify_active = self._dehumidify_active
            success = await self.fan_speed_arbiter.async_clear_demand(
                device_id,
                feature_id=self.feature_id,
                source_id="humidity_control",
            )
            if not success:
                _LOGGER.warning(
                    "Failed to clear humidity demand for device %s",
                    device_id,
                )

            self._dehumidify_active = False
            if decision.get("control_mode") != "spike_boost":
                self._clear_active_area_spike(device_id)
                self._clear_active_indoor_spike(device_id)

            if was_dehumidify_active:
                reasoning = "; ".join(decision["reasoning"])
                _LOGGER.info(
                    "Humidity neutral (stepping aside): %s",
                    reasoning,
                )

        except Exception as e:
            _LOGGER.error("Failed to clear humidity demand: %s", e)

    async def _stop_dehumidification_without_switch_change(
        self, device_id: str
    ) -> None:
        """Stop dehumidification without changing switch state.

        :param device_id: Device identifier
        """
        _LOGGER.debug(
            "Stopping dehumidification for %s (switch OFF) - clearing fan demand",
            device_id,
        )
        # An explicit switch-off ends the whole program — no overrun.
        await self._cancel_overrun(device_id)

        try:
            _LOGGER.debug("Clearing humidity control fan demand for %s", device_id)
            success = await self.fan_speed_arbiter.async_clear_demand(
                device_id,
                feature_id=self.feature_id,
                source_id="humidity_control",
            )
            _LOGGER.debug("Fan demand cleared for %s: success=%s", device_id, success)
            if not success:
                _LOGGER.warning(
                    "Failed to set fan to auto mode for device %s",
                    device_id,
                )

            self._dehumidify_active = False

            _LOGGER.debug(
                "Humidity balancing stopped for %s (switch already off, "
                "respecting user choice)",
                device_id,
            )

        except Exception as e:
            _LOGGER.error("Failed to stop dehumidification: %s", e)

    async def _update_automation_status(
        self, device_id: str, decision: dict[str, Any]
    ) -> None:
        """Update automation status entity.

        :param device_id: Device identifier
        :param decision: Decision information
        """
        # Update binary sensor directly via stored entity reference
        try:
            is_active = decision["action"] == "dehumidify" or (
                device_id in self._overrun_states
            )
            entity_id = f"binary_sensor.dehumidifying_active_{device_id}"

            # Get entity from stored references
            binary_sensor_entity = (
                self.hass.data.get("ramses_extras", {})
                .get("entities", {})
                .get(entity_id)
            )

            if binary_sensor_entity:
                attrs = self._build_indicator_attributes(device_id, decision)
                _LOGGER.debug(
                    "Updating indicator %s: is_on=%s overrun_speed=%s "
                    "control_mode=%s (entity obj %x, entity_id=%s)",
                    entity_id,
                    is_active,
                    attrs.get("overrun_speed"),
                    attrs.get("control_mode"),
                    id(binary_sensor_entity),
                    getattr(binary_sensor_entity, "entity_id", "?"),
                )
                binary_sensor_entity.set_state(is_active, attrs)
            else:
                _LOGGER.warning(
                    "Binary sensor entity %s not found in stored entities",
                    entity_id,
                )
        except Exception as e:
            _LOGGER.error("Failed to update binary sensor for %s: %s", device_id, e)

    def _build_indicator_attributes(
        self, device_id: str, decision: dict[str, Any] | None
    ) -> dict[str, Any]:
        attrs: dict[str, Any] = {}

        if decision is not None:
            action = decision.get("action")
            if isinstance(action, str):
                attrs["action"] = action

            control_mode = decision.get("control_mode")
            if isinstance(control_mode, str):
                attrs["control_mode"] = control_mode

            reason = decision.get("reason")
            if isinstance(reason, str):
                attrs["reason"] = reason

            confidence = decision.get("confidence")
            if isinstance(confidence, (int, float)):
                attrs["confidence"] = float(confidence)

            diff = decision.get("difference")
            if isinstance(diff, (int, float)):
                attrs["difference"] = float(diff)

            # Add active trigger details if present
            active_trigger = decision.get("active_trigger")
            if isinstance(active_trigger, dict):
                attrs["active_trigger_area_id"] = active_trigger.get("area_id")
                attrs["active_trigger_label"] = active_trigger.get("label")
                attrs["active_trigger_rise_percent"] = active_trigger.get(
                    "rise_percent"
                )

            # Use active_triggers from decision if available
            decision_triggers = decision.get("active_triggers")
            if decision_triggers and isinstance(decision_triggers, list):
                trigger_labels = [
                    self._format_active_trigger_label(t) for t in decision_triggers
                ]
                attrs["active_triggers"] = ", ".join(trigger_labels)
                attrs["active_trigger_labels"] = trigger_labels
                attrs["active_trigger_labels_text"] = ", ".join(trigger_labels)
                # Source ids (area_ids) so cards can highlight the active area
                attrs["active_trigger_source_ids"] = [
                    str(t.get("area_id"))
                    for t in decision_triggers
                    if isinstance(t, dict) and t.get("area_id")
                ]
                # Set next check interval from the first trigger
                if decision_triggers:
                    attrs["next_check_interval_minutes"] = decision_triggers[0].get(
                        "check_interval_minutes", 1
                    )

        # If no decision triggers, check active area spikes
        if not attrs.get("active_triggers"):
            area_spikes = self._get_active_area_spikes(device_id)
            active_triggers = [
                self._format_active_trigger_label(item) for item in area_spikes
            ]
            if active_triggers:
                attrs["active_triggers"] = ", ".join(active_triggers)
                attrs["active_trigger_labels"] = active_triggers
                attrs["active_trigger_labels_text"] = ", ".join(active_triggers)
                attrs["active_trigger_source_ids"] = [
                    str(item.get("area_id"))
                    for item in area_spikes
                    if isinstance(item, dict) and item.get("area_id")
                ]
                # Set next check interval from the first trigger
                first_trigger = area_spikes[0] if area_spikes else None
                if first_trigger:
                    attrs["next_check_interval_minutes"] = first_trigger.get(
                        "check_interval_minutes", 1
                    )
                    # Set active_trigger details from the first area spike
                    attrs["active_trigger_area_id"] = first_trigger.get("area_id")
                    attrs["active_trigger_label"] = first_trigger.get("label")
                    attrs["active_trigger_rise_percent"] = first_trigger.get(
                        "rise_percent"
                    )
                # Override control_mode for active area spikes
                attrs["control_mode"] = "spike_boost"

        # Check for active indoor spike if no decision active_trigger
        if not attrs.get("active_trigger_area_id"):
            indoor_spike = self._active_indoor_spikes.get(device_id)
            if indoor_spike:
                attrs["active_trigger_area_id"] = indoor_spike.get("area_id")
                attrs["active_trigger_label"] = indoor_spike.get("label")
                attrs["active_trigger_rise_percent"] = indoor_spike.get("rise_percent")
                attrs["next_check_interval_minutes"] = indoor_spike.get(
                    "check_interval_minutes", 5
                )
                indoor_area_id = indoor_spike.get("area_id")
                if indoor_area_id:
                    attrs["active_trigger_source_ids"] = [str(indoor_area_id)]
                # Override control_mode for indoor spike
                attrs["control_mode"] = "spike_boost"

        overrun_state = self._overrun_states.get(device_id)
        if overrun_state:
            attrs["control_mode"] = "overrun"
            attrs["overrun_active"] = True
            # overrun_speed is the effective speed — the highest concurrent
            # one, which is what the arbiter actually runs the fan at;
            # overrun_speeds lists every active overrun for detail.
            speed_order = {"fan_low": 0, "fan_medium": 1, "fan_high": 2}
            speeds = [str(entry.get("speed", "")) for entry in overrun_state.values()]
            attrs["overrun_speed"] = max(
                speeds, key=lambda s: speed_order.get(s, 0), default=""
            )
            attrs["overrun_speeds"] = sorted(set(speeds))
            attrs["overrun_areas"] = sorted(overrun_state)

        return attrs

    def _get_area_sensor_states(self, device_id: str) -> list[dict[str, Any]]:
        sensor_ctx = self._latest_sensor_control_context.get(device_id) or {}
        area_sensors = sensor_ctx.get("area_sensors") or []
        if not isinstance(area_sensors, list):
            return []

        result: list[dict[str, Any]] = []
        for item in area_sensors:
            if not isinstance(item, dict):
                continue
            temp_entity = str(item.get("temperature_entity") or "").strip()
            humidity_entity = str(item.get("humidity_entity") or "").strip()
            if not temp_entity or not humidity_entity:
                continue

            temp_state = self.hass.states.get(temp_entity)
            humidity_state = self.hass.states.get(humidity_entity)
            current_abs = self._calculate_absolute_humidity_from_states(
                temp_state, humidity_state
            )
            current_rh: float | None = None
            if humidity_state and humidity_state.state not in [
                "unavailable",
                "unknown",
                "uninitialized",
            ]:
                try:
                    current_rh = float(humidity_state.state)
                except ValueError:
                    current_rh = None
            result.append(
                {
                    **item,
                    "current_abs": current_abs,
                    "current_rh": current_rh,
                }
            )

        return result

    def _calculate_absolute_humidity_from_states(
        self, temp_state: State | None, humidity_state: State | None
    ) -> float | None:
        if not temp_state or not humidity_state:
            return None
        if temp_state.state in ["unavailable", "unknown", "uninitialized"]:
            return None
        if humidity_state.state in ["unavailable", "unknown", "uninitialized"]:
            return None

        try:
            temp = float(temp_state.state)
            humidity = float(humidity_state.state)
        except ValueError:
            return None

        if not (0 <= humidity <= 100):
            return None

        from custom_components.ramses_extras.framework.helpers.common import (
            calculate_absolute_humidity,
        )

        result = calculate_absolute_humidity(temp, humidity)
        return float(result) if result is not None else None

    def _update_area_sensor_history(
        self, device_id: str, area_sensor_states: list[dict[str, Any]]
    ) -> None:
        device_history = self._area_history.setdefault(device_id, {})
        now = time.time()
        max_window_seconds = max(
            [
                int(item.get("spike_window_minutes") or 1) * 60
                for item in area_sensor_states
                if item.get("spike_window_minutes") is not None
            ]
            or [60]
        )
        trim_before = now - max_window_seconds - 60

        for item in area_sensor_states:
            area_id = str(item.get("area_id") or "").strip()
            current_abs = item.get("current_abs")
            if not area_id or current_abs is None:
                continue
            source_history = device_history.setdefault(area_id, [])
            source_history.append({"ts": now, "abs": float(current_abs)})
            device_history[area_id] = [
                entry for entry in source_history if entry["ts"] >= trim_before
            ]

    def _detect_area_spikes(
        self,
        device_id: str,
        indoor_abs: float,
        outdoor_abs: float,
        offset: float,
        max_humidity: float,
        area_sensor_states: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        spikes: list[dict[str, Any]] = []
        device_history = self._area_history.get(device_id, {})

        for item in area_sensor_states:
            area_id = str(item.get("area_id") or "").strip()
            if not area_id or not bool(item.get("enabled", True)):
                continue

            current_abs = item.get("current_abs")
            if current_abs is None:
                continue
            history = device_history.get(area_id, [])
            if not history:
                continue

            window_minutes = int(item.get("spike_window_minutes") or 1)
            threshold_percent = float(item.get("spike_rise_percent") or 0.0)
            window_start = time.time() - (window_minutes * 60)
            window_values = [
                entry["abs"] for entry in history if entry["ts"] >= window_start
            ]
            if not window_values:
                continue

            baseline_abs = min(window_values)
            if baseline_abs <= 0:
                continue

            rise_percent = ((float(current_abs) - baseline_abs) / baseline_abs) * 100.0
            if rise_percent < threshold_percent:
                continue
            # When spike_ignore_outdoor is enabled for this area, only
            # require the area's absolute humidity to exceed the indoor
            # absolute humidity (ventilation should still help vs. the
            # rest of the house).  The outdoor comparison is skipped so
            # that high outdoor humidity does not suppress extraction.
            if bool(item.get("spike_ignore_outdoor", False)):
                if float(current_abs) <= indoor_abs:
                    continue
            elif float(current_abs) <= max(indoor_abs, outdoor_abs + offset):
                continue
            current_rh = item.get("current_rh")
            if current_rh is None:
                _LOGGER.debug(
                    "Ignoring area spike candidate for %s/%s: missing current RH",
                    device_id,
                    area_id,
                )
                continue
            if float(current_rh) <= max_humidity:
                _LOGGER.debug(
                    (
                        "Ignoring area spike candidate for %s/%s: RH %.1f%% "
                        "<= max %.1f%%"
                    ),
                    device_id,
                    area_id,
                    float(current_rh),
                    max_humidity,
                )
                continue

            spikes.append(
                {
                    "area_id": area_id,
                    "label": str(item.get("label") or area_id),
                    "baseline_abs": baseline_abs,
                    "current_abs": float(current_abs),
                    "current_rh": float(current_rh),
                    "rise_percent": rise_percent,
                    "trigger_kind": "area_spike",
                    "spike_window_minutes": window_minutes,
                    "check_interval_minutes": int(
                        item.get("check_interval_minutes") or 1
                    ),
                    "temperature_entity": item.get("temperature_entity"),
                    "humidity_entity": item.get("humidity_entity"),
                    "zone_id": item.get("zone_id"),
                    # Per-area overrun overrides (absent = device-level fallback)
                    "overrun_minutes": item.get("overrun_minutes"),
                    "overrun_speed": item.get("overrun_speed"),
                    "triggered_at": time.time(),
                }
            )

        return sorted(
            spikes,
            key=lambda item: (
                float(item.get("rise_percent") or 0.0),
                float(item.get("current_abs") or 0.0),
            ),
            reverse=True,
        )

    def _detect_area_spike(
        self,
        device_id: str,
        indoor_abs: float,
        outdoor_abs: float,
        offset: float,
        area_sensor_states: list[dict[str, Any]],
        max_humidity: float = 60.0,
    ) -> dict[str, Any] | None:
        spikes = self._detect_area_spikes(
            device_id=device_id,
            indoor_abs=indoor_abs,
            outdoor_abs=outdoor_abs,
            offset=offset,
            max_humidity=max_humidity,
            area_sensor_states=area_sensor_states,
        )
        return spikes[0] if spikes else None

    def _detect_area_high_humidity(
        self,
        device_id: str,
        indoor_abs: float,
        outdoor_abs: float,
        offset: float,
        max_humidity: float,
        area_sensor_states: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Detect static high-humidity triggers from flagged area sensors.

        Area sensors with ``trigger_on_high_humidity`` enabled demand
        dehumidification whenever their RH exceeds ``max_humidity`` — no
        historical rise is required.  The same absolute-humidity safety
        comparison used for spikes applies: the area must be wetter than
        both the indoor baseline and the outdoors (plus offset), unless
        ``spike_ignore_outdoor`` skips the outdoor comparison.
        """
        triggers: list[dict[str, Any]] = []

        for item in area_sensor_states:
            area_id = str(item.get("area_id") or "").strip()
            if not area_id or not bool(item.get("enabled", True)):
                continue
            if not bool(item.get("trigger_on_high_humidity", False)):
                continue

            current_rh = item.get("current_rh")
            current_abs = item.get("current_abs")
            if current_rh is None or current_abs is None:
                continue
            if float(current_rh) <= max_humidity:
                continue
            if bool(item.get("spike_ignore_outdoor", False)):
                if float(current_abs) <= indoor_abs:
                    continue
            elif float(current_abs) <= max(indoor_abs, outdoor_abs + offset):
                continue

            triggers.append(
                {
                    "area_id": area_id,
                    "label": str(item.get("label") or area_id),
                    "baseline_abs": None,
                    "current_abs": float(current_abs),
                    "current_rh": float(current_rh),
                    "rise_percent": None,
                    "trigger_kind": "high_humidity",
                    "check_interval_minutes": int(
                        item.get("check_interval_minutes") or 1
                    ),
                    "temperature_entity": item.get("temperature_entity"),
                    "humidity_entity": item.get("humidity_entity"),
                    "zone_id": item.get("zone_id"),
                    # Per-area overrun overrides (absent = device-level fallback)
                    "overrun_minutes": item.get("overrun_minutes"),
                    "overrun_speed": item.get("overrun_speed"),
                    "triggered_at": time.time(),
                }
            )

        return sorted(
            triggers,
            key=lambda item: float(item.get("current_rh") or 0.0),
            reverse=True,
        )

    def _aggregate_indoor_values(
        self,
        device_id: str,
        indoor_rh: float,
        indoor_abs: float,
        area_sensor_states: list[dict[str, Any]],
    ) -> tuple[float, float, str]:
        """Combine the baseline indoor reading with enabled area sensors.

        The strategy comes from the sensor_control device config
        (``aggregation``).  ``first_valid`` (the default) preserves the
        historical behaviour: only the primary mapping is used.  ``max``
        selects the source with the highest RH, ``avg`` averages all valid
        sources and ``weighted`` applies per-source ``weight`` values.
        Unavailable or invalid sources never contribute.

        :return: (effective_rh, effective_abs, source_label)
        """
        sensor_ctx = self._latest_sensor_control_context.get(device_id) or {}
        strategy = str(sensor_ctx.get("aggregation") or "first_valid")

        sources: list[tuple[float, float, float, str]] = [
            (indoor_rh, indoor_abs, 1.0, "internal")
        ]
        for item in area_sensor_states:
            if not bool(item.get("enabled", True)) or not bool(item.get("valid", True)):
                continue
            rh = item.get("current_rh")
            absh = item.get("current_abs")
            if rh is None or absh is None:
                continue
            try:
                weight = float(item.get("weight") or 1.0)
            except TypeError, ValueError:
                weight = 1.0
            sources.append(
                (
                    float(rh),
                    float(absh),
                    weight if weight > 0 else 1.0,
                    str(item.get("label") or item.get("area_id") or "area"),
                )
            )

        if strategy == "max":
            winner = max(sources, key=lambda s: s[0])
            return winner[0], winner[1], winner[3]

        if strategy == "avg":
            count = len(sources)
            avg_rh = sum(s[0] for s in sources) / count
            avg_abs = sum(s[1] for s in sources) / count
            return avg_rh, avg_abs, f"avg of {count} sources"

        if strategy == "weighted":
            total_weight = sum(s[2] for s in sources)
            if total_weight <= 0:
                return indoor_rh, indoor_abs, "internal"
            weighted_rh = sum(s[0] * s[2] for s in sources) / total_weight
            weighted_abs = sum(s[1] * s[2] for s in sources) / total_weight
            return (
                weighted_rh,
                weighted_abs,
                f"weighted avg of {len(sources)} sources",
            )

        # first_valid (and unknown strategies): baseline source wins
        return indoor_rh, indoor_abs, "internal"

    def _get_active_area_spikes(self, device_id: str) -> list[dict[str, Any]]:
        active_spikes = self._active_area_spikes.get(device_id)
        if isinstance(active_spikes, list):
            return [item for item in active_spikes if isinstance(item, dict)]
        if isinstance(active_spikes, dict):
            return [active_spikes]
        return []

    def _format_active_trigger_label(self, trigger: dict[str, Any]) -> str:
        label = str(trigger.get("label") or trigger.get("area_id") or "Unknown")
        current_rh = trigger.get("current_rh")
        if current_rh is None:
            return label
        try:
            rh_value = float(current_rh)
        except TypeError, ValueError:
            return label
        return f"{label} ({rh_value:.0f}%)"

    def _set_active_area_spikes(
        self, device_id: str, active_spikes: list[dict[str, Any]]
    ) -> None:
        if active_spikes:
            self._active_area_spikes[device_id] = active_spikes
        else:
            self._active_area_spikes.pop(device_id, None)

    def _clear_active_area_spike(self, device_id: str) -> None:
        self._active_area_spikes.pop(device_id, None)
        self._cancel_area_spike_recheck(device_id)

    def _merge_area_spikes(
        self,
        active_spikes: list[dict[str, Any]],
        detected_spikes: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        for item in [*active_spikes, *detected_spikes]:
            area_id = str(item.get("area_id") or "").strip()
            if not area_id:
                continue
            existing = merged.get(area_id)
            if existing is None or (
                float(item.get("rise_percent") or 0.0)
                >= float(existing.get("rise_percent") or 0.0)
            ):
                merged[area_id] = item

        return sorted(
            merged.values(),
            key=lambda item: (
                float(item.get("rise_percent") or 0.0),
                float(item.get("current_abs") or 0.0),
            ),
            reverse=True,
        )

    def _update_indoor_humidity_history(
        self, device_id: str, indoor_abs: float, window_minutes: int
    ) -> None:
        """Update indoor humidity history for spike detection.

        :param device_id: Device identifier
        :param indoor_abs: Current indoor absolute humidity
        :param window_minutes: Spike detection window in minutes
        """
        history = self._indoor_history.setdefault(device_id, [])
        now = time.time()
        max_window_seconds = max(window_minutes, 1) * 60
        trim_before = now - max_window_seconds - 60

        history.append({"ts": now, "abs": float(indoor_abs)})
        self._indoor_history[device_id] = [
            entry for entry in history if entry["ts"] >= trim_before
        ]

    def _detect_indoor_spike(
        self,
        device_id: str,
        indoor_abs: float,
        indoor_rh: float,
        outdoor_abs: float,
        offset: float,
        max_humidity: float,
        spike_config: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Detect indoor humidity spike.

        :param device_id: Device identifier
        :param indoor_abs: Current indoor absolute humidity
        :param indoor_rh: Current indoor relative humidity
        :param outdoor_abs: Outdoor absolute humidity
        :param offset: Humidity offset adjustment
        :param max_humidity: Maximum relative humidity threshold
        :param spike_config: Spike detection configuration
        :return: Spike info dict if spike detected, None otherwise
        """
        if not bool(spike_config.get("enabled", False)):
            return None

        window_minutes = int(spike_config.get("spike_window_minutes", 5))
        threshold_percent = float(spike_config.get("spike_rise_percent", 10.0))

        self._update_indoor_humidity_history(device_id, indoor_abs, window_minutes)

        history = self._indoor_history.get(device_id, [])
        if not history:
            return None

        window_start = time.time() - (window_minutes * 60)
        window_values = [
            entry["abs"] for entry in history if entry["ts"] >= window_start
        ]
        if not window_values:
            return None

        baseline_abs = min(window_values)
        if baseline_abs <= 0:
            return None

        rise_percent = ((float(indoor_abs) - baseline_abs) / baseline_abs) * 100.0
        if rise_percent < threshold_percent:
            return None

        # When spike_ignore_outdoor is set, skip the outdoor comparison so
        # the fan extracts unconditionally on a humidity spike (e.g. bathroom
        # extraction regardless of outdoor absolute humidity).
        if not bool(spike_config.get("spike_ignore_outdoor", False)):
            if float(indoor_abs) <= outdoor_abs + offset:
                _LOGGER.debug(
                    "Ignoring indoor spike for %s: "
                    "indoor abs %.2f <= outdoor %.2f + offset %.2f",
                    device_id,
                    float(indoor_abs),
                    outdoor_abs,
                    offset,
                )
                return None

        if indoor_rh <= max_humidity:
            _LOGGER.debug(
                "Ignoring indoor spike for %s: RH %.1f%% <= max %.1f%%",
                device_id,
                float(indoor_rh),
                max_humidity,
            )
            return None

        return {
            "area_id": "indoor_humidity",
            "label": "Indoor Humidity",
            "baseline_abs": baseline_abs,
            "current_abs": float(indoor_abs),
            "current_rh": float(indoor_rh),
            "rise_percent": rise_percent,
            "spike_window_minutes": window_minutes,
            "check_interval_minutes": 5,  # Fixed recheck interval for indoor
            "triggered_at": time.time(),
        }

    def _evaluate_active_indoor_spike(
        self,
        device_id: str,
        indoor_abs: float,
        indoor_rh: float,
        outdoor_abs: float,
        offset: float,
        max_humidity: float,
        spike_ignore_outdoor: bool = False,
    ) -> dict[str, Any] | None:
        """Evaluate if an active indoor spike should be retained.

        :param device_id: Device identifier
        :param indoor_abs: Current indoor absolute humidity
        :param indoor_rh: Current indoor relative humidity
        :param outdoor_abs: Outdoor absolute humidity
        :param offset: Humidity offset adjustment
        :param max_humidity: Maximum relative humidity threshold
        :param spike_ignore_outdoor: Skip outdoor comparison when True
        :return: Updated spike info if retained, None if cleared
        """
        active_spike = self._active_indoor_spikes.get(device_id)
        if not active_spike:
            return None

        # Check if conditions still warrant spike mode
        if not spike_ignore_outdoor and indoor_abs <= outdoor_abs + offset:
            _LOGGER.debug(
                "Clearing indoor spike for %s: "
                "indoor abs %.2f <= outdoor %.2f + offset",
                device_id,
                indoor_abs,
                outdoor_abs,
            )
            self._active_indoor_spikes.pop(device_id, None)
            return None

        if indoor_rh <= max_humidity:
            _LOGGER.debug(
                "Clearing indoor spike for %s: RH %.1f%% <= max %.1f%%",
                device_id,
                float(indoor_rh),
                max_humidity,
            )
            self._active_indoor_spikes.pop(device_id, None)
            return None

        # Update with current values
        updated_spike = active_spike.copy()
        updated_spike["current_abs"] = indoor_abs
        updated_spike["current_rh"] = indoor_rh
        return updated_spike

    def _clear_active_indoor_spike(self, device_id: str) -> None:
        """Clear active indoor spike and cancel recheck."""
        self._active_indoor_spikes.pop(device_id, None)
        handle = self._indoor_spike_check_handles.pop(device_id, None)
        if handle:
            handle()

    def _schedule_indoor_spike_recheck(
        self, device_id: str, interval_minutes: int
    ) -> None:
        """Schedule recheck for indoor spike.

        :param device_id: Device identifier
        :param interval_minutes: Recheck interval in minutes
        """
        self._clear_active_indoor_spike(device_id)
        interval_minutes = max(1, interval_minutes)

        def _schedule_recheck(_: datetime) -> None:
            def _create_task() -> None:
                self.hass.async_create_task(self._async_recheck_indoor_spike(device_id))

            self.hass.loop.call_soon_threadsafe(_create_task)

        self._indoor_spike_check_handles[device_id] = async_track_time_interval(
            self.hass,
            _schedule_recheck,
            timedelta(minutes=interval_minutes),
        )

    async def _async_recheck_indoor_spike(self, device_id: str) -> None:
        """Recheck indoor spike conditions."""
        if not self._automation_active or not self._is_feature_enabled():
            return

        try:
            entity_states = await self._get_device_entity_states(device_id)
        except ValueError as err:
            _LOGGER.debug("Skipping indoor spike recheck for %s: %s", device_id, err)
            return

        await self._process_automation_logic(device_id, entity_states)

    def _evaluate_active_area_spikes(
        self,
        device_id: str,
        outdoor_abs: float,
        offset: float,
        max_humidity: float,
        area_sensor_states: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        retained: list[dict[str, Any]] = []
        active_spikes = self._get_active_area_spikes(device_id)
        if not active_spikes:
            return retained

        for active_spike in active_spikes:
            area_id = active_spike.get("area_id")
            matching_sensor = next(
                (
                    item
                    for item in area_sensor_states
                    if (item.get("area_id")) == area_id
                ),
                None,
            )
            if not matching_sensor or matching_sensor.get("current_abs") is None:
                continue

            current_abs = float(matching_sensor["current_abs"])
            current_rh = matching_sensor.get("current_rh")
            # When spike_ignore_outdoor is enabled for this area, skip
            # the outdoor comparison so the active spike is not cleared
            # by high outdoor humidity.
            if not bool(matching_sensor.get("spike_ignore_outdoor", False)):
                if current_abs <= outdoor_abs + offset:
                    continue
            if current_rh is not None and float(current_rh) <= max_humidity:
                _LOGGER.debug(
                    "Clearing active area spike for %s/%s: RH %.1f%% <= max %.1f%%",
                    device_id,
                    area_id,
                    float(current_rh),
                    max_humidity,
                )
                continue

            updated_spike = active_spike.copy()
            updated_spike["current_abs"] = current_abs
            updated_spike["current_rh"] = current_rh
            retained.append(updated_spike)

        return retained

    def _evaluate_active_area_spike(
        self,
        device_id: str,
        indoor_abs: float,
        outdoor_abs: float,
        offset: float,
        area_sensor_states: list[dict[str, Any]],
        max_humidity: float = 60.0,
    ) -> dict[str, Any] | None:
        retained = self._evaluate_active_area_spikes(
            device_id=device_id,
            outdoor_abs=outdoor_abs,
            offset=offset,
            max_humidity=max_humidity,
            area_sensor_states=area_sensor_states,
        )
        if not retained:
            return None

        primary_spike = retained[0]
        current_abs = float(primary_spike.get("current_abs") or 0.0)
        current_rh = primary_spike.get("current_rh")
        return {
            "action": "dehumidify",
            "reasoning": [
                "Active area spikes remain above recovery target: "
                + ", ".join(
                    str(item.get("label") or item.get("area_id")) for item in retained
                )
            ],
            "values": {
                "indoor_abs": indoor_abs,
                "outdoor_abs": outdoor_abs,
                "offset": offset,
                "active_area_sensor": primary_spike.get("area_id"),
                "active_area_abs": current_abs,
                "active_area_baseline_abs": float(
                    primary_spike.get("baseline_abs") or 0.0
                ),
                "active_area_relative_humidity": current_rh,
            },
            "confidence": 0.95,
            "control_mode": "spike_boost",
            "active_trigger": primary_spike.copy(),
            "active_triggers": [item.copy() for item in retained],
        }

    def _schedule_area_spike_recheck(
        self, device_id: str, check_interval_minutes: int
    ) -> None:
        self._cancel_area_spike_recheck(device_id)
        interval_minutes = max(1, check_interval_minutes)

        def _schedule_recheck(_: datetime) -> None:
            def _create_task() -> None:
                self.hass.async_create_task(self._async_recheck_area_spike(device_id))

            self.hass.loop.call_soon_threadsafe(_create_task)

        self._area_spike_check_handles[device_id] = async_track_time_interval(
            self.hass,
            _schedule_recheck,
            timedelta(minutes=interval_minutes),
        )

    def _cancel_area_spike_recheck(self, device_id: str) -> None:
        handle = self._area_spike_check_handles.pop(device_id, None)
        if handle:
            handle()

    async def _async_recheck_area_spike(self, device_id: str) -> None:
        if not self._automation_active or not self._is_feature_enabled():
            return

        try:
            entity_states = await self._get_device_entity_states(device_id)
        except ValueError as err:
            _LOGGER.debug("Skipping area spike recheck for %s: %s", device_id, err)
            return

        await self._process_automation_logic(device_id, entity_states)

    # Public API methods
    async def async_set_min_humidity(self, device_id: str, value: float) -> bool:
        """Set minimum humidity threshold.

        :param device_id: Device identifier
        :param value: Minimum humidity value
        :return: True if successful
        """
        try:
            return bool(await self.services.async_set_min_humidity(device_id, value))
        except Exception as e:
            _LOGGER.error("Failed to set min humidity: %s", e)
            return False

    async def async_set_max_humidity(self, device_id: str, value: float) -> bool:
        """Set maximum humidity threshold.

        :param device_id: Device identifier
        :param value: Maximum humidity value
        :return: True if successful
        """
        try:
            return bool(await self.services.async_set_max_humidity(device_id, value))
        except Exception as e:
            _LOGGER.error("Failed to set max humidity: %s", e)
            return False

    async def async_set_offset(self, device_id: str, value: float) -> bool:
        """Set humidity offset adjustment.

        :param device_id: Device identifier
        :param value: Offset value
        :return: True if successful
        """
        try:
            return bool(await self.services.async_set_offset(device_id, value))
        except Exception as e:
            _LOGGER.error("Failed to set offset: %s", e)
            return False

    def is_automation_active(self) -> bool:
        """Check if automation is currently active.

        :return: True if automation is active
        """
        return self._automation_active

    def is_dehumidifying(self) -> bool:
        """Check if dehumidification is currently active.

        :return: True if dehumidifying
        """
        return self._dehumidify_active

    def get_decision_history(self, limit: int = 10) -> list[dict[str, Any]]:
        """Get recent decision history.

        :param limit: Maximum number of decisions to return
        :return: List of recent decisions
        """
        return self._decision_history[-limit:] if self._decision_history else []

    def get_automation_statistics(self) -> dict[str, Any]:
        """Get automation performance statistics.

        :return: Statistics dictionary
        """
        return {
            "decisions_made": self._decision_count,
            "active_cycles": self._active_cycles,
            "is_active": self._automation_active,
            "is_dehumidifying": self._dehumidify_active,
            "recent_decisions": len(self._decision_history),
            "paused_for_co2": self._paused_for_co2,
            "fan_arbiter": self.fan_speed_arbiter.get_debug_state(),
        }

    def set_co2_manager(self, co2_manager: Any) -> None:
        """Set reference to CO2 automation manager for priority coordination.

        :param co2_manager: CO2AutomationManager instance
        """
        self.co2_manager = co2_manager
        _LOGGER.debug("CO2 manager reference set for priority coordination")

    async def pause_for_co2(self) -> None:
        """Record that CO2 became active while humidity stays arbiter-managed."""
        self._paused_for_co2 = False
        _LOGGER.debug("CO2 control active - humidity remains arbiter-managed")

    async def resume_from_co2(self) -> None:
        """Re-evaluate humidity control after CO2 control changed state."""
        self._paused_for_co2 = False
        if self._automation_active and self._is_feature_enabled():
            await self._reconcile_startup_states()

    def check_priority(self) -> bool:
        """Check if humidity control has priority to operate.

        :return: True if humidity control can operate, False if paused for CO2
        """
        return True


# Feature registration
def create_humidity_control_automation(
    hass: HomeAssistant, config_entry: Any
) -> HumidityAutomationManager:
    """Create humidity control automation instance.

    :param hass: Home Assistant instance
    :param config_entry: Configuration entry
    :return: HumidityAutomationManager instance
    """
    return HumidityAutomationManager(hass, config_entry)


__all__ = [
    "HumidityAutomationManager",
    "create_humidity_control_automation",
]
