"""RAMSES RF UI - The ramses_cc heating systems as a tree.

Controller -> zones -> devices (sensor, actuators), plus the DHW and
the system's own devices (appliance control).  Devices in no system,
like HVAC fans and remotes, are listed apart, with the zone the
passive device scan saw them in, when it saw one.  The gateways (HGI)
are listed apart too, with how they are connected.

Only the structure and the entity ids of each node are returned: the
interface reads the live values (temperature, setpoint, heat demand,
battery, ...) from the states of those entities, so they update as
soon as Home Assistant does.

The structure comes from the system schema in the config entry
options only: a zone or sensor ramses_rf knows at runtime, but the
schema does not have, is not shown.  On request (``include_runtime``)
those "learned" zones and devices are added, each with ``learned`` set,
to show where the schema and the system disagree.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any, Final

from ramses_rf.const import SZ_ACTUATORS, SZ_SENSOR, SZ_ZONES
from ramses_rf.schemas import SZ_REMOTES, SZ_SENSORS

from .accept_gate import (
    CONTROLLER_PREFIXES,
    SZ_DISABLED,
    SZ_OWNER,
    SZ_SKIPPED,
    accepted_in_schema,
)
from .const import SZ_CLASS_TRAIT, SZ_MAIN_TCS
from .zone_assign import (
    FAN_TYPES,
    SZ_ORPHANS,
    is_fan,
    is_ventilation,
    zone_index,
)

SZ_SYSTEM: Final = "system"
SZ_APPLIANCE_CONTROL: Final = "appliance_control"
SZ_DHW_SYSTEM: Final = "stored_hotwater"
SZ_UFH_SYSTEM: Final = "underfloor_heating"
SZ_DHW_VALVE: Final = "hotwater_valve"
SZ_HTG_VALVE: Final = "heating_valve"
# Device type of a controller: one is a system, even with no zones yet.
CONTROLLER_TYPE: Final = "CTL"
GATEWAY_TYPE: Final = "HGI"
SZ_PREFERRED_TYPE: Final = "_preferred_type"
SZ_BOUND_TRAIT: Final = "_bound"
SZ_SCHEME_TRAIT: Final = "_scheme"
VENTILATION_SENSOR_TYPES: Final = frozenset({"CO2", "HUM"})
# The pool status of a gateway, as ramses_cc reports it.
POOL_STATUS_KEYS: Final = (
    "port_name",
    "connected",
    "availability",
    "send_ready",
    "pkts_received",
    "last_pkt_time",
)
_URL_LOGIN: Final = re.compile(r"://.*@", re.DOTALL)
# How a gateway is connected, by the start of its port.
_CONNECTIONS: Final = (
    (("mqtt",), "mqtt"),
    (("zigbee://",), "zigbee"),
    (("rfc2217://", "socket://", "tcp://"), "network"),
    (("/dev/", "COM"), "usb"),
)


def _entity_ids(node_id: str, entities: Mapping[str, Any]) -> list[str]:
    """Return the entity ids whose unique id belongs to a node.

    Unique ids are ``<node id>`` (climate, water heater) or
    ``<node id>-<key>`` (sensors and the like).
    """
    prefix = f"{node_id}-"
    return sorted(
        entity_id
        for unique_id, entity in entities.items()
        if (unique_id == node_id or unique_id.startswith(prefix))
        and (entity_id := getattr(entity, "entity_id", None))
    )


_Node = dict[str, Any]


def _without_login(port_name: Any) -> Any:
    """Return a gateway's port with the login of its URL masked.

    An MQTT port can be ``mqtt://user:password@host``, and every user of
    a dashboard gets the tree.  All up to the last ``@`` goes, so also a
    password that is not a valid part of a URL.
    """
    if not isinstance(port_name, str):
        return port_name
    return _URL_LOGIN.sub("://***@", port_name)


def _pool_node(status: Mapping[str, Any], with_port: bool) -> _Node:
    """Return what the interface shows of a gateway's pool status."""
    node = {key: status.get(key) for key in POOL_STATUS_KEYS}
    port_name = node.pop("port_name")
    if with_port:
        node["port_name"] = _without_login(port_name)
    return node


def _pool_by_gateway(
    pool_status: Iterable[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    """Return the pool status by gateway id.

    A gateway that can be reached in two ways is in the pool twice: the
    one that is connected and online counts, else the first, as for the
    status sensor of ramses_cc.
    """
    found: dict[str, Mapping[str, Any]] = {}
    online: set[str] = set()
    for status in pool_status:
        if not isinstance(status, Mapping) or not status.get("hgi_id"):
            continue
        gwy_id = str(status["hgi_id"])
        is_online = bool(
            status.get("connected") and status.get("availability") == "ONLINE"
        )
        if gwy_id not in found or (is_online and gwy_id not in online):
            found[gwy_id] = status
        if is_online:
            online.add(gwy_id)
    return found


def packet_counts(pool_status: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Return how many packets each gateway received, over all its links."""
    counts: dict[str, int] = {}
    for status in pool_status:
        if isinstance(status, Mapping) and status.get("hgi_id"):
            gwy_id = str(status["hgi_id"])
            counts[gwy_id] = counts.get(gwy_id, 0) + (status.get("pkts_received") or 0)
    return counts


def _connection(status: Mapping[str, Any] | None, preferred: Any) -> str | None:
    """Return how a gateway is connected: ``mqtt``, ``usb``, ...

    From the port it uses now, else the one preferred in the schema.
    """
    port_name = (status or {}).get("port_name")
    if isinstance(port_name, str):
        for starts, connection in _CONNECTIONS:
            if port_name.startswith(starts):
                return connection
    return preferred if isinstance(preferred, str) and preferred else None


def _is_system(value: Any) -> bool:
    """Return whether a schema value describes a heating system."""
    return isinstance(value, dict) and (
        SZ_ZONES in value or SZ_SYSTEM in value or SZ_DHW_SYSTEM in value
    )


def _runtime_zones(zones: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """Return the runtime zones by system id, then zone index."""
    found: dict[str, dict[str, Any]] = {}
    for zone in zones:
        sys_id = getattr(getattr(zone, "tcs", None), "id", None)
        index = getattr(zone, "index", None)
        if sys_id and index:
            found.setdefault(str(sys_id), {})[str(index)] = zone
    return found


_DEVICE_ID = re.compile(r"^\d\d:\d{6}$")


def _zone_name(zone_schema: Any) -> str | None:
    """Return the ``_name`` a zone or device has in the schema, if any."""
    name = zone_schema.get("_name") if isinstance(zone_schema, dict) else None
    return name if isinstance(name, str) and name else None


def is_faked(traits: Any) -> bool:
    """Return whether a schema entry is of a faked (virtual) device.

    :param traits: The schema entry of the device.
    :type traits: Any
    :returns: True when it has ``_faked: true``.
    :rtype: bool
    """
    return isinstance(traits, Mapping) and traits.get("_faked") is True


def _is_blocked_device(schema: Mapping[str, Any], dev_id: str) -> bool:
    """Return whether the schema explicitly blocks or discards a device."""
    entry = schema.get(dev_id)
    if not isinstance(entry, Mapping):
        return False
    if entry.get(SZ_DISABLED) is True or entry.get(SZ_SKIPPED) is True:
        return True
    owner, root = entry.get(SZ_OWNER), schema.get(SZ_OWNER)
    if isinstance(owner, str) and owner and isinstance(root, str) and root:
        return owner != root
    return False


def _zone_device_ids(zone: Any) -> tuple[str | None, list[str]]:
    """Return the sensor id and the actuator ids ramses_rf has."""
    sensor = getattr(getattr(zone, "sensor", None), "id", None)
    actuators = [
        str(dev_id)
        for dev in getattr(zone, "actuators", None) or []
        if (dev_id := getattr(dev, "id", None))
    ]
    return (str(sensor) if sensor else None, actuators)


def placements(schema: Mapping[str, Any]) -> dict[str, tuple[str, str | None]]:
    """Return where the schema has each device.

    In a heating system that is under its controller, in a ventilation
    system under its fan.

    :param schema: The system schema of the config entry options.
    :type schema: Mapping[str, Any]
    :returns: (controller or fan id, zone index) by device id.  The
        index is None for a device of the controller that is in no zone
        (the appliance control, the hot water, a UFH controller, an
        orphan), and for one of a fan.
    :rtype: dict[str, tuple[str, str | None]]
    """
    placed: dict[str, tuple[str, str | None]] = {}
    systems = [(str(k), v) for k, v in schema.items() if isinstance(v, dict)]
    for ctl_id, system in systems:
        for index, zone in (system.get(SZ_ZONES) or {}).items():
            zone = zone or {}
            for dev_id in (zone.get(SZ_SENSOR), *(zone.get(SZ_ACTUATORS) or [])):
                if dev_id:
                    placed.setdefault(dev_id, (ctl_id, str(index)))
    # After all the zones: a zone says more than only the controller.
    for ctl_id, system in systems:
        dhw = system.get(SZ_DHW_SYSTEM) or {}
        for dev_id in (
            (system.get(SZ_SYSTEM) or {}).get(SZ_APPLIANCE_CONTROL),
            *(dhw.get(key) for key in (SZ_SENSOR, SZ_DHW_VALVE, SZ_HTG_VALVE)),
            *(system.get(SZ_UFH_SYSTEM) or {}),
            *(system.get(SZ_ORPHANS) or []),
            # The lists of a fan.
            *(system.get(SZ_REMOTES) or []),
            *(system.get(SZ_SENSORS) or []),
        ):
            if dev_id:
                placed.setdefault(dev_id, (ctl_id, None))
    # The fan a remote or sensor is bound to.  On a FAN entry itself,
    # ``_bound`` names the preferred (often faked) REM or DIS that
    # ramses_rf uses to send commands to the fan — a fan is under nothing.
    for dev_id, traits in systems:
        fan_id = traits.get(SZ_BOUND_TRAIT)
        if isinstance(fan_id, str) and _DEVICE_ID.match(fan_id):
            if not is_fan(traits):
                placed.setdefault(dev_id, (fan_id, None))
    return placed


def build_system_tree(
    schema: Mapping[str, Any],
    devices: Iterable[Any],
    entities: Mapping[str, Any],
    weak_signal: Mapping[str, str] | None = None,
    *,
    active_hgi: str | None = None,
    pool_status: Iterable[Mapping[str, Any]] = (),
    zone_hints: Mapping[str, tuple[str, str]] | None = None,
    include_runtime: bool = False,
    runtime_zones: Iterable[Any] = (),
    with_port: bool = False,
    feeds: Mapping[str, Mapping[str, Any]] | None = None,
    were_faked: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return the heating systems and the other devices as a tree.

    :param schema: The system schema of the config entry options.
    :type schema: Mapping[str, Any]
    :param devices: The ramses_rf devices known at runtime.
    :type devices: Iterable[Any]
    :param entities: The integration's entities, by unique id.
    :type entities: Mapping[str, Any]
    :param weak_signal: The active weak-signal warnings, by device id.
    :type weak_signal: Mapping[str, str] | None
    :param active_hgi: The gateway ramses_cc sends through.
    :type active_hgi: str | None
    :param pool_status: The per-gateway status of the gateway pool.
    :type pool_status: Iterable[Mapping[str, Any]]
    :param zone_hints: The (controller, zone index) the passive device
        scan saw devices in, by device id.
    :type zone_hints: Mapping[str, tuple[str, str]] | None
    :param include_runtime: Also show the zones and zone devices
        ramses_rf knows, but the schema does not have, as ``learned``.
    :type include_runtime: bool
    :param runtime_zones: The ramses_rf zones known at runtime; only
        used with ``include_runtime``.
    :type runtime_zones: Iterable[Any]
    :param with_port: Also give the port or address of each gateway,
        without its login.
    :type with_port: bool
    :param feeds: What each faked sensor sends, by device id (see
        ``faking.py``).
    :type feeds: Mapping[str, Mapping[str, Any]] | None
    :param were_faked: The zone id of each faked sensor that is no longer
        one in the schema, by device id.
    :type were_faked: Mapping[str, str] | None
    :returns: ``systems``, ``ventilation``, ``gateways`` and
        ``other_devices``, each a list of nodes.
    :rtype: dict[str, Any]
    """
    runtime_ids: set[str] = set()
    device_types: dict[str, str | None] = {}
    for dev in devices:
        if dev_id := getattr(dev, "id", None):
            runtime_ids.add(str(dev_id))
            device_types[dev_id] = getattr(dev, "_SLUG", None)
    # The schema's _class fills in what the runtime does not know.
    for dev_id, traits in schema.items():
        if isinstance(traits, dict) and traits.get(SZ_CLASS_TRAIT):
            if device_types.get(dev_id) is None:
                device_types[dev_id] = str(traits[SZ_CLASS_TRAIT])

    placed: set[str] = set()

    def device_node(dev_id: str, role: str, learned: bool = False) -> _Node:
        """Return the node of a device, and mark it as placed."""
        placed.add(dev_id)
        return {
            "id": dev_id,
            "type": device_types.get(dev_id),
            "role": role,
            "entities": _entity_ids(dev_id, entities),
            "weak_signal": (weak_signal or {}).get(dev_id),
            "learned": learned,
            "schema_name": _zone_name(schema.get(dev_id)),
            "faked": is_faked(schema.get(dev_id)),
            "feed": (feeds or {}).get(dev_id),
            "was_faked": (were_faked or {}).get(dev_id),
        }

    runtime = _runtime_zones(runtime_zones) if include_runtime else {}

    # Every controller is a system, with or without zones.
    controller_ids = {
        dev_id
        for dev_id, dev_type in device_types.items()
        if dev_type == CONTROLLER_TYPE
    }
    if isinstance(main_tcs := schema.get(SZ_MAIN_TCS), str) and main_tcs:
        controller_ids.add(main_tcs)
    schema_ids = {k for k, v in schema.items() if _is_system(v)}
    system_ids = sorted(schema_ids | controller_ids | set(runtime))

    systems: list[dict[str, Any]] = []
    for sys_id in system_ids:
        sys_schema = schema.get(sys_id)
        if not isinstance(sys_schema, dict):
            sys_schema = {}
        zone_schema = sys_schema.get(SZ_ZONES) or {}
        indexes = sorted(set(zone_schema) | set(runtime.get(sys_id, {})))

        zone_nodes: list[dict[str, Any]] = []
        for index in indexes:
            zone_id = f"{sys_id}_{index}"
            zs = zone_schema.get(index) or {}
            members: list[dict[str, Any]] = []
            sensor_id = zs.get(SZ_SENSOR)
            if sensor_id:
                members.append(device_node(sensor_id, "sensor"))
            for actuator_id in zs.get(SZ_ACTUATORS) or []:
                if actuator_id != sensor_id:
                    members.append(device_node(actuator_id, "actuator"))
            # What ramses_rf has in the zone, and the schema does not.
            run_sensor, run_actuators = _zone_device_ids(
                runtime.get(sys_id, {}).get(index)
            )
            if run_sensor and not sensor_id:
                members.append(device_node(run_sensor, "sensor", True))
            for actuator_id in run_actuators:
                if actuator_id not in placed:
                    members.append(device_node(actuator_id, "actuator", True))
            zone_nodes.append(
                {
                    "id": zone_id,
                    "index": index,
                    "name": _zone_name(zs),
                    "entities": _entity_ids(zone_id, entities),
                    "devices": members,
                    "learned": index not in zone_schema,
                }
            )

        system_devices: list[dict[str, Any]] = []
        app_id = (sys_schema.get(SZ_SYSTEM) or {}).get(SZ_APPLIANCE_CONTROL)
        if app_id:
            system_devices.append(device_node(app_id, "appliance_control"))

        dhw: dict[str, Any] | None = None
        dhw_schema = sys_schema.get(SZ_DHW_SYSTEM)
        dhw_id = f"{sys_id}_HW"
        if isinstance(dhw_schema, dict) or _entity_ids(dhw_id, entities):
            dhw_schema = dhw_schema if isinstance(dhw_schema, dict) else {}
            dhw = {
                "id": dhw_id,
                "entities": _entity_ids(dhw_id, entities),
                "devices": [
                    device_node(dhw_schema[key], role)
                    for key, role in (
                        (SZ_SENSOR, "sensor"),
                        (SZ_DHW_VALVE, "hotwater_valve"),
                        (SZ_HTG_VALVE, "heating_valve"),
                    )
                    if dhw_schema.get(key)
                ],
            }

        placed.add(sys_id)
        is_main = sys_id == schema.get(SZ_MAIN_TCS)
        systems.append(
            {
                "id": sys_id,
                "learned": sys_id not in schema_ids | controller_ids,
                "main": is_main,
                # Whether devices can be put in its zones. The main one
                # counts without an owner (a schema written by hand).
                "accepted": accepted_in_schema(schema, sys_id)
                or (is_main and bool(sys_schema)),
                "type": device_types.get(sys_id) or "CTL",
                "schema_name": _zone_name(sys_schema),
                "entities": _entity_ids(sys_id, entities),
                "zones": zone_nodes,
                "dhw": dhw,
                "devices": system_devices,
            }
        )

    pool = _pool_by_gateway(pool_status)
    gateway_ids = sorted(
        {
            dev_id
            for dev_id, dev_type in device_types.items()
            if dev_type == GATEWAY_TYPE or dev_id.startswith("18:")
        }
        | set(pool)
        | ({active_hgi} if active_hgi else set())
    )
    gateways = []
    for gwy_id in gateway_ids:
        traits = schema.get(gwy_id)
        traits = traits if isinstance(traits, dict) else {}
        status = pool.get(gwy_id)
        gateways.append(
            {
                "id": gwy_id,
                "type": GATEWAY_TYPE,
                "schema_name": _zone_name(traits),
                "entities": _entity_ids(gwy_id, entities),
                "active": gwy_id == active_hgi,
                "transport": _connection(status, traits.get(SZ_PREFERRED_TYPE)),
                "pool": _pool_node(status, with_port) if status else None,
            }
        )

    zone_ids = {(s["id"], z["index"]) for s in systems for z in s["zones"]}

    fan_ids = sorted(
        {
            dev_id
            for dev_id, entry in schema.items()
            if isinstance(dev_id, str)
            and _DEVICE_ID.match(dev_id)
            and is_fan(entry)
            and not _is_blocked_device(schema, dev_id)
        }
        | {
            dev_id
            for dev_id, dev_type in device_types.items()
            if str(dev_type or "").upper() in FAN_TYPES
            and not _is_blocked_device(schema, dev_id)
        }
        - placed
        - set(gateway_ids)
    )
    ventilation: list[dict[str, Any]] = []
    for fan_id in fan_ids:
        fan_entry = schema.get(fan_id)
        fan_schema = fan_entry if isinstance(fan_entry, dict) else {}
        raw_bound = fan_schema.get(SZ_BOUND_TRAIT)
        bound_remote = (
            raw_bound
            if isinstance(raw_bound, str) and _DEVICE_ID.match(raw_bound)
            else None
        )
        raw_scheme = fan_schema.get(SZ_SCHEME_TRAIT)
        scheme = raw_scheme if isinstance(raw_scheme, str) and raw_scheme else None

        remote_ids: list[str] = []
        sensor_ids: list[str] = []
        for rem_id in fan_schema.get(SZ_REMOTES) or []:
            if (
                isinstance(rem_id, str)
                and rem_id not in placed
                and rem_id not in remote_ids
                and not _is_blocked_device(schema, rem_id)
            ):
                remote_ids.append(rem_id)
        for sen_id in fan_schema.get(SZ_SENSORS) or []:
            if (
                isinstance(sen_id, str)
                and sen_id not in placed
                and sen_id not in remote_ids
                and sen_id not in sensor_ids
                and not _is_blocked_device(schema, sen_id)
            ):
                sensor_ids.append(sen_id)
        for child_id, child_entry in schema.items():
            if (
                not isinstance(child_id, str)
                or not _DEVICE_ID.match(child_id)
                or not isinstance(child_entry, dict)
                or is_fan(child_entry)
                or child_entry.get(SZ_BOUND_TRAIT) != fan_id
                or child_id in placed
                or child_id in remote_ids
                or child_id in sensor_ids
                or _is_blocked_device(schema, child_id)
            ):
                continue
            child_type = str(device_types.get(child_id) or "").upper()
            if child_type in VENTILATION_SENSOR_TYPES:
                sensor_ids.append(child_id)
            else:
                remote_ids.append(child_id)

        remotes = [
            {
                **device_node(rem_id, "remote"),
                "bound_command": rem_id == bound_remote,
            }
            for rem_id in remote_ids
        ]
        sensors = [device_node(sen_id, "sensor") for sen_id in sensor_ids]
        placed.add(fan_id)
        is_accepted = accepted_in_schema(schema, fan_id) or (
            SZ_OWNER not in fan_schema and bool(fan_schema)
        )
        ventilation.append(
            {
                "id": fan_id,
                "learned": fan_id not in schema,
                "accepted": is_accepted,
                "type": device_types.get(fan_id) or "FAN",
                "scheme": scheme,
                "bound_remote": bound_remote,
                "schema_name": _zone_name(fan_schema),
                "faked": is_faked(fan_schema),
                "weak_signal": (weak_signal or {}).get(fan_id),
                "entities": _entity_ids(fan_id, entities),
                "remotes": remotes,
                "sensors": sensors,
                "areas": [],
                "control": None,
            }
        )

    def other_node(dev_id: str) -> dict[str, Any]:
        """Return the node of a device in no system, with its hint."""
        node = device_node(dev_id, "other")
        hint = (zone_hints or {}).get(dev_id)
        node["suggested_zone"] = (
            {"controller": hint[0], "index": hint[1]}
            if hint and hint in zone_ids
            else None
        )
        node["ventilation"] = is_ventilation(schema, dev_id, device_types.get(dev_id))
        return node

    other_ids = sorted(
        dev_id
        for dev_id in device_types
        if dev_id not in placed
        and dev_id not in gateway_ids
        and (dev_id in runtime_ids or not _is_blocked_device(schema, dev_id))
    )
    return {
        "systems": systems,
        "ventilation": ventilation,
        "gateways": gateways,
        "other_devices": [other_node(i) for i in other_ids],
        "device_names": {
            dev_id: name
            for dev_id, entry in schema.items()
            if (name := _zone_name(entry)) and _DEVICE_ID.match(dev_id)
        },
    }


def scan_zone_hints(
    devices: Iterable[Mapping[str, Any]],
) -> dict[str, tuple[str, str]]:
    """Return the zone the passive device scan saw each device in.

    Only devices the scan saw bound to a controller, in a zone.  Not the
    controllers: for one, the scan has a device it controls in
    ``bound_to``, not a parent, and a controller is never in a zone.

    :param devices: The scan entries (``device_id``, ``scan_bound_to``,
        ``scan_zone_index``, ``bound_to``, ``zone_index``), as ramses_cc
        serializes them.
    :type devices: Iterable[Mapping[str, Any]]
    :returns: (controller id, zone index) by device id.
    :rtype: dict[str, tuple[str, str]]
    """
    hints: dict[str, tuple[str, str]] = {}
    for dev in devices:
        dev_id = str(dev.get("device_id") or "")
        if dev_id.startswith(CONTROLLER_PREFIXES):
            continue
        # Prefer the sticky scan metadata — the last-known inference,
        # kept across restarts — over the raw scan-engine fields, which
        # are null whenever the engine holds no current evidence.  The
        # pair is kept coherent: a half-present sticky pair falls back
        # to the raw pair as a whole.
        ctl = dev.get("scan_bound_to")
        idx = zone_index(dev.get("scan_zone_index"))
        if not (ctl and idx):
            ctl, idx = dev.get("bound_to"), zone_index(dev.get("zone_index"))
        if dev_id and ctl and idx:
            hints[dev_id] = (str(ctl), idx)
    return hints
