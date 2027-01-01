"""RAMSES RF UI - Handle the health warnings of a device.

Does what Settings -> Review device health does for one device in
ramses_cc, so the panel's Devices page can offer the same choices.

For a device that is silent (lost or orphaned):

- ``keep``: stop reporting it for the days ramses_cc gives
  (``_suppress_not_seen`` in its schema entry).

For a weak signal:

- ``suppress``: no future weak-signal warnings for the device
  (``_suppress_weak_signal`` in its schema entry).
- ``dismiss``: clear the warning now; it comes back only when the
  signal recovers and then degrades again.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Final, Literal

from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError

from ...framework.helpers import ramses_cc_api
from .accept_gate import ACCEPTED
from .cc import CcCoordinator, require_cc_api, scan_manager

# The ramses_cc config entry option that holds the schema.
CONF_SCHEMA: Final = "schema"

ACTION_SUPPRESS: Final = "suppress"
ACTION_DISMISS: Final = "dismiss"
WEAK_SIGNAL_ACTIONS: Final = (ACTION_SUPPRESS, ACTION_DISMISS)

SZ_SUPPRESS_WEAK_SIGNAL: Final = "_suppress_weak_signal"
SZ_SUPPRESS_NOT_SEEN: Final = "_suppress_not_seen"

# What ramses_cc needs for a keep that holds.
_DAYS_TO_KEEP: Final = "days_to_keep"


def active_weak_signals(coordinator: CcCoordinator) -> dict[str, str]:
    """Return the weak-signal warnings that are showing, by device id.

    A warning is showing until it is dismissed or suppressed.

    :param coordinator: The coordinator of the loaded ramses_cc entry.
    :type coordinator: CcCoordinator
    :returns: The warning text of each device with a showing warning.
    :rtype: dict[str, str]
    """
    if read := ramses_cc_api.api_function("get_discovery_metadata"):
        return {
            device_id: str(meta["weak_signal"])
            for device_id, meta in read(coordinator).items()
            if meta["weak_signal"] and not meta["weak_signal_dismissed"]
        }
    manager = coordinator.discovery_manager
    if manager is None:
        return {}
    return {
        device_id: str(meta.weak_signal)
        for device_id, meta in manager.metadata.items()
        if meta.weak_signal and not meta.weak_signal_dismissed
    }


class UnknownDeviceError(LookupError):
    """The discovery manager does not know the device."""


async def async_resolve_weak_signal(
    coordinator: CcCoordinator,
    device_id: str,
    action: Literal["suppress", "dismiss"],
    context: Context | None = None,
) -> bool:
    """Suppress or dismiss the weak-signal warning of a device.

    Suppressing is stored in the device's schema entry. A device with
    no schema entry cannot be suppressed: it is dismissed instead.

    :param coordinator: The coordinator of the loaded ramses_cc entry.
    :type coordinator: CcCoordinator
    :param device_id: The device, e.g. ``04:123456``.
    :type device_id: str
    :param action: ``suppress`` or ``dismiss``.
    :type action: str
    :param context: The user that asked for it, or None.
    :type context: Context | None
    :returns: True if future warnings are suppressed, False if the
        warning was dismissed.
    :rtype: bool
    :raises UnknownDeviceError: If the scan does not know the device.
    :raises CcApiError: If ramses_cc cannot save the options.
    """
    if resolve := ramses_cc_api.api_function("async_dismiss_weak_signal"):
        try:
            return bool(
                await resolve(
                    coordinator,
                    device_id,
                    suppress=action == ACTION_SUPPRESS,
                    context=context,
                )
            )
        except ServiceValidationError as err:
            raise UnknownDeviceError(device_id) from err
    if action == ACTION_SUPPRESS:
        require_cc_api(coordinator, "persist_options_no_reload", "options")
    manager = coordinator.discovery_manager
    meta = manager.metadata.get(device_id) if manager else None
    if meta is None:
        raise UnknownDeviceError(device_id)

    meta.weak_signal = None
    suppressed = False

    if action == ACTION_SUPPRESS:
        # Those of the entry: the copy of the coordinator can be behind.
        options = deepcopy(dict(coordinator.entry.options))
        schema = options.get(CONF_SCHEMA)
        dev_entry = schema.get(device_id) if isinstance(schema, dict) else None
        if isinstance(dev_entry, dict):
            dev_entry[SZ_SUPPRESS_WEAK_SIGNAL] = True
            suppressed = True
            # As the options flow: apply live, without a reload.  The
            # reload credit is ramses_cc's, rolled back if unchanged.
            coordinator.options = deepcopy(options)
            coordinator.persist_options_no_reload(options)

    if not suppressed:
        # Re-flagged only when the quality recovers and degrades again.
        meta.weak_signal_dismissed = True

    await coordinator.async_save_client_state()
    return suppressed


def can_keep(coordinator: CcCoordinator) -> bool:
    """Return whether this ramses_cc can keep a silent device.

    :param coordinator: The coordinator of the loaded ramses_cc entry.
    :type coordinator: CcCoordinator
    :returns: False too when the passive device scan is off.
    :rtype: bool
    """
    return hasattr(scan_manager(coordinator), _DAYS_TO_KEEP)


async def async_keep_device(
    coordinator: CcCoordinator, device_id: str, context: Context | None = None
) -> None:
    """Keep a silent device: ramses_cc stops reporting it for some days.

    The days are stored in the device's schema entry.  Without one it
    would be reported again at the next check, so that is refused.

    :param coordinator: The coordinator of the loaded ramses_cc entry.
    :type coordinator: CcCoordinator
    :param device_id: The device, e.g. ``04:123456``.
    :type device_id: str
    :param context: The user that asked for it, or None.
    :type context: Context | None
    :rtype: None
    :raises UnknownDeviceError: If the scan or the schema does not have
        the device.
    :raises CcApiError: If ramses_cc cannot keep it or save the options.
    """
    if keep := ramses_cc_api.api_function("async_keep_device"):
        try:
            await keep(coordinator, device_id, context=context)
        except ServiceValidationError as err:
            raise UnknownDeviceError(device_id) from err
        return
    require_cc_api(coordinator, "persist_options_no_reload", "options")
    manager = scan_manager(coordinator)
    meta = manager.metadata.get(device_id) if manager else None
    # Those of the entry: the copy of the coordinator can be behind.
    options = deepcopy(dict(coordinator.entry.options))
    dev_entry = (options.get(CONF_SCHEMA) or {}).get(device_id)
    if manager is None or meta is None or not isinstance(dev_entry, dict):
        raise UnknownDeviceError(device_id)
    require_cc_api(manager, _DAYS_TO_KEEP)

    meta.orphaned = None
    # The type of the status is the one of ramses_cc.
    accepted = type(meta.status)(ACCEPTED)
    if hasattr(meta, "set_status"):  # it also keeps the time of the change
        meta.set_status(accepted)
    else:
        meta.status = accepted

    dev_entry[SZ_SUPPRESS_NOT_SEEN] = manager.days_to_keep(device_id)
    # As the options flow: apply live, without a reload.
    coordinator.options = deepcopy(options)
    coordinator.persist_options_no_reload(options)
    await coordinator.async_save_client_state()
