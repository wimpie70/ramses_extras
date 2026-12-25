"""RAMSES RF UI - Put a device in a zone, move it, or take it out.

A zone has one sensor (a thermostat or other room sensor) and any number
of actuators (radiator valves, relays).  Assigning a device writes it in
the ramses_cc system schema, as the ramses_cc options flow would, and
takes it out of the orphan lists and any other zone first, so a device
is never in two places.  The device type chosen in the panel is saved as
the device's ``_class``, and a zone with radiator valves and no class
yet becomes a radiator valve zone.  ramses_cc reloads to apply the new
schema.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from typing import Any, Final

from ramses_rf.const import (
    DEV_TYPE_MAP,
    SZ_ACTUATORS,
    SZ_SENSOR,
    SZ_ZONES,
    DevType,
)
from ramses_rf.schemas import SZ_REMOTES, SZ_SENSORS

from .accept_gate import owner_choices, root_owner
from .const import SZ_CLASS_TRAIT, SZ_DEVICE_COMMENTS, SZ_MAIN_TCS

SZ_OWNER_TRAIT: Final = "_owner"
_COMMENT_ZONE: Final = re.compile(r"\bzone [0-9A-Fa-f]{2}\b")
_COMMENT_CONTROLLER: Final = re.compile(r"\bbound to (?:01|23):\d{6}\b")
_DEVICE_ID: Final = re.compile(r"^\d\d:\d{6}$")
SZ_ZONE_CLASS: Final = "class"
SZ_ZONE_NAME: Final = "_name"
ZONE_CLASS_RADIATOR: Final = "radiator_valve"
SZ_ORPHANS: Final = "orphans"
SZ_ORPHANS_HEAT: Final = "orphans_heat"
SZ_ORPHANS_HVAC: Final = "orphans_hvac"

ROLE_SENSOR: Final = "sensor"
ROLE_ACTUATOR: Final = "actuator"

# The ramses_rf heat device types a zone can hold, with their role and
# a name for the panel; other types are not zone devices.
ZONE_DEVICE_TYPES: Final[dict[str, tuple[str, str]]] = {
    "THM": (ROLE_SENSOR, "Thermostat"),
    "DTS": (ROLE_SENSOR, "Digital thermostat (DTS92)"),
    "DT2": (ROLE_SENSOR, "Digital thermostat (DTS92E)"),
    "RND": (ROLE_SENSOR, "Round thermostat (TR87RF)"),
    "HCW": (ROLE_SENSOR, "Analog thermostat"),
    "TRV": (ROLE_ACTUATOR, "Radiator valve"),
    "TR0": (ROLE_ACTUATOR, "Radiator valve (00:)"),
    "BDR": (ROLE_ACTUATOR, "Relay (BDR91)"),
}
RADIATOR_TYPES: Final = frozenset({"TRV", "TR0"})

# The ventilation (HVAC) types of ramses_rf, by their short and long name
# (``FAN``, ``ventilator``): a schema ``_class`` can be either.
VENTILATION_TYPES: Final[frozenset[str]] = frozenset(
    str(name).upper()
    for name in (
        DevType.HVC,
        *DEV_TYPE_MAP.HVAC_SLUGS,
        *DEV_TYPE_MAP.HVAC_SLUGS.values(),
    )
)
FAN_TYPES: Final = frozenset({"FAN", "VENTILATOR"})

# The zone classes ramses_rf accepts, with a name for the panel.
ZONE_CLASSES: Final[dict[str, str]] = {
    "radiator_valve": "Radiator valves",
    "underfloor_heating": "Underfloor heating",
    "zone_valve": "Zone valve",
    "mixing_valve": "Mixing valve",
    "electric_heat": "Electric heat",
}


class ZoneAssignError(ValueError):
    """The device cannot be put in that zone; ``code`` says why."""

    def __init__(self, code: str, message: str) -> None:
        """Initialize the error.

        :param code: A short error code for the websocket result.
        :type code: str
        :param message: A sentence for the user.
        :type message: str
        :rtype: None
        """
        super().__init__(message)
        self.code = code


def zone_role(device_type: str | None) -> str | None:
    """Return the role a device type has in a zone, if any.

    :param device_type: The device type, like ``TRV`` or ``THM``.
    :type device_type: str | None
    :returns: ``sensor``, ``actuator``, or None if the type is not a
        zone device.
    :rtype: str | None
    """
    entry = ZONE_DEVICE_TYPES.get(str(device_type or "").upper())
    return entry[0] if entry else None


def is_fan(traits: Any) -> bool:
    """Return whether a schema entry is the one of a fan.

    :param traits: The entry of a device in the schema.
    :type traits: Any
    :returns: True if it has the lists of a fan (``remotes``,
        ``sensors``) or the type of one.
    :rtype: bool
    """
    if not isinstance(traits, dict):
        return False
    if SZ_REMOTES in traits or SZ_SENSORS in traits:
        return True
    return str(traits.get(SZ_CLASS_TRAIT) or "").upper() in FAN_TYPES


def is_ventilation(
    schema: Mapping[str, Any], device_id: str, seen_type: str | None = None
) -> bool:
    """Return whether a device is of a ventilation system.

    A fan, a remote, a CO2 or humidity sensor: these go in no heating
    zone and under no heating controller.

    :param schema: The ramses_cc system schema: its ``_class`` counts.
    :type schema: Mapping[str, Any]
    :param device_id: The device to look at.
    :type device_id: str
    :param seen_type: The type ramses_rf gives it, for when the schema
        has none.
    :type seen_type: str | None
    :rtype: bool
    """
    entry = schema.get(device_id)
    traits = entry if isinstance(entry, dict) else {}
    dev_type = traits.get(SZ_CLASS_TRAIT) or seen_type
    return is_fan(traits) or str(dev_type or "").upper() in VENTILATION_TYPES


def zone_index(value: Any) -> str | None:
    """Return a zone index as the schema writes it, or None.

    Zone indexes are hexadecimal, ``00`` to ``0F``.

    :param value: A zone index, like ``7``, ``07`` or ``0a``.
    :type value: Any
    :returns: The index with two upper-case digits (``07``, ``0A``),
        or None if it is not a zone index.
    :rtype: str | None
    """
    text = str(value or "").strip().upper()
    if not text:
        return None
    try:
        number = int(text, 16)
    except ValueError:
        return None
    return f"{number:02X}" if 0 <= number < 0x10 else None


def _without(items: list[Any], device_id: str) -> list[Any]:
    """Return a list without a device."""
    return [d for d in items if d != device_id]


def remove_from_lists(schema: dict[str, Any], device_id: str) -> None:
    """Take a device out of every zone and orphan list of a schema.

    :param schema: The schema copy being edited.
    :type schema: dict[str, Any]
    :param device_id: The device to take out.
    :type device_id: str
    :rtype: None
    """
    for key in (SZ_ORPHANS_HEAT, SZ_ORPHANS_HVAC):
        if isinstance(schema.get(key), list):
            schema[key] = _without(schema[key], device_id)
    for value in schema.values():
        if not isinstance(value, dict):
            continue
        # A system can have its own orphan lists too.
        for key in (SZ_ORPHANS, SZ_ORPHANS_HEAT, SZ_ORPHANS_HVAC):
            if isinstance(value.get(key), list):
                value[key] = _without(value[key], device_id)
        zones = value.get(SZ_ZONES)
        if not isinstance(zones, dict):
            continue
        for zone in zones.values():
            if not isinstance(zone, dict):
                continue
            if zone.get(SZ_SENSOR) == device_id:
                del zone[SZ_SENSOR]
            if isinstance(zone.get(SZ_ACTUATORS), list):
                zone[SZ_ACTUATORS] = _without(zone[SZ_ACTUATORS], device_id)


def _zones_to_edit(new: dict[str, Any], controller_id: str) -> dict[str, Any]:
    """Return the zones of a controller in a schema copy, to edit.

    The ``zones`` mapping is created when the controller has none.

    :param new: The schema copy being edited.
    :type new: dict[str, Any]
    :param controller_id: The controller.
    :type controller_id: str
    :returns: The controller's ``zones`` mapping.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: ``unknown_controller`` when it is not there.
    """
    system = new.get(controller_id)
    if not isinstance(system, dict):
        raise ZoneAssignError(
            "unknown_controller", f"Unknown controller {controller_id}."
        )
    zones = system.get(SZ_ZONES)
    if not isinstance(zones, dict):
        zones = system[SZ_ZONES] = {}
    return zones


def assign_to_zone(
    schema: Mapping[str, Any],
    device_id: str,
    device_type: str | None,
    controller_id: str,
    index: str,
) -> dict[str, Any]:
    """Return a copy of a schema with a device in a zone.

    The device is first taken out of every other zone and orphan list.
    A sensor type becomes the zone's sensor, replacing a radiator
    valve that stood in as sensor; other sensors are not replaced.  A
    device already in the zone keeps its place there, and a radiator
    valve that stands in as the sensor stays the sensor too.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param device_id: The device to place.
    :type device_id: str
    :param device_type: Its type (``THM``, ``TRV``, ...): saved as its
        ``_class``, and decides sensor or actuator.
    :type device_type: str | None
    :param controller_id: The controller of the zone.
    :type controller_id: str
    :param index: The zone index (``07``).
    :type index: str
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When the device cannot go in that zone,
        or the controller is not in the schema.
    """
    role = zone_role(device_type)
    if role is None:
        raise ZoneAssignError(
            "not_zone_device",
            f"{device_id} ({device_type or 'unknown type'}) is not a zone "
            "sensor or actuator.",
        )
    if is_ventilation(schema, device_id):
        raise ZoneAssignError(
            "not_zone_device",
            f"{device_id} is a ventilation device: it has no heating zone.",
        )
    if (idx := zone_index(index)) is None:
        raise ZoneAssignError("invalid_zone", f"{index} is not a zone index.")
    if device_id == controller_id:
        raise ZoneAssignError(
            "invalid_zone",
            "A controller is not a zone device.",
        )

    new = copy.deepcopy(dict(schema))
    zones = _zones_to_edit(new, controller_id)
    zone = zones.get(idx)
    if not isinstance(zone, dict):
        zone = zones[idx] = {}

    # A radiator valve of the zone can stand in as its sensor; a real
    # sensor (a thermostat) replaces it; the valve stays an actuator.
    current = zone.get(SZ_SENSOR)
    stand_in = current in (zone.get(SZ_ACTUATORS) or [])
    taken = current not in (None, device_id) and not stand_in
    if role == ROLE_SENSOR and taken:
        raise ZoneAssignError(
            "sensor_taken",
            f"Zone {idx} already has a sensor, {zone[SZ_SENSOR]}.",
        )

    dev_type = str(device_type).upper()
    traits = new.get(device_id)
    traits = dict(traits) if isinstance(traits, dict) else {}
    old_type = traits.get(SZ_CLASS_TRAIT)
    actuators = list(zone.get(SZ_ACTUATORS) or [])
    # Not when its type is corrected from a sensor to a valve.
    stays_sensor = (
        current == device_id
        and dev_type in RADIATOR_TYPES
        and zone_role(old_type) != ROLE_SENSOR
    )

    remove_from_lists(new, device_id)
    if role == ROLE_SENSOR or stays_sensor:
        zone[SZ_SENSOR] = device_id
    if role == ROLE_ACTUATOR:
        if device_id in actuators:
            zone[SZ_ACTUATORS] = actuators
        elif not (stays_sensor and old_type == dev_type):
            zone[SZ_ACTUATORS] = [*actuators, device_id]
    if dev_type in RADIATOR_TYPES and not zone.get(SZ_ZONE_CLASS):
        zone[SZ_ZONE_CLASS] = ZONE_CLASS_RADIATOR
    traits[SZ_CLASS_TRAIT] = dev_type
    # As the ramses_cc schema editor does: a device with no owner gets
    # the schema's owner.
    if not isinstance(traits.get(SZ_OWNER_TRAIT), str) and isinstance(
        owner := new.get(SZ_OWNER_TRAIT), str
    ):
        traits[SZ_OWNER_TRAIT] = owner
    new[device_id] = traits
    # Keep the device's comment on the new zone, as the ramses_cc
    # schema editor does: a stale "zone XX" would put it back in the
    # old zone, a stale "bound to" in a zone of the old controller.
    comments = new.get(SZ_DEVICE_COMMENTS)
    if isinstance(comments, dict) and isinstance(comments.get(device_id), str):
        comments[device_id] = _COMMENT_CONTROLLER.sub(
            f"bound to {controller_id}",
            _COMMENT_ZONE.sub(f"zone {idx}", comments[device_id]),
        )
    return new


def add_zone(
    schema: Mapping[str, Any],
    controller_id: str,
    index: str,
    zone_class: str | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    """Return a copy of a schema with an empty zone added.

    For a zone ramses_rf did not find by itself.  The zone has no
    sensor or actuators yet; devices are put in it afterwards.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param controller_id: The controller of the zone.
    :type controller_id: str
    :param index: The zone index (``07``).
    :type index: str
    :param zone_class: A key of ``ZONE_CLASSES``, or None to leave the
        class to ramses_rf.
    :type zone_class: str | None
    :param name: The name of the zone (``_name``), or None or blank for
        none.
    :type name: str | None
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When the zone cannot be added.
    """
    if (idx := zone_index(index)) is None:
        raise ZoneAssignError("invalid_zone", f"{index} is not a zone index.")
    if zone_class is not None and zone_class not in ZONE_CLASSES:
        msg = f"{zone_class} is not a zone class."
        raise ZoneAssignError("invalid_class", msg)
    new = copy.deepcopy(dict(schema))
    zones = _zones_to_edit(new, controller_id)
    if idx in zones:
        raise ZoneAssignError(
            "zone_exists", f"Zone {idx} already exists on {controller_id}."
        )
    zones[idx] = {SZ_ZONE_CLASS: zone_class} if zone_class else {}
    if name and name.strip():
        zones[idx][SZ_ZONE_NAME] = name.strip()
    return new


def delete_zone(
    schema: Mapping[str, Any],
    controller_id: str,
    index: Any,
) -> dict[str, Any]:
    """Return a copy of a schema without one zone of a controller.

    Every device in the zone goes to ``orphans_heat``, as when it is
    taken out of the zone, so no device is lost from the schema and each
    can be put in another zone again.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param controller_id: The controller the zone belongs to.
    :type controller_id: str
    :param index: The zone number, such as ``"03"``.
    :type index: Any
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When the zone number is invalid, the
        controller is not in the schema or it has no such zone.
    """
    idx = zone_index(index)
    if idx is None:
        raise ZoneAssignError("invalid_zone", f"{index!r} is not a zone.")
    system = schema.get(controller_id)
    if not isinstance(system, dict):
        msg = f"{controller_id} is not in the schema."
        raise ZoneAssignError("unknown_controller", msg)
    zones = system.get(SZ_ZONES)
    zone = zones.get(idx) if isinstance(zones, dict) else None
    if zone is None:
        msg = f"{controller_id} has no zone {idx}."
        raise ZoneAssignError("no_such_zone", msg)
    new = copy.deepcopy(dict(schema))
    devices = [zone.get(SZ_SENSOR), *(zone.get(SZ_ACTUATORS) or [])]
    for device_id in devices:
        if isinstance(device_id, str) and zone_of(new, device_id):
            new = remove_from_zone(new, device_id)
    del new[controller_id][SZ_ZONES][idx]
    return new


def set_main_tcs(
    schema: Mapping[str, Any],
    controller_id: str,
) -> dict[str, Any]:
    """Return a copy of a schema with ``main_tcs`` set.

    ramses_cc puts the devices it accepts under the main controller.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param controller_id: The controller (``01:...``) to make main.
    :type controller_id: str
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When it is not a controller in the schema.
    """
    if not controller_id.startswith("01:"):
        msg = f"{controller_id} is not a controller."
        raise ZoneAssignError("not_a_controller", msg)
    if not isinstance(schema.get(controller_id), dict):
        msg = f"{controller_id} is not in the schema."
        raise ZoneAssignError("unknown_controller", msg)
    new = copy.deepcopy(dict(schema))
    new[SZ_MAIN_TCS] = controller_id
    return new


def set_device_name(
    schema: Mapping[str, Any],
    device_id: str,
    name: str,
) -> dict[str, Any]:
    """Return a copy of a schema with the ``_name`` of a device set.

    ramses_cc uses a device's ``_name`` as its display name (the alias
    ramses_rf gets); a blank name removes it.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param device_id: The device, which must be in the schema.
    :type device_id: str
    :param name: The name; blank removes it.
    :type name: str
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When the device is not in the schema.
    """
    if not isinstance(schema.get(device_id), dict):
        msg = f"{device_id} is not in the schema."
        raise ZoneAssignError("unknown_device", msg)
    new = copy.deepcopy(dict(schema))
    if name.strip():
        new[device_id][SZ_ZONE_NAME] = name.strip()
    else:
        new[device_id].pop(SZ_ZONE_NAME, None)
    return new


def set_device_owner(
    schema: Mapping[str, Any],
    device_id: str,
    owner: str,
    set_root: bool = False,
) -> dict[str, Any]:
    """Return a copy of a schema with the ``_owner`` of a device set.

    A gateway can be given any owner; as when ramses_cc adopts a
    gateway, the schema's own owner is set too if it has none: it was
    ``me`` until then, so the devices of ``me`` follow, or ramses_cc
    would take them for another owner's.  Any other device can only take
    the owner of a gateway — or keep the owner it already has, so a
    deliberate foreign owner stays representable (multi-dwelling setups,
    mirroring ramses_cc's ``device_owner_choices``): another name marks
    it as another owner's, and ramses_cc then blocks it.

    Devices never follow a gateway's new owner of themselves: ramses_cc
    mass-renames only when the schema's own owner is renamed, and here
    that is the ``set_root`` path.  Tagging a gateway as another
    owner's must not re-own the devices behind every other gateway
    that happens to share the old owner's name.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param device_id: The device, which must be in the schema.
    :type device_id: str
    :param owner: The owner name.
    :type owner: str
    :param set_root: For a gateway, also make the name the schema's own
        owner, so the gateway stays an accepted member of the pool.  The
        devices of the previous own owner follow.
    :type set_root: bool
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When the owner is empty or not allowed, or
        the device is not in the schema.
    """
    name = owner.strip()
    if not name:
        raise ZoneAssignError("invalid_owner", "The owner name is empty.")
    if not isinstance(schema.get(device_id), dict):
        msg = f"{device_id} is not in the schema."
        raise ZoneAssignError("unknown_device", msg)
    is_gateway = device_id.startswith("18:")
    entry = schema[device_id]
    existing = entry.get(SZ_OWNER_TRAIT) if isinstance(entry, dict) else None
    if not is_gateway and name not in owner_choices(schema) and name != existing:
        msg = f"{name!r} is not the owner of a gateway."
        raise ZoneAssignError("owner_not_allowed", msg)
    new = copy.deepcopy(dict(schema))
    new[device_id][SZ_OWNER_TRAIT] = name
    if is_gateway and (set_root or not schema.get(SZ_OWNER_TRAIT)):
        _follow_owner(new, root_owner(schema), name)
        new[SZ_OWNER_TRAIT] = name
    return new


def _follow_owner(schema: dict[str, Any], old: str, name: str) -> None:
    """Give the devices of the previous owner the new owner, in place."""
    for key, entry in schema.items():
        if not (isinstance(key, str) and _DEVICE_ID.match(key)):
            continue
        if isinstance(entry, dict) and entry.get(SZ_OWNER_TRAIT) == old:
            entry[SZ_OWNER_TRAIT] = name


def rename_zone(
    schema: Mapping[str, Any],
    controller_id: str,
    index: Any,
    name: str,
) -> dict[str, Any]:
    """Return a copy of a schema with the ``_name`` of a zone set.

    A blank name removes the ``_name``, so the zone goes back to the
    name Home Assistant reads from the controller, as for a device.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param controller_id: The controller the zone belongs to.
    :type controller_id: str
    :param index: The zone number, such as ``"03"``.
    :type index: Any
    :param name: The new name of the zone; blank removes it.
    :type name: str
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When the zone number is invalid, the
        controller is not in the schema or it has no such zone.
    """
    idx = zone_index(index)
    if idx is None:
        raise ZoneAssignError("invalid_zone", f"{index!r} is not a zone.")
    system = schema.get(controller_id)
    if not isinstance(system, dict):
        msg = f"{controller_id} is not in the schema."
        raise ZoneAssignError("unknown_controller", msg)
    zones = system.get(SZ_ZONES)
    if not isinstance(zones, dict) or not isinstance(zones.get(idx), dict):
        msg = f"{controller_id} has no zone {idx}."
        raise ZoneAssignError("no_such_zone", msg)
    new = copy.deepcopy(dict(schema))
    zone = new[controller_id][SZ_ZONES][idx]
    if name.strip():
        zone[SZ_ZONE_NAME] = name.strip()
    else:
        zone.pop(SZ_ZONE_NAME, None)
    return new


def zone_of(
    schema: Mapping[str, Any],
    device_id: str,
) -> tuple[str, str] | None:
    """Return the controller and zone index a device is in, if any.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param device_id: The device to look for.
    :type device_id: str
    :returns: (controller id, zone index), or None if it is in no zone.
    :rtype: tuple[str, str] | None
    """
    for ctl_id, value in schema.items():
        zones = value.get(SZ_ZONES) if isinstance(value, dict) else None
        if not isinstance(zones, dict):
            continue
        for idx, zone in zones.items():
            if isinstance(zone, dict) and (
                zone.get(SZ_SENSOR) == device_id
                or device_id in (zone.get(SZ_ACTUATORS) or [])
            ):
                return str(ctl_id), str(idx)
    return None


def remove_from_zone(
    schema: Mapping[str, Any],
    device_id: str,
) -> dict[str, Any]:
    """Return a copy of a schema with a device taken out of its zone.

    The device goes to ``orphans_heat``, where ramses_cc puts a heating
    device it cannot place, so it stays known (with its ``_class``) and
    can be put in a zone again.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param device_id: The device to take out.
    :type device_id: str
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When the device is in no zone.
    """
    if zone_of(schema, device_id) is None:
        raise ZoneAssignError("not_in_zone", f"{device_id} is in no zone.")
    new = copy.deepcopy(dict(schema))
    remove_from_lists(new, device_id)
    orphans = new.get(SZ_ORPHANS_HEAT)
    new[SZ_ORPHANS_HEAT] = [
        *(orphans if isinstance(orphans, list) else []),
        device_id,
    ]
    # As the ramses_cc schema editor does: no zone in its comment.
    comments = new.get(SZ_DEVICE_COMMENTS)
    if isinstance(comments, dict) and isinstance(comments.get(device_id), str):
        comments[device_id] = re.sub(
            r"\s*\bzone [0-9A-Fa-f]{2}\.?", "", comments[device_id]
        ).strip()
    return new
