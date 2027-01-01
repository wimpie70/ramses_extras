"""RAMSES RF UI - The parts of ramses_cc the panel uses.

ramses_cc is a separate integration, with no type information for
other integrations.  The protocols here describe only what the panel
reads and writes of it, so the rest of the feature is typed.

Its schema helpers are optional: without them (an older ramses_cc),
the schema is saved without the ramses_cc validation and key order.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any, Final, Protocol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from ...framework.helpers import ramses_cc_api

try:
    from custom_components.ramses_cc.schemas import (
        order_schema,
        strip_traits_for_validation,
    )
except ImportError:  # pragma: no cover - ramses_cc without the helpers
    order_schema = None
    strip_traits_for_validation = None

CC_DOMAIN: Final = "ramses_cc"

# The ramses_cc schema helpers, when this ramses_cc has them.
ORDER_SCHEMA: Final[Callable[[dict[str, Any]], Any] | None] = order_schema
STRIP_TRAITS: Final[Callable[[dict[str, Any]], Any] | None] = (
    strip_traits_for_validation
)


class CcApiError(RuntimeError):
    """The loaded ramses_cc lacks something the panel writes with."""


def require_cc_api(coordinator: object, *names: str) -> None:
    """Fail clearly when ramses_cc lacks what a write needs.

    :param coordinator: The coordinator of the loaded ramses_cc entry.
    :type coordinator: object
    :param names: The attributes the write uses.
    :type names: str
    :raises CcApiError: When one is missing.
    """
    missing = [n for n in names if not hasattr(coordinator, n)]
    if missing:
        raise CcApiError(
            "This needs a newer ramses_cc: its coordinator has no "
            + ", ".join(missing)
            + "."
        )


class CcDeviceMetadata(Protocol):
    """The ramses_cc metadata of a device of the passive scan."""

    status: Any
    orphaned: str | None
    weak_signal: str | None
    weak_signal_dismissed: bool


class CcScanEntry(Protocol):
    """A device of the ramses_cc passive device scan."""

    def to_dict(self) -> dict[str, Any]:
        """Return the scan data and metadata of the device.

        :returns: The device as ramses_cc serializes it.
        :rtype: dict[str, Any]
        """


class CcDiscoveryManager(Protocol):
    """The ramses_cc passive device scan."""

    metadata: Mapping[str, CcDeviceMetadata]

    def get_devices(self) -> Iterable[CcScanEntry]:
        """Return the devices of the scan.

        :returns: The scan entries.
        :rtype: Iterable[CcScanEntry]
        """

    def days_to_keep(self, device_id: str) -> int:
        """Return for how many days a silent device is kept.

        :param device_id: The device to keep.
        :type device_id: str
        :returns: The days, counted from when it was last seen.
        :rtype: int
        """


class CcCoordinator(Protocol):
    """The coordinator of a loaded ramses_cc config entry.

    ``zones`` and ``devices`` are ramses_rf objects, which the panel
    reads by attribute (``getattr``), as they differ between ramses_rf
    versions.
    """

    hass: HomeAssistant
    entry: ConfigEntry
    options: dict[str, Any]
    zones: Iterable[Any]
    devices: Iterable[Any]
    entities: Mapping[str, Any]
    discovery_manager: CcDiscoveryManager | None
    removed_devices: set[str]
    client: Any

    @property
    def active_hgi_id(self) -> str | None:
        """Return the gateway ramses_cc sends through.

        :returns: The gateway's device id, if known.
        :rtype: str | None
        """

    def get_pool_child_status(self) -> list[dict[str, object]]:
        """Return the status of each gateway of the gateway pool.

        :returns: One status dict per gateway.
        :rtype: list[dict[str, object]]
        """

    def persist_options_no_reload(self, options: Mapping[str, Any]) -> None:
        """Save options without a reload; the credit is rolled back.

        :param options: The full options mapping to persist.
        :type options: Mapping[str, Any]
        :rtype: None
        """

    async def async_save_client_state(self) -> None:
        """Save the ramses_cc state (discovery metadata included).

        :rtype: None
        """


def loaded_coordinator(hass: HomeAssistant) -> CcCoordinator | None:
    """Return the coordinator of the loaded ramses_cc entry, if any.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: The coordinator, or None when ramses_cc is not loaded.
    :rtype: CcCoordinator | None
    """
    if read := ramses_cc_api.api_function("get_coordinator"):
        return read(hass)  # type: ignore[no-any-return]
    for entry in hass.config_entries.async_loaded_entries(CC_DOMAIN):
        coordinator: CcCoordinator | None = getattr(entry, "runtime_data", None)
        if coordinator is not None:
            return coordinator
    return None


def devices_left(coordinator: CcCoordinator, schema: Any) -> list[Any]:
    """Return the devices of ramses_rf without those that were removed.

    ramses_rf cannot forget a device: one removed with the ramses_cc
    action ``remove_device`` stays in its memory until it restarts.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: CcCoordinator
    :param schema: The ramses_cc system schema.
    :type schema: Any
    :returns: The ramses_rf devices.
    :rtype: list[Any]
    """
    removed = ramses_cc_api.get_removed_device_ids(coordinator)
    in_schema = str(schema)
    return [
        dev
        for dev in ramses_cc_api.get_devices(coordinator)
        if (dev_id := str(getattr(dev, "id", ""))) not in removed or dev_id in in_schema
    ]


def scan_manager(coordinator: CcCoordinator) -> CcDiscoveryManager | None:
    """Return the passive device scan; None when it is off or absent.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: CcCoordinator
    :returns: The ramses_cc discovery manager, or None.
    :rtype: CcDiscoveryManager | None
    """
    # getattr: older ramses_cc versions have no discovery_manager.
    manager: CcDiscoveryManager | None = getattr(
        coordinator,
        "discovery_manager",
        None,
    )
    return manager


def scan_entries(coordinator: CcCoordinator) -> list[dict[str, Any]]:
    """Return every scan entry, devices and zone-id carriers alike.

    ramses_cc versions before the child-id exclusion (ramses-rf/ramses_cc
    PR 1527) surface the zone-id annotation carriers in ``get_devices()``;
    newer ones move them to ``get_annotation_entries()``.  The two never
    overlap — the accessor exists exactly when the exclusion applies — so
    concatenating both covers every version.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: CcCoordinator
    :returns: The entries as ramses_cc serializes them.
    :rtype: list[dict[str, Any]]
    """
    if read := ramses_cc_api.api_function("get_discovery_entries"):
        return read(coordinator, include_annotations=True)  # type: ignore[no-any-return]
    manager = scan_manager(coordinator)
    if manager is None:
        return []
    entries = [entry.to_dict() for entry in manager.get_devices()]
    annotations = getattr(manager, "get_annotation_entries", None)
    if callable(annotations):
        entries.extend(entry.to_dict() for entry in annotations())
    return [entry for entry in entries if isinstance(entry, dict)]
