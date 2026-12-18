"""CO2 Control Number Platform."""

import logging
from typing import Any

from homeassistant.components.number import NumberEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.core import callback as ha_callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from custom_components.ramses_extras.const import register_feature_platform
from custom_components.ramses_extras.framework.base_classes.platform_entities import (
    ExtrasNumberEntity,
)
from custom_components.ramses_extras.framework.helpers.platform import PlatformSetup

_LOGGER = logging.getLogger(__name__)


class CO2ControlNumber(ExtrasNumberEntity, RestoreEntity):
    """CO2 Control number entity."""

    def __init__(
        self,
        hass: HomeAssistant,
        device_id: str,
        number_type: str,
        config: dict[str, Any],
        config_entry: ConfigEntry | None = None,
    ) -> None:
        """Initialize CO2 control number."""
        super().__init__(hass, device_id, number_type, config, config_entry)
        self._attr_native_min_value = config.get(
            "min_value", getattr(self, "_attr_native_min_value", 0.0)
        )
        self._attr_native_max_value = config.get(
            "max_value", getattr(self, "_attr_native_max_value", 100.0)
        )
        self._attr_native_step = config.get(
            "step", getattr(self, "_attr_native_step", 1.0)
        )
        self._attr_native_value = config.get(
            "default_value", getattr(self, "_native_value", None)
        )
        self._attr_native_unit_of_measurement = config.get(
            "unit", getattr(self, "_attr_native_unit_of_measurement", None)
        )

    async def async_added_to_hass(self) -> None:
        """Restore previous value on restart.

        Only restore if no explicit default_value was provided via config
        flow (which represents more recent user intent than a stale restore).
        """
        await super().async_added_to_hass()
        if self._attr_native_value is not None:
            # Config flow provided a value — keep it
            return
        if (last_state := await self.async_get_last_state()) is not None:
            try:
                self._attr_native_value = float(last_state.state)
            except TypeError, ValueError:
                pass

    @ha_callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Opt in to in-place ``entity_id`` changes (HA 2026.11+)."""
        super().async_entity_id_changed(old_entity_id)

    @property
    def native_value(self) -> float:
        """Return the current value."""
        return (
            self._attr_native_value if self._attr_native_value is not None else 1000.0
        )

    async def async_set_native_value(self, value: float) -> None:
        """Set new value."""
        self._attr_native_value = value
        self.async_write_ha_state()
        _LOGGER.debug(
            "CO2 number %s set to %s for device %s",
            self.entity_id,
            value,
            self.device_id,
        )


def create_co2_number(
    hass: HomeAssistant,
    device_id: str,
    number_type: str,
    config: dict[str, Any],
    config_entry: ConfigEntry | None = None,
) -> CO2ControlNumber:
    """Create a single CO2 control number entity."""
    return CO2ControlNumber(hass, device_id, number_type, config, config_entry)


async def create_co2_number_entities(
    hass: HomeAssistant,
    device_id: str,
    entity_configs: dict[str, Any],
    config_entry: ConfigEntry | None,
) -> list[NumberEntity]:
    """Factory to create CO2 number entities for a device."""
    # Map number_type → config flow key for initial value override
    config_key_map = {
        "co2_threshold": "default_threshold",
        "co2_activation_hysteresis": "activation_hysteresis",
        "co2_deactivation_hysteresis": "deactivation_hysteresis",
    }

    # Read saved settings from config entry options — per-device subsection
    # with global-section fallback for pre-migration/yaml configs.
    saved_settings: dict[str, Any] = {}
    if config_entry is not None:
        from ....framework.helpers.config.migration import (
            get_per_device_settings,
        )

        merged = {**config_entry.data, **config_entry.options}
        saved_settings = get_per_device_settings(merged, "co2_control", device_id)

    entities: list[NumberEntity] = []
    for number_type, config in entity_configs.items():
        # Override default_value with config flow setting if available
        config_key = config_key_map.get(number_type)
        if config_key and config_key in saved_settings:
            config = {**config, "default_value": saved_settings[config_key]}
        entities.append(
            create_co2_number(hass, device_id, number_type, config, config_entry)
        )
    return entities


async def number_async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up CO2 control number entities."""
    from ..const import CO2_NUMBER_CONFIGS

    await PlatformSetup.async_create_and_add_platform_entities(
        platform="number",
        hass=hass,
        config_entry=entry,
        async_add_entities=async_add_entities,
        entity_configs=CO2_NUMBER_CONFIGS,
        entity_factory=create_co2_number_entities,
        feature_id="co2_control",
    )


register_feature_platform("number", "co2_control", number_async_setup_entry)

__all__ = [
    "CO2ControlNumber",
    "create_co2_number",
    "create_co2_number_entities",
    "number_async_setup_entry",
]
