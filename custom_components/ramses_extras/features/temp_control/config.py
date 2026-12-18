"""Temp control configuration helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.ramses_extras.framework.helpers.config.migration import (
    get_migrated_feature_section,
)

from .const import TEMP_CONTROL_DEFAULTS


@dataclass(frozen=True, slots=True)
class TempControlSettings:
    comfort_delta_activate: float
    comfort_delta_deactivate: float
    cooling_delta_activate: float
    cooling_delta_deactivate: float
    min_outdoor_temp: float
    min_bypass_mode_interval_seconds: int
    dewpoint_guard_enabled: bool
    dewpoint_margin_c: float
    default_desired_speed: str = "high"
    supply_cooler_delta_activate: float = 1.0
    supply_cooler_delta_deactivate: float = 0.5
    min_supply_temp: float = 10.0
    reevaluation_interval_seconds: int = 300


class TempControlConfig:
    """Load temp_control settings from the config entry (canonical feature section)."""

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        self.hass = hass
        self.config_entry = config_entry

    def get_settings(self, device_id: str | None = None) -> TempControlSettings:
        """Resolve settings, optionally layered per device.

        When ``device_id`` is given, the per-device subsection wins over
        leftover global section keys (pre-migration or yaml configs).

        :param device_id: Device identifier (colon or underscore format)
        :return: Resolved settings
        """
        merged: dict[str, Any] = dict(self.config_entry.data or {})
        merged.update(self.config_entry.options or {})

        section = get_migrated_feature_section(merged, "temp_control")
        if device_id:
            device_key = str(device_id).replace(":", "_")
            device_cfg = section.get(device_key)
            if isinstance(device_cfg, dict):
                # Per-device values override the global leftovers without
                # mutating the stored section.
                section = {**section, **device_cfg}

        def _get_float(key: str, default: float) -> float:
            raw = section.get(key, TEMP_CONTROL_DEFAULTS.get(key, default))
            try:
                return float(raw)
            except TypeError, ValueError:
                return float(default)

        def _get_int(key: str, default: int) -> int:
            raw = section.get(key, TEMP_CONTROL_DEFAULTS.get(key, default))
            try:
                return int(raw)
            except TypeError, ValueError:
                return int(default)

        def _get_bool(key: str, default: bool) -> bool:
            raw = section.get(key, TEMP_CONTROL_DEFAULTS.get(key, default))
            if isinstance(raw, bool):
                return raw
            if raw is None:
                return bool(default)
            return str(raw).strip().lower() in {"1", "true", "yes", "on"}

        return TempControlSettings(
            comfort_delta_activate=_get_float("comfort_delta_activate", 1.0),
            comfort_delta_deactivate=_get_float("comfort_delta_deactivate", 0.5),
            cooling_delta_activate=_get_float("cooling_delta_activate", 1.0),
            cooling_delta_deactivate=_get_float("cooling_delta_deactivate", 0.5),
            min_outdoor_temp=_get_float("min_outdoor_temp", 10.0),
            min_bypass_mode_interval_seconds=_get_int(
                "min_bypass_mode_interval_seconds", 180
            ),
            dewpoint_guard_enabled=_get_bool("dewpoint_guard_enabled", False),
            dewpoint_margin_c=_get_float("dewpoint_margin_c", 1.0),
            default_desired_speed=str(section.get("default_desired_speed", "high")),
            supply_cooler_delta_activate=_get_float(
                "supply_cooler_delta_activate", 1.0
            ),
            supply_cooler_delta_deactivate=_get_float(
                "supply_cooler_delta_deactivate", 0.5
            ),
            min_supply_temp=_get_float("min_supply_temp", 10.0),
            reevaluation_interval_seconds=_get_int(
                "reevaluation_interval_seconds", 300
            ),
        )


__all__ = ["TempControlConfig", "TempControlSettings"]
