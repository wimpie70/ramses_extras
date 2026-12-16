# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""WebSocket commands for the Web Panel feature.

- ``ramses_extras/web_panel/systems/tree``: the ramses_cc heating
  systems as a controller/zone/device tree (see ``system_tree.py``).
- ``ramses_extras/web_panel/discovery/devices``: the devices known to
  the ramses_cc passive device scan, with their status.
- ``ramses_extras/web_panel/health/weak_signal``: suppress or dismiss a
  device's weak-signal warning (see ``health.py``).
- ``ramses_extras/web_panel/zones/assign``: put a device in a zone, or
  move it to another, as a given device type (``zone_assign.py``).
- ``ramses_extras/web_panel/zones/delete``: delete a zone; its devices
  go to ``orphans_heat``.
- ``ramses_extras/web_panel/zones/remove``: take a device out of its
  zone.
- ``ramses_extras/web_panel/zones/add``: add an empty zone to a
  controller, for a zone that was not detected.
- ``ramses_extras/web_panel/zones/order``: the display order of the
  zones of a controller (see ``layout.py``); the schema is not changed.

All read the coordinator of the loaded ramses_cc config entry.  Actions
on devices (accept, discard, enable, ...) are not duplicated: the panel
calls the ramses_cc services, so the same validation applies.

:platform: Home Assistant
:feature: Web Panel WebSocket Commands
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Final

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from ramses_rf.schemas import SCH_GLOBAL_SCHEMAS

from .cc import (
    CC_DOMAIN,
    ORDER_SCHEMA,
    STRIP_TRAITS,
    CcCoordinator,
    CcDiscoveryManager,
)
from .health import (
    CONF_SCHEMA,
    WEAK_SIGNAL_ACTIONS,
    UnknownDeviceError,
    active_weak_signals,
    async_resolve_weak_signal,
)
from .layout import get_layout, sort_zones
from .system_tree import build_system_tree, scan_zone_hints
from .zone_assign import (
    ZONE_CLASSES,
    ZONE_DEVICE_TYPES,
    ZoneAssignError,
    add_zone,
    assign_to_zone,
    delete_zone,
    remove_from_zone,
)

if TYPE_CHECKING:
    from homeassistant.components.websocket_api import ActiveConnection

_LOGGER = logging.getLogger(__name__)

WS_SYSTEMS_TREE: Final = "ramses_extras/web_panel/systems/tree"
WS_DISCOVERY_DEVICES: Final = "ramses_extras/web_panel/discovery/devices"
WS_WEAK_SIGNAL: Final = "ramses_extras/web_panel/health/weak_signal"
WS_ZONE_ASSIGN: Final = "ramses_extras/web_panel/zones/assign"
WS_ZONE_REMOVE: Final = "ramses_extras/web_panel/zones/remove"
WS_ZONE_DELETE: Final = "ramses_extras/web_panel/zones/delete"
WS_ZONE_ORDER: Final = "ramses_extras/web_panel/zones/order"
WS_ZONE_ADD: Final = "ramses_extras/web_panel/zones/add"

ERR_NOT_LOADED: Final = "not_loaded"
ERR_NOT_FOUND: Final = "not_found"
ERR_INVALID_SCHEMA: Final = "invalid_schema"

# ramses_cc keys of the schema that ramses_rf does not know.
SZ_DEVICE_COMMENTS: Final = "device_comments"


def _coordinator_for(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> CcCoordinator | None:
    """Return the ramses_cc coordinator, else send ``not_loaded``."""
    for entry in hass.config_entries.async_loaded_entries(CC_DOMAIN):
        coordinator: CcCoordinator | None = getattr(
            entry,
            "runtime_data",
            None,
        )
        if coordinator is not None:
            return coordinator
    connection.send_error(
        msg["id"],
        ERR_NOT_LOADED,
        "RAMSES RF is not loaded",
    )
    return None


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_DISCOVERY_DEVICES})
@callback
def ws_discovery_devices(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return all devices known to the ramses_cc passive device scan.

    Each device is the same dict the ramses_cc
    ``get_discovered_devices`` service fires in its event: the scan
    engine's data merged with the ramses_cc metadata (status, enabled,
    health flags).

    ``scan_enabled`` is False when the passive device scan is off in
    the ramses_cc advanced features; ``devices`` is then empty.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    manager = _scan_manager(coordinator)
    if manager is None:
        connection.send_result(
            msg["id"],
            {"scan_enabled": False, "devices": []},
        )
        return

    devices = sorted(
        (entry.to_dict() for entry in manager.get_devices()),
        key=lambda device: str(device["device_id"]),
    )
    connection.send_result(
        msg["id"],
        {"scan_enabled": True, "devices": devices},
    )


# Not admin-only: dashboards (the home card) are for every user, and
# this returns only the structure of the systems, no settings.
@websocket_api.websocket_command({vol.Required("type"): WS_SYSTEMS_TREE})
@callback
def ws_systems_tree(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the heating systems as a controller/zone/device tree.

    See ``system_tree.build_system_tree`` for the shape.  Live values
    are not included: the panel reads them from the entity states.
    The zones are in the display order saved from the panel, and the
    device types a zone can hold are added for the type picker.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    schema = coordinator.entry.options.get(CONF_SCHEMA) or {}
    tree = build_system_tree(
        schema if isinstance(schema, dict) else {},
        coordinator.zones,
        coordinator.devices,
        coordinator.entities,
        active_weak_signals(coordinator),
        active_hgi=_str_or_none(_safe(lambda: coordinator.active_hgi_id)),
        pool_status=_list_or_empty(_safe(coordinator.get_pool_child_status)),
        zone_hints=scan_zone_hints(_scan_devices(coordinator)),
    )
    if (layout := get_layout(hass)) is not None:
        for system in tree["systems"]:
            system["zones"] = sort_zones(
                system["zones"], layout.zone_order.get(system["id"], [])
            )
    tree["zone_classes"] = [
        {"class": key, "name": name} for key, name in ZONE_CLASSES.items()
    ]
    tree["zone_device_types"] = [
        {"type": dev_type, "role": role, "name": name}
        for dev_type, (role, name) in ZONE_DEVICE_TYPES.items()
    ]
    connection.send_result(msg["id"], tree)


def _safe(read: Callable[[], Any]) -> Any:
    """Return ``read()``, or None if ramses_cc does not have it."""
    try:
        return read()
    except Exception:  # noqa: BLE001 - optional information only
        return None


def _str_or_none(value: Any) -> str | None:
    """Return a value if it is a non-empty string, else None."""
    return value if isinstance(value, str) and value else None


def _list_or_empty(value: Any) -> list[Any]:
    """Return a value if it is a list, else an empty list."""
    return value if isinstance(value, list) else []


def _scan_manager(coordinator: CcCoordinator) -> CcDiscoveryManager | None:
    """Return the passive device scan; None when it is off or absent."""
    # getattr: older ramses_cc versions have no discovery_manager.
    manager: CcDiscoveryManager | None = getattr(
        coordinator,
        "discovery_manager",
        None,
    )
    return manager


def _scan_devices(coordinator: CcCoordinator) -> list[dict[str, Any]]:
    """Return the passive device scan entries; none when it is off."""
    manager = _scan_manager(coordinator)
    if manager is None:
        return []
    entries = [entry.to_dict() for entry in manager.get_devices()]
    return [entry for entry in entries if isinstance(entry, dict)]


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_WEAK_SIGNAL,
        vol.Required("device_id"): str,
        vol.Required("action"): vol.In(WEAK_SIGNAL_ACTIONS),
    }
)
@websocket_api.async_response
async def ws_weak_signal(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Suppress or dismiss the weak-signal warning of a device.

    The same choices as ramses_cc Settings -> Review device health.
    The result says whether future warnings are suppressed
    (``suppressed``), or the warning was only dismissed.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    try:
        suppressed = await async_resolve_weak_signal(
            coordinator, msg["device_id"], msg["action"]
        )
    except UnknownDeviceError:
        connection.send_error(
            msg["id"], ERR_NOT_FOUND, f"Unknown device {msg['device_id']}"
        )
        return
    connection.send_result(msg["id"], {"suppressed": suppressed})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ZONE_ASSIGN,
        vol.Required("device_id"): str,
        vol.Required("device_type"): vol.In(list(ZONE_DEVICE_TYPES)),
        vol.Required("controller_id"): str,
        vol.Required("zone_idx"): str,
    }
)
@websocket_api.async_response
async def ws_zone_assign(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Put a device in a zone of a controller, as a given device type.

    Writes the ramses_cc system schema (the device's ``_class`` and the
    zone's sensor or actuators); ramses_cc then reloads to apply it.
    A device already in a zone is moved.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    entry = coordinator.entry
    schema = entry.options.get(CONF_SCHEMA) or {}
    if not isinstance(schema.get(msg["controller_id"]), dict):
        connection.send_error(
            msg["id"],
            ERR_NOT_FOUND,
            f"Unknown controller {msg['controller_id']}",
        )
        return
    try:
        new_schema = assign_to_zone(
            schema,
            msg["device_id"],
            msg["device_type"],
            msg["controller_id"],
            msg["zone_idx"],
        )
    except ZoneAssignError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    _LOGGER.info(
        "Web panel: %s (%s) put in zone %s of %s",
        msg["device_id"],
        msg["device_type"],
        msg["zone_idx"],
        msg["controller_id"],
    )
    _save_schema(hass, connection, msg, entry, new_schema)


def _save_schema(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
    entry: ConfigEntry,
    new_schema: dict[str, Any],
) -> None:
    """Validate and save a ramses_cc schema; ramses_cc then reloads."""
    if (problem := _schema_problem(new_schema)) is not None:
        connection.send_error(msg["id"], ERR_INVALID_SCHEMA, problem)
        return
    new_schema = _ordered(new_schema)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_SCHEMA: new_schema}
    )
    connection.send_result(msg["id"], {"schema": new_schema})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ZONE_ADD,
        vol.Required("controller_id"): str,
        vol.Required("zone_idx"): str,
        vol.Optional("zone_class"): vol.In(list(ZONE_CLASSES)),
    }
)
@websocket_api.async_response
async def ws_zone_add(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add an empty zone to a controller, as the schema editor would.

    For a zone ramses_rf did not detect.  Writes the ramses_cc system
    schema; ramses_cc then reloads to apply it.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    try:
        new_schema = add_zone(
            entry.options.get(CONF_SCHEMA) or {},
            msg["controller_id"],
            msg["zone_idx"],
            msg.get("zone_class"),
        )
    except ZoneAssignError as err:
        code = ERR_NOT_FOUND if err.code == "unknown_controller" else err.code
        connection.send_error(msg["id"], code, str(err))
        return
    _LOGGER.info(
        "Web panel: zone %s added to %s", msg["zone_idx"], msg["controller_id"]
    )
    _save_schema(hass, connection, msg, entry, new_schema)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ZONE_DELETE,
        vol.Required("controller_id"): str,
        vol.Required("zone_idx"): str,
    }
)
@websocket_api.async_response
async def ws_zone_delete(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete a zone; its devices go to ``orphans_heat``.

    Writes the ramses_cc system schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    try:
        new_schema = delete_zone(
            entry.options.get(CONF_SCHEMA) or {},
            msg["controller_id"],
            msg["zone_idx"],
        )
    except ZoneAssignError as err:
        code = ERR_NOT_FOUND if err.code == "unknown_controller" else err.code
        connection.send_error(msg["id"], code, str(err))
        return
    _LOGGER.info(
        "Web panel: zone %s deleted from %s",
        msg["zone_idx"],
        msg["controller_id"],
    )
    _save_schema(hass, connection, msg, entry, new_schema)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): WS_ZONE_REMOVE, vol.Required("device_id"): str}
)
@websocket_api.async_response
async def ws_zone_remove(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Take a device out of its zone; it goes to ``orphans_heat``.

    Writes the ramses_cc system schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    try:
        new_schema = remove_from_zone(
            entry.options.get(CONF_SCHEMA) or {}, msg["device_id"]
        )
    except ZoneAssignError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    _LOGGER.info("Web panel: %s taken out of its zone", msg["device_id"])
    _save_schema(hass, connection, msg, entry, new_schema)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_ZONE_ORDER,
        vol.Required("controller_id"): str,
        vol.Required("order"): [str],
    }
)
@websocket_api.async_response
async def ws_zone_order(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save the display order of the zones of a controller.

    Only how the panel and the card show them: the zone numbers of the
    controller and the ramses_cc schema are not changed.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (layout := get_layout(hass)) is None:
        connection.send_error(
            msg["id"],
            ERR_NOT_LOADED,
            "The web panel is off",
        )
        return
    await layout.async_set_zone_order(msg["controller_id"], msg["order"])
    connection.send_result(msg["id"], {"order": msg["order"]})


def _schema_problem(schema: dict[str, Any]) -> str | None:
    """Return why ramses_rf would refuse a schema, else None."""
    # As the ramses_cc schema editor validates: without its own keys
    # (traits, device comments).  Skipped without its helper.
    if STRIP_TRAITS is None:
        return None
    raw = {k: v for k, v in schema.items() if k != SZ_DEVICE_COMMENTS}
    try:
        SCH_GLOBAL_SCHEMAS(STRIP_TRAITS(raw))
    # ramses_rf validates with probatio, whose errors are not
    # voluptuous's.
    except Exception as err:  # noqa: BLE001
        return f"The new schema is not valid: {getattr(err, 'msg', err)}"
    return None


def _ordered(schema: dict[str, Any]) -> dict[str, Any]:
    """Return a schema in the ramses_cc key order, when available."""
    if ORDER_SCHEMA is None:
        return schema
    return dict(ORDER_SCHEMA(schema))
