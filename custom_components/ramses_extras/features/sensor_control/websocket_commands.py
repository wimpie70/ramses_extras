from __future__ import annotations

import logging
from typing import Any

import probatio
from homeassistant.components import websocket_api

from ...const import DOMAIN
from .resolver import SensorControlResolver

_LOGGER = logging.getLogger(__name__)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "ramses_extras/sensor_control/get_device_config",
        probatio.Required("device_id"): str,
        probatio.Optional("device_type"): str,
    }
)
@websocket_api.async_response
async def ws_get_sensor_control_device_config(
    hass: Any,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    device_id = str(msg.get("device_id") or "").strip()
    if not device_id:
        connection.send_error(msg["id"], "missing_device_id", "device_id is required")
        return

    device_type = msg.get("device_type")

    try:

        def _extract_device_id(raw: Any) -> str | None:
            if raw is None:
                return None
            if isinstance(raw, str):
                return raw
            for attr in ("id", "device_id", "_id", "name"):
                if hasattr(raw, attr):
                    value = getattr(raw, attr)
                    if value is not None:
                        return str(value)
            return str(raw)

        def _get_device_type(device_id: str) -> str | None:
            devices = hass.data.get(DOMAIN, {}).get("devices", [])
            target_colon = str(device_id).replace("_", ":")

            for device in devices:
                if isinstance(device, dict):
                    raw_id = device.get("device_id")
                    dev_type = device.get("type")
                else:
                    raw_id = device
                    dev_type = getattr(device, "_SLUG", None) or getattr(
                        device, "type", None
                    )

                dev_id = _extract_device_id(raw_id)
                if dev_id is None:
                    continue

                dev_id_str = dev_id.replace("_", ":")
                if dev_id_str == target_colon:
                    return str(dev_type) if dev_type is not None else None
            return None

        if not isinstance(device_type, str) or not device_type.strip():
            device_type = _get_device_type(device_id)

        if not device_type:
            connection.send_error(
                msg["id"],
                "unknown_device_type",
                f"Could not determine device_type for device_id {device_id}",
            )
            return

        resolver = SensorControlResolver(hass)
        result = await resolver.resolve_entity_mappings(device_id, str(device_type))

        connection.send_result(
            msg["id"],
            {
                "device_id": device_id,
                "device_type": str(device_type),
                "success": True,
                **result,
            },
        )

    except Exception as err:
        _LOGGER.error(
            "Failed to resolve sensor_control config for %s: %s",
            device_id,
            err,
            exc_info=True,
        )
        connection.send_error(msg["id"], "get_device_config_failed", str(err))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): (
            "ramses_extras/sensor_control/set_comfort_temp_entity"
        ),
        probatio.Required("device_id"): str,
        probatio.Required("comfort_temp_entity"): probatio.Any(None, str),
    }
)
@websocket_api.async_response
async def ws_set_comfort_temp_entity(
    hass: Any,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set the comfort_temp_entity for a device in sensor_control config."""
    device_id = str(msg.get("device_id") or "").strip()
    if not device_id:
        connection.send_error(msg["id"], "missing_device_id", "device_id is required")
        return

    comfort_temp_entity = msg.get("comfort_temp_entity")
    if isinstance(comfort_temp_entity, str):
        comfort_temp_entity = comfort_temp_entity.strip() or None

    try:
        from ...framework.helpers.config.migration import (
            get_migrated_feature_section,
        )
        from ...framework.helpers.config.model import normalize_device_id

        config_entry = hass.data.get(DOMAIN, {}).get("config_entry")
        if config_entry is None:
            connection.send_error(
                msg["id"], "no_config_entry", "Config entry not found"
            )
            return

        options = dict(config_entry.options)
        sc_section = get_migrated_feature_section(options, "sensor_control")
        devices = sc_section.get("devices", {})
        if not isinstance(devices, dict):
            devices = {}
        norm_id = normalize_device_id(device_id)
        dev_cfg = devices.get(norm_id, {})
        if not isinstance(dev_cfg, dict):
            dev_cfg = {}
        if comfort_temp_entity:
            dev_cfg["comfort_temp_entity"] = comfort_temp_entity
        else:
            dev_cfg.pop("comfort_temp_entity", None)
        devices[norm_id] = dev_cfg
        sc_section["devices"] = devices

        from .config_flow import _persist_sensor_control_section

        # Build a minimal flow-like object with the required attributes
        class _FlowShim:
            def __init__(self, hass: Any, entry: Any) -> None:
                self.hass = hass
                self._config_entry = entry

        flow = _FlowShim(hass, config_entry)
        _persist_sensor_control_section(flow, options, sc_section)

        _LOGGER.info(
            "Set comfort_temp_entity=%s for device %s",
            comfort_temp_entity,
            device_id,
        )

        connection.send_result(
            msg["id"],
            {
                "device_id": device_id,
                "comfort_temp_entity": comfort_temp_entity,
                "success": True,
            },
        )

    except Exception as err:
        _LOGGER.error(
            "Failed to set comfort_temp_entity for %s: %s",
            device_id,
            err,
            exc_info=True,
        )
        connection.send_error(msg["id"], "set_comfort_temp_entity_failed", str(err))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): (
            "ramses_extras/sensor_control/set_spike_ignore_outdoor"
        ),
        probatio.Required("device_id"): str,
        probatio.Required("spike_ignore_outdoor"): bool,
    }
)
@websocket_api.async_response
async def ws_set_spike_ignore_outdoor(
    hass: Any,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set the spike_ignore_outdoor flag for a device's indoor humidity source."""
    device_id = str(msg.get("device_id") or "").strip()
    if not device_id:
        connection.send_error(msg["id"], "missing_device_id", "device_id is required")
        return

    spike_ignore_outdoor = bool(msg.get("spike_ignore_outdoor", False))

    try:
        from ...framework.helpers.config.model import normalize_device_id

        config_entry = hass.data.get(DOMAIN, {}).get("config_entry")
        if config_entry is None:
            connection.send_error(
                msg["id"], "no_config_entry", "Config entry not found"
            )
            return

        # Spike config lives in the humidity_control per-device section
        # since issue 365 — write both stores like the humidity config flow.
        options = dict(config_entry.options)
        dev_key = normalize_device_id(device_id).replace(":", "_")

        legacy_section = options.get("humidity_control")
        legacy_section = legacy_section if isinstance(legacy_section, dict) else {}
        legacy_section = dict(legacy_section)
        legacy_dev = legacy_section.get(dev_key)
        legacy_dev = dict(legacy_dev) if isinstance(legacy_dev, dict) else {}
        legacy_dev["spike_ignore_outdoor"] = spike_ignore_outdoor
        legacy_section[dev_key] = legacy_dev
        options["humidity_control"] = legacy_section

        root = options.get("ramses_extras")
        root = dict(root) if isinstance(root, dict) else {}
        features = root.get("features")
        features = dict(features) if isinstance(features, dict) else {}
        canonical_section = features.get("humidity_control")
        canonical_section = (
            dict(canonical_section) if isinstance(canonical_section, dict) else {}
        )
        canonical_dev = canonical_section.get(dev_key)
        canonical_dev = dict(canonical_dev) if isinstance(canonical_dev, dict) else {}
        canonical_dev["spike_ignore_outdoor"] = spike_ignore_outdoor
        canonical_section[dev_key] = canonical_dev
        features["humidity_control"] = canonical_section
        root["features"] = features
        options["ramses_extras"] = root

        hass.config_entries.async_update_entry(config_entry, options=options)

        _LOGGER.info(
            "Set spike_ignore_outdoor=%s for device %s",
            spike_ignore_outdoor,
            device_id,
        )

        connection.send_result(
            msg["id"],
            {
                "device_id": device_id,
                "spike_ignore_outdoor": spike_ignore_outdoor,
                "success": True,
            },
        )

    except Exception as err:
        _LOGGER.error(
            "Failed to set spike_ignore_outdoor for %s: %s",
            device_id,
            err,
            exc_info=True,
        )
        connection.send_error(msg["id"], "set_spike_ignore_outdoor_failed", str(err))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): (
            "ramses_extras/sensor_control/set_area_spike_ignore_outdoor"
        ),
        probatio.Required("device_id"): str,
        probatio.Required("area_id"): str,
        probatio.Required("spike_ignore_outdoor"): bool,
    }
)
@websocket_api.async_response
async def ws_set_area_spike_ignore_outdoor(
    hass: Any,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set the spike_ignore_outdoor flag for a specific area sensor."""
    device_id = str(msg.get("device_id") or "").strip()
    area_id = str(msg.get("area_id") or "").strip()
    if not device_id:
        connection.send_error(msg["id"], "missing_device_id", "device_id is required")
        return
    if not area_id:
        connection.send_error(msg["id"], "missing_area_id", "area_id is required")
        return

    spike_ignore_outdoor = bool(msg.get("spike_ignore_outdoor", False))

    try:
        from ...framework.helpers.config.migration import (
            get_migrated_feature_section,
        )
        from ...framework.helpers.config.model import normalize_device_id

        config_entry = hass.data.get(DOMAIN, {}).get("config_entry")
        if config_entry is None:
            connection.send_error(
                msg["id"], "no_config_entry", "Config entry not found"
            )
            return

        options = dict(config_entry.options)
        sc_section = get_migrated_feature_section(options, "sensor_control")
        devices = sc_section.get("devices", {})
        if not isinstance(devices, dict):
            devices = {}
        norm_id = normalize_device_id(device_id)
        dev_cfg = devices.get(norm_id, {})
        if not isinstance(dev_cfg, dict):
            dev_cfg = {}
        area_sensors = dev_cfg.get("area_sensors", [])
        if not isinstance(area_sensors, list):
            area_sensors = []

        updated = False
        for item in area_sensors:
            if not isinstance(item, dict):
                continue
            item_area_id = str(
                item.get("area_id") or item.get("source_id") or ""
            ).strip()
            if item_area_id.lower() == area_id.lower():
                item["spike_ignore_outdoor"] = spike_ignore_outdoor
                updated = True
                break

        if not updated:
            connection.send_error(
                msg["id"], "area_not_found", f"Area '{area_id}' not found"
            )
            return

        dev_cfg["area_sensors"] = area_sensors
        devices[norm_id] = dev_cfg
        sc_section["devices"] = devices

        from .config_flow import _persist_sensor_control_section

        class _FlowShim:
            def __init__(self, hass: Any, entry: Any) -> None:
                self.hass = hass
                self._config_entry = entry

        flow = _FlowShim(hass, config_entry)
        _persist_sensor_control_section(flow, options, sc_section)

        _LOGGER.info(
            "Set area spike_ignore_outdoor=%s for device %s area %s",
            spike_ignore_outdoor,
            device_id,
            area_id,
        )

        connection.send_result(
            msg["id"],
            {
                "device_id": device_id,
                "area_id": area_id,
                "spike_ignore_outdoor": spike_ignore_outdoor,
                "success": True,
            },
        )

    except Exception as err:
        _LOGGER.error(
            "Failed to set area spike_ignore_outdoor for %s/%s: %s",
            device_id,
            area_id,
            err,
            exc_info=True,
        )
        connection.send_error(
            msg["id"], "set_area_spike_ignore_outdoor_failed", str(err)
        )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): (
            "ramses_extras/sensor_control/set_abs_temperature_kind"
        ),
        probatio.Required("device_id"): str,
        probatio.Optional("metric", default="outdoor_abs_humidity"): probatio.In(
            ["indoor_abs_humidity", "outdoor_abs_humidity"]
        ),
        probatio.Required("kind"): probatio.In(["internal", "internal_supply"]),
    }
)
@websocket_api.async_response
async def ws_set_abs_temperature_kind(
    hass: Any,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Set the abs-humidity temperature pairing kind for a device.

    Used by the humidity diagnostics card to apply the detected sensor
    location ("internal" = FAN's outside flow, "internal_supply" = FAN's
    supply flow) without opening the config flow.
    """
    device_id = str(msg.get("device_id") or "").strip()
    if not device_id:
        connection.send_error(msg["id"], "missing_device_id", "device_id is required")
        return

    metric = str(msg.get("metric") or "outdoor_abs_humidity")
    kind = str(msg.get("kind"))

    try:
        from ...framework.helpers.config.migration import (
            get_migrated_feature_section,
        )
        from ...framework.helpers.config.model import normalize_device_id

        config_entry = hass.data.get(DOMAIN, {}).get("config_entry")
        if config_entry is None:
            connection.send_error(
                msg["id"], "no_config_entry", "Config entry not found"
            )
            return

        options = dict(config_entry.options)
        sc_section = get_migrated_feature_section(options, "sensor_control")
        devices = sc_section.get("devices", {})
        if not isinstance(devices, dict):
            devices = {}
        norm_id = normalize_device_id(device_id)
        dev_cfg = devices.get(norm_id, {})
        if not isinstance(dev_cfg, dict):
            dev_cfg = {}
        abs_inputs = dev_cfg.get("abs_humidity_inputs", {})
        if not isinstance(abs_inputs, dict):
            abs_inputs = {}
        metric_cfg = abs_inputs.get(metric, {})
        if not isinstance(metric_cfg, dict):
            metric_cfg = {}
        metric_cfg["temperature"] = {"kind": kind}
        metric_cfg.setdefault("humidity", {"kind": "internal"})
        abs_inputs[metric] = metric_cfg
        dev_cfg["abs_humidity_inputs"] = abs_inputs
        devices[norm_id] = dev_cfg
        sc_section["devices"] = devices

        from .config_flow import _persist_sensor_control_section

        # Build a minimal flow-like object with the required attributes
        class _FlowShim:
            def __init__(self, hass: Any, entry: Any) -> None:
                self.hass = hass
                self._config_entry = entry

        flow = _FlowShim(hass, config_entry)
        _persist_sensor_control_section(flow, options, sc_section)

        _LOGGER.info(
            "Set abs_humidity_inputs[%s].temperature.kind=%s for device %s",
            metric,
            kind,
            device_id,
        )

        connection.send_result(
            msg["id"],
            {
                "device_id": device_id,
                "metric": metric,
                "kind": kind,
                "success": True,
            },
        )

    except Exception as err:
        _LOGGER.error(
            "Failed to set abs temperature kind for %s: %s",
            device_id,
            err,
            exc_info=True,
        )
        connection.send_error(msg["id"], "set_abs_temperature_kind_failed", str(err))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): ("ramses_extras/sensor_control/set_area_enabled"),
        probatio.Required("device_id"): str,
        probatio.Required("area_id"): str,
        probatio.Required("enabled"): bool,
    }
)
@websocket_api.async_response
async def ws_set_area_enabled(
    hass: Any,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Enable or disable an area sensor of a device.

    Writes configuration, so admin-only: the ventilation panel toggles
    areas with it from its edit mode.
    """
    device_id = str(msg.get("device_id") or "").strip()
    area_id = str(msg.get("area_id") or "").strip()
    if not device_id:
        connection.send_error(msg["id"], "missing_device_id", "device_id is required")
        return
    if not area_id:
        connection.send_error(msg["id"], "missing_area_id", "area_id is required")
        return

    enabled = bool(msg.get("enabled", True))

    try:
        from ...framework.helpers.config.migration import (
            get_migrated_feature_section,
        )
        from ...framework.helpers.config.model import normalize_device_id

        config_entry = hass.data.get(DOMAIN, {}).get("config_entry")
        if config_entry is None:
            connection.send_error(
                msg["id"], "no_config_entry", "Config entry not found"
            )
            return

        options = dict(config_entry.options)
        sc_section = get_migrated_feature_section(options, "sensor_control")
        devices = sc_section.get("devices", {})
        if not isinstance(devices, dict):
            devices = {}
        norm_id = normalize_device_id(device_id)
        dev_cfg = devices.get(norm_id, {})
        if not isinstance(dev_cfg, dict):
            dev_cfg = {}
        area_sensors = dev_cfg.get("area_sensors", [])
        if not isinstance(area_sensors, list):
            area_sensors = []

        updated = False
        for item in area_sensors:
            if not isinstance(item, dict):
                continue
            item_area_id = str(
                item.get("area_id") or item.get("source_id") or ""
            ).strip()
            if item_area_id.lower() == area_id.lower():
                item["enabled"] = enabled
                updated = True
                break

        if not updated:
            connection.send_error(
                msg["id"], "area_not_found", f"Area '{area_id}' not found"
            )
            return

        dev_cfg["area_sensors"] = area_sensors
        devices[norm_id] = dev_cfg
        sc_section["devices"] = devices

        from .config_flow import _persist_sensor_control_section

        class _FlowShim:
            def __init__(self, hass: Any, entry: Any) -> None:
                self.hass = hass
                self._config_entry = entry

        flow = _FlowShim(hass, config_entry)
        _persist_sensor_control_section(flow, options, sc_section)

        _LOGGER.info(
            "Set enabled=%s for area %s of device %s",
            enabled,
            area_id,
            device_id,
        )

        connection.send_result(
            msg["id"],
            {
                "device_id": device_id,
                "area_id": area_id,
                "enabled": enabled,
                "success": True,
            },
        )

    except Exception as err:
        _LOGGER.error(
            "Failed to set enabled for area %s of %s: %s",
            area_id,
            device_id,
            err,
            exc_info=True,
        )
        connection.send_error(msg["id"], "set_area_enabled_failed", str(err))


__all__ = [
    "ws_get_sensor_control_device_config",
    "ws_set_area_enabled",
    "ws_set_abs_temperature_kind",
    "ws_set_comfort_temp_entity",
    "ws_set_area_spike_ignore_outdoor",
    "ws_set_spike_ignore_outdoor",
]
