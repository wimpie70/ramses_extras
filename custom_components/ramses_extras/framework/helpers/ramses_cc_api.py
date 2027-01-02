"""The one place where Ramses Extras reaches into ramses_cc.

Each function uses ``custom_components.ramses_cc.api`` when the installed
ramses_cc has it, and otherwise the ramses_cc internals, as Ramses Extras
did before.  The fallbacks can go when the oldest supported ramses_cc has
the API.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from homeassistant.core import Context, HomeAssistant

try:
    from custom_components.ramses_cc import api as _api
except ImportError:  # ramses_cc without the public API
    _api = None

_CC_DOMAIN = "ramses_cc"


def api_function(name: str) -> Callable[..., Any] | None:
    """Return a function of the ramses_cc API, or None without it.

    :param name: The function.
    :type name: str
    :returns: The function, if this ramses_cc has it.
    :rtype: Callable[..., Any] | None
    """
    return getattr(_api, name, None)


def get_change_event_entity_id(hass: HomeAssistant) -> str | None:
    """Return the event entity by which ramses_cc tells about changes.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: The entity id, or None with a ramses_cc without it.
    :rtype: str | None
    """
    if function := api_function("get_change_event_entity_id"):
        return function(hass)  # type: ignore[no-any-return]
    return None


def get_coordinator(hass: HomeAssistant) -> Any | None:
    """Return the ramses_cc coordinator.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: The coordinator, or None when ramses_cc is not loaded.
    :rtype: Any | None
    """
    if function := api_function("get_coordinator"):
        return function(hass)
    for entry in hass.config_entries.async_entries(_CC_DOMAIN):
        if (coordinator := getattr(entry, "runtime_data", None)) is not None:
            return coordinator
    return None


def get_ready_coordinator(hass: HomeAssistant) -> Any | None:
    """Return the ramses_cc coordinator once its client exists.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: The coordinator, or None.
    :rtype: Any | None
    """
    coordinator = get_coordinator(hass)
    if coordinator is None or not is_client_ready(coordinator):
        return None
    return coordinator


def is_client_ready(coordinator: Any) -> bool:
    """Return whether the ramses_rf client exists.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: True once it does.
    :rtype: bool
    """
    if function := api_function("is_client_ready"):
        return bool(function(coordinator))
    return getattr(coordinator, "client", None) is not None


def get_device(coordinator: Any, device_id: str) -> Any | None:
    """Return a ramses_rf device by its id.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :param device_id: The device.
    :type device_id: str
    :returns: The device, or None.
    :rtype: Any | None
    """
    if function := api_function("get_device"):
        return function(coordinator, device_id)
    # _get_device: ramses_cc releases before the public get_device
    read = getattr(coordinator, "get_device", None) or getattr(
        coordinator, "_get_device", None
    )
    return read(device_id) if read else None


def get_registry_devices(coordinator: Any) -> Mapping[str, Any]:
    """Return every device that ramses_rf knows, by id.

    :param coordinator: The ramses_cc coordinator, or None.
    :type coordinator: Any
    :returns: The devices; empty without a client.
    :rtype: Mapping[str, Any]
    """
    if coordinator is not None and (function := api_function("get_registry_devices")):
        return function(coordinator)  # type: ignore[no-any-return]
    client = getattr(coordinator, "client", None)
    registry = getattr(client, "device_registry", None)
    return getattr(registry, "device_by_id", {}) or {}


def get_options(coordinator: Any) -> Mapping[str, Any]:
    """Return the options of the ramses_cc config entry.

    :param coordinator: The ramses_cc coordinator, or None.
    :type coordinator: Any
    :returns: The options; not to be changed.
    :rtype: Mapping[str, Any]
    """
    if coordinator is not None and (function := api_function("get_options")):
        return function(coordinator)  # type: ignore[no-any-return]
    options = getattr(coordinator, "options", None)
    return options if isinstance(options, Mapping) else {}


def get_main_tcs_id(coordinator: Any) -> str | None:
    """Return the controller of the main heating system.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: Its device id, if there is one.
    :rtype: str | None
    """
    if function := api_function("get_main_tcs_id"):
        return function(coordinator)  # type: ignore[no-any-return]
    tcs = getattr(getattr(coordinator, "client", None), "tcs", None)
    return None if tcs is None else str(tcs.id)


def add_msg_handler(
    coordinator: Any, handler: Callable[..., Any]
) -> Callable[[], None] | None:
    """Subscribe to the packets that ramses_rf processes.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :param handler: Called for each packet.
    :type handler: Callable[..., Any]
    :returns: A function that unsubscribes, or None when not possible.
    :rtype: Callable[[], None] | None
    """
    if function := api_function("add_msg_handler"):
        return function(coordinator, handler)  # type: ignore[no-any-return]
    client = getattr(coordinator, "client", None)
    subscribe = getattr(client, "add_msg_handler", None)
    return subscribe(handler) if callable(subscribe) else None


async def async_get_runtime_schema(coordinator: Any) -> Any:
    """Return the schema that ramses_rf has built at runtime.

    :param coordinator: The ramses_cc coordinator, or None.
    :type coordinator: Any
    :returns: The schema; empty without a client.
    :rtype: Any
    """
    if coordinator is None:
        return {}
    if function := api_function("get_runtime_schema"):
        return await function(coordinator)
    client = getattr(coordinator, "client", None)
    if client is None or not hasattr(client, "schema"):
        return {}
    return await client.schema()


def get_schema(coordinator: Any) -> Any:
    """Return the configured system schema.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: The schema; not to be changed.
    :rtype: Any
    """
    if function := api_function("get_schema"):
        return function(coordinator)
    return coordinator.entry.options.get("schema") or {}


def get_devices(coordinator: Any) -> Any:
    """Return the ramses_rf devices that ramses_cc has taken up.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: The devices.
    :rtype: Any
    """
    if function := api_function("get_devices"):
        return function(coordinator)
    return coordinator.devices


def get_zones(coordinator: Any) -> Any:
    """Return the ramses_rf heating zones.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: The zones.
    :rtype: Any
    """
    if function := api_function("get_zones"):
        return function(coordinator)
    return coordinator.zones


def get_entities(coordinator: Any) -> Any:
    """Return the entities of ramses_cc by unique id.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: The entities; not to be changed.
    :rtype: Any
    """
    if function := api_function("get_entities"):
        return function(coordinator)
    return coordinator.entities


def get_removed_device_ids(coordinator: Any) -> Any:
    """Return the devices removed since ramses_cc started.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: Their ids.
    :rtype: Any
    """
    if function := api_function("get_removed_device_ids"):
        return function(coordinator)
    return getattr(coordinator, "removed_devices", ())


def get_active_hgi_id(coordinator: Any) -> Any:
    """Return the gateway ramses_cc sends through.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: Its device id, if known.
    :rtype: Any
    """
    if function := api_function("get_active_hgi_id"):
        return function(coordinator)
    return coordinator.active_hgi_id


def get_pool_status(coordinator: Any) -> Any:
    """Return the status of each gateway of the gateway pool.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: Any
    :returns: One status per gateway.
    :rtype: Any
    """
    if function := api_function("get_pool_status"):
        return function(coordinator)
    return coordinator.get_pool_child_status()
