"""RAMSES RF UI - Handle a device's weak-signal warning.

Does what Settings -> Review device health does for one weak-signal
device in ramses_cc, so the panel's Health tab can offer the same
choices:

- ``suppress``: no future weak-signal warnings for the device
  (``_suppress_weak_signal`` in its schema entry).
- ``dismiss``: clear the warning now; it comes back only when the
  signal recovers and then degrades again.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Final, Literal

from .cc import CcCoordinator, require_cc_api

# The ramses_cc config entry option that holds the schema.
CONF_SCHEMA: Final = "schema"

ACTION_SUPPRESS: Final = "suppress"
ACTION_DISMISS: Final = "dismiss"
WEAK_SIGNAL_ACTIONS: Final = (ACTION_SUPPRESS, ACTION_DISMISS)

SZ_SUPPRESS_WEAK_SIGNAL: Final = "_suppress_weak_signal"


def active_weak_signals(coordinator: CcCoordinator) -> dict[str, str]:
    """Return the weak-signal warnings that are showing, by device id.

    A warning is showing until it is dismissed or suppressed.

    :param coordinator: The coordinator of the loaded ramses_cc entry.
    :type coordinator: CcCoordinator
    :returns: The warning text of each device with a showing warning.
    :rtype: dict[str, str]
    """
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
    :returns: True if future warnings are suppressed, False if the
        warning was dismissed.
    :rtype: bool
    :raises UnknownDeviceError: If the scan does not know the device.
    :raises CcApiError: If ramses_cc cannot save the options.
    """
    if action == ACTION_SUPPRESS:
        require_cc_api(coordinator, "persist_options_no_reload", "options")
    manager = coordinator.discovery_manager
    meta = manager.metadata.get(device_id) if manager else None
    if meta is None:
        raise UnknownDeviceError(device_id)

    meta.weak_signal = None
    suppressed = False

    if action == ACTION_SUPPRESS:
        options = deepcopy(dict(coordinator.options))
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
