"""RAMSES RF UI - How the panel arranges things, kept in Home Assistant.

The order of the zones of each controller on the Home view, the order of
the devices in each zone, and which devices and zones were changed by
hand in the panel (marked ``M``).
All are for display only: the zone numbers of the controller and the
ramses_cc schema are not changed.  The marks are kept here, not as a
``_skipped`` trait in the schema: ramses_cc treats ``_skipped`` as
"deferred", puts such a device on its block list and removes the trait
again from devices in a zone.  Saved in Home Assistant's storage
(``.storage/ramses_extras_ramses_rf_ui``), so every browser and the
dashboard card show the same order.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any, Final

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import SZ_DEVICE_COMMENTS

STORE_KEY: Final = "ramses_extras_ramses_rf_ui"
STORE_VERSION: Final = 1
DATA_KEY: Final = "ramses_extras_ramses_rf_ui_layout"
SZ_ZONE_ORDER: Final = "zone_order"
SZ_DEVICE_ORDER: Final = "device_order"
SZ_MANUAL_DEVICES: Final = "manual_devices"
SZ_DEVICE_ORIGIN: Final = "device_origin"

# Schema keys used to find where a device sits, and the auto-generated
# comment that holds the zone ramses_cc's discovery inferred.
SZ_ZONES: Final = "zones"
SZ_SENSOR: Final = "sensor"
SZ_ACTUATORS: Final = "actuators"
# "... bound to 01:087800. zone 00. ..." -> the "00".
_COMMENT_ZONE_RE: Final = re.compile(r"\bzone\s+([0-9A-Fa-f]{2})\b")


class PanelLayout:
    """The saved arrangement of the panel."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the layout; it is empty until loaded.

        :param hass: Home Assistant instance.
        :type hass: HomeAssistant
        :rtype: None
        """
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORE_VERSION,
            STORE_KEY,
        )
        self.zone_order: dict[str, list[str]] = {}
        # Zone id (``<controller>_<index>``) -> its devices, in order.
        self.device_order: dict[str, list[str]] = {}
        self.manual_devices: set[str] = set()
        # Device -> the zone ramses_cc's discovery had put it in, before
        # it was first moved by hand.
        self.device_origin: dict[str, str] = {}

    async def async_load(self) -> None:
        """Load the saved layout from Home Assistant's storage.

        Anything not in the expected shape is left out.

        :rtype: None
        """
        data = await self._store.async_load() or {}
        self.zone_order = _orders(data.get(SZ_ZONE_ORDER))
        self.device_order = _orders(data.get(SZ_DEVICE_ORDER))
        items = data.get(SZ_MANUAL_DEVICES)
        if isinstance(items, list):
            self.manual_devices.update(str(i) for i in items)
        origin = data.get(SZ_DEVICE_ORIGIN)
        if isinstance(origin, dict):
            self.device_origin = {str(d): str(z) for d, z in origin.items()}

    async def async_set_zone_order(
        self, controller_id: str, order: Iterable[str]
    ) -> None:
        """Save the display order of the zones of a controller.

        :param controller_id: The controller.
        :type controller_id: str
        :param order: Its zone indexes, in display order.
        :type order: Iterable[str]
        :rtype: None
        """
        self.zone_order[controller_id] = [str(i) for i in order]
        await self._async_save()

    async def async_set_device_order(self, zone_id: str, order: Iterable[str]) -> None:
        """Save the display order of the devices of a zone.

        :param zone_id: The zone, as ``<controller>_<index>``.
        :type zone_id: str
        :param order: Its device ids, in display order.
        :type order: Iterable[str]
        :rtype: None
        """
        self.device_order[zone_id] = [str(i) for i in order]
        await self._async_save()

    async def _async_save(self) -> None:
        """Save the layout to Home Assistant's storage."""
        await self._store.async_save(
            {
                SZ_ZONE_ORDER: self.zone_order,
                SZ_DEVICE_ORDER: self.device_order,
                SZ_MANUAL_DEVICES: sorted(self.manual_devices),
                SZ_DEVICE_ORIGIN: dict(sorted(self.device_origin.items())),
            }
        )

    async def async_mark_manual(
        self,
        devices: Iterable[str] = (),
        old_schema: Mapping[str, Any] | None = None,
        new_schema: Mapping[str, Any] | None = None,
    ) -> None:
        """Mark devices as changed by hand in the panel.

        With both schemas, a device that was moved takes the zone of its
        ``device_comments`` entry as its origin: the mark goes away when
        the device is put back there.

        :param devices: Device ids to mark.
        :type devices: Iterable[str]
        :param old_schema: The schema before the change.
        :type old_schema: Mapping[str, Any] | None
        :param new_schema: The schema after the change.
        :type new_schema: Mapping[str, Any] | None
        :rtype: None
        """
        devices = list(devices)
        if old_schema is not None and new_schema is not None:
            self._note_origins(devices, old_schema, new_schema)
        self.manual_devices.update(devices)
        await self._async_save()

    def _note_origins(
        self,
        devices: Iterable[str],
        old: Mapping[str, Any],
        new: Mapping[str, Any],
    ) -> None:
        """Remember where discovery had put the devices that were moved.

        Only the first move counts, and a change that left the device in
        its zone (a name, an owner) records nothing.
        """
        before = _schema_device_zones(old)
        after = _schema_device_zones(new)
        comments = old.get(SZ_DEVICE_COMMENTS)
        comments = comments if isinstance(comments, Mapping) else {}
        for dev_id in devices:
            if dev_id in self.device_origin:
                continue
            before_zone = before.get(dev_id)
            if before_zone == after.get(dev_id):
                continue
            # The comment names the discovery zone for a device scan
            # placed on its own — but ramses_cc rewrites comments from
            # the effective placement every save cycle, so for a device
            # already placed the comment just echoes the schema.  At the
            # first move the zone before the move is the discovery
            # placement itself: use it when the comment has nothing
            # (not written yet, or never will be).
            zone = _comment_zone(comments, dev_id) or before_zone
            if zone is not None:
                self.device_origin[dev_id] = zone

    async def async_persist(self) -> None:
        """Save the current layout to Home Assistant's storage.

        For a caller that changed the layout from a synchronous context
        (e.g. :meth:`autoclear_manual_devices`) and schedules the save.

        :rtype: None
        """
        await self._async_save()

    def autoclear_manual_devices(
        self,
        schema: Mapping[str, Any],
        scan_zones: Mapping[str, str] | None = None,
    ) -> set[str]:
        """Drop the ``M`` mark of a device the schema and auto-detect agree on.

        A device that sits in the zone ramses_cc's discovery inferred has
        nothing hand-made left, so its mark goes.  That zone is, when
        ramses_cc provides it, the scan engine's ``scan_zone_index`` —
        pure RF evidence that is never rewritten by schema placement.
        Without it (older ramses_cc) the fallbacks are, for a device
        moved by hand, its origin — the comment is rewritten with every
        move, so the zone before the first move is kept apart — and the
        ``zone NN`` of its ``device_comments`` entry.  A moved device
        keeps its mark until it is put back there.  The mark of a device
        in no zone that was not taken out of one (an orphans list) goes
        too: only its owner was set, and nothing placed it by hand.  This
        does not save; the caller persists with :meth:`async_persist`
        when the returned set is non-empty.

        :param schema: The ramses_cc system schema.
        :type schema: Mapping[str, Any]
        :param scan_zones: The scan engine's zone evidence by device id
            (its ``scan_zone_index``, already normalized), or None when
            ramses_cc does not provide it.
        :type scan_zones: Mapping[str, str] | None
        :returns: The device ids whose mark was removed (empty if none).
        :rtype: set[str]
        """
        if not isinstance(schema, Mapping):
            return set()  # type: ignore[unreachable]
        scan_zones = scan_zones or {}
        placed = _schema_device_zones(schema)
        comments = schema.get(SZ_DEVICE_COMMENTS)
        comments = comments if isinstance(comments, Mapping) else {}
        out = _orphan_ids(schema)
        stale = {
            dev_id
            for dev_id in self.manual_devices
            if (
                (actual := placed.get(dev_id)) is not None
                and self._known_zone(comments, dev_id, scan_zones) == actual
            )
            or (actual is None and dev_id not in out)
        }
        self.manual_devices.difference_update(stale)
        self.device_origin = {
            dev_id: zone
            for dev_id, zone in self.device_origin.items()
            if dev_id in self.manual_devices
        }
        return stale

    def _known_zone(
        self,
        notes: Mapping[str, Any],
        dev: str,
        scan_zones: Mapping[str, str],
    ) -> str | None:
        """Return the zone discovery put a device in, if it is known.

        The scan engine's evidence comes first: it is pure RF evidence,
        sticky across restarts and never rewritten by schema placement,
        so it is fresher than the origin captured at move time.  The
        origin and the comment parse are the fallbacks for a ramses_cc
        that does not expose the evidence yet.
        """
        return (
            scan_zones.get(dev)
            or self.device_origin.get(dev)
            or _comment_zone(notes, dev)
        )

    def mark_tree(self, tree: dict[str, Any]) -> None:
        """Add ``manual`` to the devices of a system tree.

        :param tree: The result of ``build_system_tree``.
        :type tree: dict[str, Any]
        :rtype: None
        """
        _mark_devices(tree, self.manual_devices)


def _mark_devices(node: Any, manual: set[str]) -> None:
    """Set ``manual`` on every device node below a tree node."""
    if isinstance(node, dict):
        dev_id = node.get("id")
        if node.get("role") is not None or "weak_signal" in node:
            node["manual"] = dev_id in manual
        for value in node.values():
            _mark_devices(value, manual)
    elif isinstance(node, list):
        for item in node:
            _mark_devices(item, manual)


def _schema_device_zones(schema: Mapping[str, Any]) -> dict[str, str]:
    """Map each device to the zone index it sits in, per the schema.

    A device belongs to a zone as its ``sensor`` or one of its
    ``actuators``.  The first zone a device is found in wins.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :returns: ``{device_id: zone_index}``.
    :rtype: dict[str, str]
    """
    placed: dict[str, str] = {}
    for entry in schema.values():
        if not isinstance(entry, Mapping):
            continue
        zones = entry.get(SZ_ZONES)
        if not isinstance(zones, Mapping):
            continue
        for index, zone in zones.items():
            if not isinstance(zone, Mapping):
                continue
            members: list[str] = []
            sensor = zone.get(SZ_SENSOR)
            if isinstance(sensor, str):
                members.append(sensor)
            actuators = zone.get(SZ_ACTUATORS)
            if isinstance(actuators, list):
                members.extend(a for a in actuators if isinstance(a, str))
            for dev_id in members:
                placed.setdefault(dev_id, str(index))
    return placed


def _orphan_ids(schema: Mapping[str, Any]) -> set[str]:
    """Return the devices in any ``orphans`` list of the schema."""
    found: set[str] = set()
    for node in [schema, *schema.values()]:
        if not isinstance(node, Mapping):
            continue
        for key in ("orphans", "orphans_heat", "orphans_hvac"):
            items = node.get(key)
            if isinstance(items, list):
                found.update(i for i in items if isinstance(i, str))
    return found


def _comment_zone(comments: Mapping[str, Any], dev_id: str) -> str | None:
    """Return the zone index in a device's auto-generated comment.

    E.g. ``Likely TRV. bound to 01:087800. zone 00.`` -> ``00``.

    :param comments: The schema's ``device_comments`` map.
    :type comments: Mapping[str, Any]
    :param dev_id: The device whose comment to read.
    :type dev_id: str
    :returns: The zone index, or None when there is none.
    :rtype: str | None
    """
    text = comments.get(dev_id)
    if not isinstance(text, str):
        return None
    match = _COMMENT_ZONE_RE.search(text)
    return match.group(1) if match else None


def get_layout(hass: HomeAssistant) -> PanelLayout | None:
    """Return the panel layout, if the feature is running.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: The layout, or None when the feature is not running.
    :rtype: PanelLayout | None
    """
    layout = hass.data.get(DATA_KEY)
    return layout if isinstance(layout, PanelLayout) else None


def _orders(saved: Any) -> dict[str, list[str]]:
    """Return saved orders; anything not in that shape is left out."""
    if not isinstance(saved, dict):
        return {}
    return {
        str(key): [str(i) for i in items]
        for key, items in saved.items()
        if isinstance(items, list)
    }


def sort_devices(
    devices: list[dict[str, Any]], order: Iterable[str]
) -> list[dict[str, Any]]:
    """Return the devices of a zone in a saved order.

    Only the actuators of the schema are ordered: the sensor stays first
    and the learned devices last.  Actuators not in the saved order (new
    ones) follow the others, in the order of the schema.

    :param devices: The device nodes of a zone.
    :type devices: list[dict[str, Any]]
    :param order: The saved device ids.
    :type order: Iterable[str]
    :returns: The same devices, in display order.
    :rtype: list[dict[str, Any]]
    """
    position = {dev_id: n for n, dev_id in enumerate(order)}

    def sortable(dev: Mapping[str, Any]) -> bool:
        return dev["role"] == "actuator" and not dev["learned"]

    ordered = iter(
        sorted(
            filter(sortable, devices),
            key=lambda d: position.get(d["id"], len(position)),
        )
    )
    return [next(ordered) if sortable(d) else d for d in devices]


def sort_zones(
    zones: list[Mapping[str, Any]], order: Iterable[str]
) -> list[Mapping[str, Any]]:
    """Return zones in a saved order.

    Zones not in the saved order (new ones) follow, by index.

    :param zones: The zone nodes of a system (with ``index``).
    :type zones: list[Mapping[str, Any]]
    :param order: The saved zone indexes.
    :type order: Iterable[str]
    :returns: The same zones, in display order.
    :rtype: list[Mapping[str, Any]]
    """
    position = {idx: n for n, idx in enumerate(order)}
    return sorted(
        zones,
        key=lambda z: (position.get(z["index"], len(position)), z["index"]),
    )
