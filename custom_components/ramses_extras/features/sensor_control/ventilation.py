"""Ventilation area integration owned by the sensor control feature."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from homeassistant.core import HomeAssistant

from ...framework.helpers.config.model import get_sensor_control_device_section

_LOGGER = logging.getLogger(__name__)


def _safe(read: Callable[[], Any]) -> Any:
    """Return optional feature information, or None when it is unavailable."""
    try:
        return read()
    except Exception:  # noqa: BLE001 - optional information only
        return None


def resolve_ventilation_fan_areas(
    hass: HomeAssistant, fan_id: str
) -> list[dict[str, Any]]:
    """Resolve the area sensors of one ventilation fan.

    :param hass: Home Assistant instance
    :type hass: HomeAssistant
    :param fan_id: Ventilation device id
    :type fan_id: str
    :return: Area descriptions for the shared systems tree
    :rtype: list[dict[str, Any]]
    """
    try:
        from .resolver import SensorControlResolver

        resolver = SensorControlResolver(hass)
    except Exception:  # noqa: BLE001 - optional information only
        _LOGGER.debug("Sensor control resolver unavailable", exc_info=True)
        return []

    raw_cfg = _safe(lambda: resolver._get_sensor_control_config(fan_id))
    if not isinstance(raw_cfg, Mapping):
        return []
    section = get_sensor_control_device_section(dict(raw_cfg), fan_id)
    raw_areas = _safe(
        lambda: resolver._resolve_area_sensors(section.get("area_sensors", []))
    )
    if not isinstance(raw_areas, list):
        return []
    return [
        {
            "area_id": area.get("area_id"),
            "source_id": area.get("source_id"),
            "label": area.get("label"),
            "enabled": bool(area.get("enabled", True)),
            "temperature_entity": area.get("temperature_entity"),
            "humidity_entity": area.get("humidity_entity"),
            "area_co2_enabled": bool(area.get("area_co2_enabled", False)),
            "co2_entity": area.get("co2_entity"),
            **({"zone_id": area["zone_id"]} if area.get("zone_id") else {}),
        }
        for area in raw_areas
        if isinstance(area, Mapping)
    ]
