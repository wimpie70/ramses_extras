"""RAMSES RF UI - Faked room and hot water sensors.

A faked sensor is a virtual device: ramses_rf sends the temperature of a
Home Assistant sensor to the controller as if a real thermostat (or hot
water sensor) did.  ramses_cc does all of that.  This only

- writes a new one in the system schema (``_class`` and ``_faked``), as
  ramses_cc has an action to create a faked remote, but not a sensor;
- binds it with the ramses_cc action ``bind_device``, and then puts it in
  the zone the controller answered for, or under its hot water;
- repeats the temperature of a Home Assistant sensor with the ramses_cc
  actions ``put_room_temp`` and ``put_dhw_temp``.

Which Home Assistant sensor each one takes its temperature from is saved
in Home Assistant's storage
(``.storage/ramses_extras_ramses_rf_ui_faked``).  So are the type, name
and zone of each: a controller keeps a sensor that was bound when the
schema is cleared, so :func:`restore_sensor` can put it back as it was,
once the controller reports it.  When its zone is back for
``MISSING_AFTER`` but nothing reported the sensor, the panel asks to power
cycle the controller.  One that nothing reports for ``LOST_AFTER`` is lost.
"""

from __future__ import annotations

import copy
import logging
import math
import random
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfTemperature
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter
from ramses_rf.const import SZ_SENSOR, SZ_ZONES

from ...framework.helpers import ramses_cc_api
from .accept_gate import SZ_DISABLED, SZ_OWNER, SZ_SKIPPED, root_owner
from .cc import (
    CC_DOMAIN,
    CcCoordinator,
    devices_left,
    loaded_coordinator,
    scan_entries,
)
from .const import SZ_CLASS_TRAIT, SZ_DEVICE_COMMENTS
from .health import CONF_SCHEMA
from .system_tree import SZ_DHW_SYSTEM, is_faked
from .zone_assign import (
    ROLE_SENSOR,
    SZ_ORPHANS_HEAT,
    SZ_ZONE_NAME,
    ZONE_DEVICE_TYPES,
    ZoneAssignError,
    assign_to_zone,
    remove_from_lists,
    zone_of,
    zone_role,
)

_LOGGER = logging.getLogger(__name__)

STORE_KEY: Final = "ramses_extras_ramses_rf_ui_faked"
STORE_VERSION: Final = 1
DATA_KEY: Final = "ramses_extras_ramses_rf_ui_faked_feed"
SZ_SOURCES: Final = "sources"
SZ_SENSORS: Final = "sensors"
SZ_TYPE: Final = "type"
SZ_NAME: Final = "name"
SZ_ZONE: Final = "zone"
SZ_FAKED: Final = "_faked"
# Of a remembered sensor: since when it is in no list, and when the user
# forgot it.  Neither is there for one that is in the schema.
SZ_GONE: Final = "gone"
SZ_FORGOTTEN: Final = "forgotten"
# When the user power cycled its controller, to have it reported.
SZ_CYCLED: Final = "cycled"
# How many packets the scan counted that were sent to it, and since when
# there are more.  Only while it is in no list.
SZ_CALLS: Final = "calls"
SZ_CALLED: Final = "called"

ACTION_BIND: Final = "bind_device"
CODE_BIND: Final = "1FC9"
# What follows the controller in the id of its hot water.
DHW_INDEX: Final = "HW"

KIND_ROOM: Final = "room"
KIND_DHW: Final = "dhw"

# How often to look at the Home Assistant sensors: also the shortest time
# between two values sent by the same faked sensor.
FEED_CHECK: Final = timedelta(minutes=1)
# An unchanged temperature is repeated this often, as a real sensor does:
# without it the controller takes the sensor for lost.
FEED_REPEAT: Final = timedelta(minutes=15)
# A smaller change waits for the repeat.
FEED_CHANGE: Final = 0.1

# Its zone is there this long without it: ask to power cycle the controller.
# ramses_rf asks the controllers for their sensors 2 minutes after a start,
# and not every controller answers.
MISSING_AFTER: Final = timedelta(minutes=5)

# Not reported for this long: lost.
LOST_AFTER: Final = timedelta(days=30)
# How long one that the user forgot is kept, for when it is reported again.
KEEP_FORGOTTEN: Final = timedelta(days=30)
# A controller that sends something to it all the time: noted this often.
CALLED_AGAIN: Final = timedelta(hours=1)
# Gone for less is not gone: ramses_cc starts with an empty list.
RESTART: Final = timedelta(hours=1)

_DEVICE_ID: Final = re.compile(r"\b\d\d:\d{6}\b")


@dataclass(frozen=True)
class FakedKind:
    """What ramses_cc needs for a kind of faked sensor.

    :param types: The device types a new one can be: the ``_class``, with
        what its id starts with and a name for the panel.  The first is
        the one the ramses_cc wiki recommends.
    :param offer: The codes it offers the controllers when binding: those
        of a real thermostat (DTS92, T87RF) or hot water sensor (CS92).
    :param confirm: The code it confirms the controller's answer with, as
        they do.  Without one ramses_rf confirms with a single byte.
    :param action: The ramses_cc action that sends its temperature.
    :param lowest: The lowest temperature that action accepts.
    :param highest: The highest temperature that action accepts.
    """

    types: Mapping[str, tuple[str, str]]
    offer: tuple[str, ...]
    confirm: str
    action: str
    lowest: float
    highest: float


KINDS: Final[dict[str, FakedKind]] = {
    KIND_ROOM: FakedKind(
        {
            dev_type: (prefix, ZONE_DEVICE_TYPES[dev_type][1])
            for dev_type, prefix in (
                ("THM", "03"),
                ("DTS", "12"),
                ("DT2", "22"),
                ("RND", "34"),
            )
        },
        ("2309", "30C9", "0008"),
        "2309",
        "put_room_temp",
        -20,
        60,
    ),
    KIND_DHW: FakedKind(
        {"DHW": ("07", "Hot water sensor")},
        ("1260",),
        "1260",
        "put_dhw_temp",
        0,
        99,
    ),
}
# What the id of each device type starts with.
TYPE_PREFIXES: Final[dict[str, str]] = {
    dev_type: prefix
    for kind in KINDS.values()
    for dev_type, (prefix, _) in kind.types.items()
}


def sensor_kind(schema: Mapping[str, Any], dev_id: str) -> str | None:
    """Return which kind of faked temperature sensor a device is.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param dev_id: The device to look up.
    :type dev_id: str
    :returns: A key of ``KINDS``; None for a device that is not faked, or
        is another kind of device (a remote, a CO2 sensor).
    :rtype: str | None
    """
    traits = schema.get(dev_id)
    if not is_faked(traits) or not isinstance(traits, Mapping):
        return None
    return _kind_of_type(_device_type(traits))


def _device_type(traits: Mapping[str, Any]) -> str:
    """Return the device type (``_class``) in a schema entry."""
    return str(traits.get(SZ_CLASS_TRAIT) or "").upper()


def _kind_of_type(device_type: str) -> str | None:
    """Return the kind of temperature sensor a device type is, if any."""
    if device_type in KINDS[KIND_DHW].types:
        return KIND_DHW
    return KIND_ROOM if zone_role(device_type) == ROLE_SENSOR else None


def placed_in(schema: Mapping[str, Any], dev_id: str) -> str | None:
    """Return the zone or hot water the schema has a sensor in.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param dev_id: The device to look for.
    :type dev_id: str
    :returns: ``<controller>_<zone index>`` or ``<controller>_HW``; None
        when it is in neither.
    :rtype: str | None
    """
    if (zone := zone_of(schema, dev_id)) is not None:
        return f"{zone[0]}_{zone[1]}"
    for ctl_id, system in schema.items():
        dhw = system.get(SZ_DHW_SYSTEM) if isinstance(system, Mapping) else None
        if isinstance(dhw, Mapping) and dhw.get(SZ_SENSOR) == dev_id:
            return f"{ctl_id}_{DHW_INDEX}"
    return None


def new_device_id(
    device_type: str, schema: Mapping[str, Any], known: Iterable[str]
) -> str:
    """Return a device id for a new faked sensor that nothing else has.

    A random one: neighbours with a faked sensor each should not have the
    same id.

    :param device_type: A key of ``TYPE_PREFIXES``.
    :type device_type: str
    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param known: The ids of the devices ramses_cc has seen.
    :type known: Iterable[str]
    :returns: The device id.
    :rtype: str
    """
    taken = {*known, *_DEVICE_ID.findall(str(schema))}
    while True:
        # The range the ramses_cc wiki advises for faked devices.
        dev_id = f"{TYPE_PREFIXES[device_type]}:{random.randint(2000, 256999):06d}"
        if dev_id not in taken:
            return dev_id


def add_sensor(
    schema: Mapping[str, Any], dev_id: str, device_type: str, name: str = ""
) -> dict[str, Any]:
    """Return a copy of a schema with a new faked sensor, in no zone yet.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param dev_id: The id of the new device.
    :type dev_id: str
    :param device_type: A key of ``TYPE_PREFIXES``, saved as its ``_class``.
    :type device_type: str
    :param name: Its name (``_name``); blank for none.
    :type name: str
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    """
    new = copy.deepcopy(dict(schema))
    traits: dict[str, Any] = {
        SZ_CLASS_TRAIT: device_type,
        SZ_FAKED: True,
        # Without one it would have to be accepted, as a device heard is.
        SZ_OWNER: root_owner(schema),
    }
    if name.strip():
        traits[SZ_ZONE_NAME] = name.strip()
    new[dev_id] = traits
    orphans = new.get(SZ_ORPHANS_HEAT)
    new[SZ_ORPHANS_HEAT] = [*(orphans if isinstance(orphans, list) else []), dev_id]
    return new


def restore_sensor(
    schema: Mapping[str, Any], dev_id: str, was: Mapping[str, str], zone_id: str
) -> dict[str, Any]:
    """Return a copy of a schema with a faked sensor that was in it before.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param dev_id: The sensor: it can be there, but not as a faked one.
    :type dev_id: str
    :param was: Its ``type`` and ``name``; the name is not used when it
        has one now.
    :type was: Mapping[str, str]
    :param zone_id: Where to put it, see :func:`place_sensor`.
    :type zone_id: str
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When it cannot go there.
    """
    old = schema.get(dev_id)
    traits = {
        **(old if isinstance(old, dict) else {}),
        SZ_CLASS_TRAIT: was[SZ_TYPE],
        SZ_FAKED: True,
        SZ_OWNER: root_owner(schema),
    }
    # Nothing is sent for a device that is switched off.
    traits.pop(SZ_DISABLED, None)
    traits.pop(SZ_SKIPPED, None)
    if was[SZ_NAME] and not traits.get(SZ_ZONE_NAME):
        traits[SZ_ZONE_NAME] = was[SZ_NAME]
    return place_sensor({**schema, dev_id: traits}, dev_id, zone_id)


def place_sensor(
    schema: Mapping[str, Any], dev_id: str, zone_id: str
) -> dict[str, Any]:
    """Return a copy of a schema with a faked sensor where it was bound.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param dev_id: The faked sensor.
    :type dev_id: str
    :param zone_id: ``<controller>_<zone index>``, or ``<controller>_HW``
        for its hot water.
    :type zone_id: str
    :returns: The new schema; the given one is not changed.
    :rtype: dict[str, Any]
    :raises ZoneAssignError: When it is not a faked sensor, or cannot go
        there: for one, when another sensor is there.
    """
    kind = sensor_kind(schema, dev_id)
    if kind is None:
        msg = f"{dev_id} is not a faked room or hot water sensor."
        raise ZoneAssignError("not_faked", msg)
    ctl_id, _, index = zone_id.rpartition("_")
    if not isinstance(system := schema.get(ctl_id), dict):
        raise ZoneAssignError("unknown_controller", f"Unknown controller {ctl_id}.")
    if (kind == KIND_DHW) != (index == DHW_INDEX):
        msg = "A room sensor goes in a zone, a hot water sensor under the hot water."
        raise ZoneAssignError("invalid_zone", msg)
    if kind == KIND_ROOM:
        device_class = schema[dev_id].get(SZ_CLASS_TRAIT)
        return assign_to_zone(schema, dev_id, device_class, ctl_id, index)

    current = (system.get(SZ_DHW_SYSTEM) or {}).get(SZ_SENSOR)
    if current not in (None, dev_id):
        msg = f"The hot water already has a sensor, {current}."
        raise ZoneAssignError("sensor_taken", msg)
    new = copy.deepcopy(dict(schema))
    remove_from_lists(new, dev_id)
    for other in new.values():
        dhw = other.get(SZ_DHW_SYSTEM) if isinstance(other, dict) else None
        if isinstance(dhw, dict) and dhw.get(SZ_SENSOR) == dev_id:
            del dhw[SZ_SENSOR]
    new[ctl_id][SZ_DHW_SYSTEM] = {
        **(new[ctl_id].get(SZ_DHW_SYSTEM) or {}),
        SZ_SENSOR: dev_id,
    }
    return new


def has_zone(schema: Mapping[str, Any], zone_id: str) -> bool:
    """Return whether a schema has a zone, or the hot water of a controller.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param zone_id: ``<controller>_<zone index>``, or ``<controller>_HW``
        for its hot water.
    :type zone_id: str
    :returns: Whether it is there.
    :rtype: bool
    """
    ctl_id, _, index = zone_id.rpartition("_")
    system = schema.get(ctl_id)
    if not isinstance(system, Mapping):
        return False
    if index == DHW_INDEX:
        return SZ_DHW_SYSTEM in system
    return index in (system.get(SZ_ZONES) or {})


class BindError(RuntimeError):
    """The faked sensor was not bound; the text says why."""


async def async_bind(
    hass: HomeAssistant,
    coordinator: CcCoordinator,
    kind: str,
    dev_id: str,
    context: Any,
) -> str:
    """Bind a faked sensor to a controller that is in binding mode.

    The request is not for one controller: the one in binding mode
    answers it, for the zone it is binding.  ramses_cc waits for that
    answer and raises when there is none, but does not tell whose it was,
    so that is read from the packet.

    That the controller accepts the confirmation it gets last cannot be
    known here: only the controller shows that.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param coordinator: The coordinator of the loaded ramses_cc entry.
    :type coordinator: CcCoordinator
    :param kind: A key of ``KINDS``.
    :type kind: str
    :param dev_id: The faked sensor.
    :type dev_id: str
    :param context: The Home Assistant context of the user who asked.
    :type context: Any
    :returns: The place in the answer: ``<controller>_<zone index>``, or
        ``<controller>_HW`` for its hot water.
    :rtype: str
    :raises BindError: When it is not known who answered.
    """
    answers: list[str] = []

    @callback
    def on_packet(packet: Any) -> None:
        if (
            packet.code == CODE_BIND
            and packet.verb.strip() == "W"
            and packet.addr2 == dev_id
        ):
            index = DHW_INDEX if kind == KIND_DHW else packet.raw_payload[:2]
            answers.append(f"{packet.addr1}_{index}")

    stop = ramses_cc_api.add_msg_handler(coordinator, on_packet)
    try:
        await hass.services.async_call(
            CC_DOMAIN,
            ACTION_BIND,
            {
                "device_id": dev_id,
                "offer": dict.fromkeys(KINDS[kind].offer, "00"),
                "confirm": {KINDS[kind].confirm: "00"},
            },
            blocking=True,
            context=context,
        )
    finally:
        if stop:
            stop()
    if not answers:
        raise BindError("It is not known which controller answered. Bind it again.")
    # ramses_rf goes on with the first one too.
    return answers[0]


class SourceError(ValueError):
    """The Home Assistant sensor has no usable temperature now."""


def read_source(hass: HomeAssistant, entity_id: str) -> float:
    """Return the temperature of a Home Assistant sensor, in °C.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param entity_id: The sensor.
    :type entity_id: str
    :returns: Its temperature, in steps of 0.01 °C as RAMSES RF has them.
    :rtype: float
    :raises SourceError: When it has none; the text says why.
    """
    if (state := hass.states.get(entity_id)) is None:
        raise SourceError(f"{entity_id} does not exist.")
    try:
        value = float(state.state)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise SourceError(f"{entity_id} is {state.state}.")
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if unit not in TemperatureConverter.VALID_UNITS:
        raise SourceError(f"{entity_id} is not a temperature.")
    celsius: float = TemperatureConverter.convert(
        value, unit, UnitOfTemperature.CELSIUS
    )
    return round(celsius, 2)


def _time(known: Mapping[str, str], key: str) -> datetime | None:
    """Return a time that is remembered of a faked sensor, if any."""
    parsed: datetime | None = dt_util.parse_datetime(known.get(key, ""))
    return parsed


def _note_call(known: dict[str, str], count: int | None, now: datetime) -> None:
    """Note in what is remembered of a sensor whether it was addressed.

    Its controller still has a sensor that it sends something to.  The
    scan only counts such a packet: its ``last_seen`` is of what a device
    sent itself, and nothing sends for this one.

    :param known: What is remembered of the sensor.
    :type known: dict[str, str]
    :param count: The packets sent to it, of the scan; None without any.
    :type count: int | None
    :param now: The time of this check.
    :type now: datetime
    :rtype: None
    """
    before = known.get(SZ_CALLS)
    if count is None:
        known.pop(SZ_CALLS, None)
        known.pop(SZ_CALLED, None)
    elif before is None or count < int(before):
        # The first count, or the scan started again: nothing to compare.
        known[SZ_CALLS] = str(count)
    elif count > int(before):
        called = _time(known, SZ_CALLED)
        if called is None or now - called >= CALLED_AGAIN:
            known[SZ_CALLS] = str(count)
            known[SZ_CALLED] = now.isoformat()


def _is_heard(last: datetime | None, *after: datetime | None) -> bool:
    """Return whether a device was heard after it was gone and forgotten."""
    return last is not None and after[0] is not None and last > max(filter(None, after))


class FakedSensorFeed:
    """Sends Home Assistant temperatures as the faked sensors do."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the feed; it has no sources until started.

        :param hass: Home Assistant instance.
        :type hass: HomeAssistant
        :rtype: None
        """
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
        # Faked sensor -> the Home Assistant sensor it repeats.
        self.sources: dict[str, str] = {}
        # Faked sensor -> its type, name and the zone it was last in, also
        # once the schema that had them is cleared.
        self.sensors: dict[str, dict[str, str]] = {}
        # Faked sensor -> the last temperature sent, and when.
        self._sent: dict[str, tuple[float, datetime]] = {}
        # Faked sensor -> why nothing is sent now.
        self._problems: dict[str, str] = {}
        # Since when a zone is there without the faked sensor it had.
        self._missing: dict[str, datetime] = {}
        self._busy = False
        self._unsub: CALLBACK_TYPE | None = None

    async def async_start(self) -> None:
        """Load the sources and start sending.

        :rtype: None
        """
        data = await self._store.async_load() or {}
        sources = data.get(SZ_SOURCES)
        if isinstance(sources, dict):
            self.sources = {str(d): str(e) for d, e in sources.items() if e}
        sensors = data.get(SZ_SENSORS)
        if isinstance(sensors, dict):
            self.sensors = {
                str(dev_id): {
                    **{
                        key: str(known.get(key) or "")
                        for key in (SZ_TYPE, SZ_NAME, SZ_ZONE)
                    },
                    **{
                        key: str(known[key])
                        for key in (
                            SZ_GONE,
                            SZ_FORGOTTEN,
                            SZ_CYCLED,
                            SZ_CALLS,
                            SZ_CALLED,
                        )
                        if known.get(key)
                    },
                }
                for dev_id, known in sensors.items()
                if isinstance(known, dict) and known.get(SZ_TYPE)
            }
        self._hass.data[DATA_KEY] = self
        self._unsub = async_track_time_interval(
            self._hass, self.async_check, FEED_CHECK
        )

    def async_stop(self) -> None:
        """Stop sending.

        :rtype: None
        """
        # Must return None: HA schedules a truthy result as a task.
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        self._hass.data.pop(DATA_KEY, None)

    async def async_set_source(self, dev_id: str, entity_id: str | None) -> None:
        """Save where a faked sensor takes its temperature from.

        The new temperature is sent at once, when the sensor is in a zone
        or under the hot water.

        :param dev_id: The faked sensor.
        :type dev_id: str
        :param entity_id: The Home Assistant sensor; None for none.
        :type entity_id: str | None
        :rtype: None
        """
        self._sent.pop(dev_id, None)
        self._problems.pop(dev_id, None)
        if entity_id:
            self.sources[dev_id] = entity_id
        else:
            self.sources.pop(dev_id, None)
        await self._async_save()
        await self.async_check()

    async def async_forget(self, dev_id: str) -> None:
        """Do not offer to restore a faked sensor any more.

        It is kept for ``KEEP_FORGOTTEN``: when it is reported again after
        it was gone, it is offered again.

        :param dev_id: The faked sensor.
        :type dev_id: str
        :rtype: None
        """
        for known in (self._sent, self._problems):
            known.pop(dev_id, None)
        if dev_id in self.sensors:
            now = dt_util.utcnow().isoformat()
            self.sensors[dev_id] = {**self.sensors[dev_id], SZ_FORGOTTEN: now}
        await self._async_save()

    async def async_power_cycled(
        self, schema: Mapping[str, Any], controller_id: str
    ) -> None:
        """Do not ask to power cycle a controller any more: it was done.

        Until a sensor that is missing now was reported, and is gone again.

        :param schema: The ramses_cc system schema.
        :type schema: Mapping[str, Any]
        :param controller_id: The controller.
        :type controller_id: str
        :rtype: None
        """
        now = dt_util.utcnow().isoformat()
        for was in self.restorable(schema):
            if was["missing"] and was[SZ_ZONE].startswith(f"{controller_id}_"):
                dev_id = was["id"]
                self.sensors[dev_id] = {**self.sensors[dev_id], SZ_CYCLED: now}
        await self._async_save()

    async def _async_save(self) -> None:
        """Save what must outlive a restart and a cleared schema."""
        await self._store.async_save(
            {
                SZ_SOURCES: dict(sorted(self.sources.items())),
                SZ_SENSORS: dict(sorted(self.sensors.items())),
            }
        )

    async def _async_remember(self, schema: Mapping[str, Any]) -> None:
        """Remember what the faked sensors in a schema are.

        One that is no longer there, or no longer faked there, is kept.
        So is the zone of one that is in no zone now.
        """
        now = dt_util.utcnow()
        listed, heard, calls = self._reports(schema)
        kept = {}
        for dev_id, known in self.sensors.items():
            gone, forgotten = _time(known, SZ_GONE), _time(known, SZ_FORGOTTEN)
            if forgotten and now - forgotten >= KEEP_FORGOTTEN:
                self.sources.pop(dev_id, None)
                continue
            was_called = {k: known[k] for k in (SZ_CALLS, SZ_CALLED) if k in known}
            known = {
                k: v for k, v in known.items() if k != SZ_GONE and k not in was_called
            }
            back = dev_id in listed and gone and now - gone >= RESTART
            if back or _is_heard(heard.get(dev_id), gone, forgotten):
                known.pop(SZ_FORGOTTEN, None)
            if dev_id in listed or _is_heard(heard.get(dev_id), gone):
                known.pop(SZ_CYCLED, None)
            if dev_id not in listed:
                known[SZ_GONE] = (gone or now).isoformat()
                known.update(was_called)
                _note_call(known, calls.get(dev_id), now)
            kept[dev_id] = known
        found = {
            dev_id: {
                SZ_TYPE: _device_type(traits),
                SZ_NAME: str(traits.get(SZ_ZONE_NAME) or ""),
                SZ_ZONE: placed_in(schema, dev_id)
                or self.sensors.get(dev_id, {}).get(SZ_ZONE, ""),
            }
            for dev_id, traits in schema.items()
            if sensor_kind(schema, dev_id)
        }
        if (sensors := {**kept, **found}) != self.sensors:
            self.sensors = sensors
            await self._async_save()

    def _reports(
        self, schema: Mapping[str, Any]
    ) -> tuple[set[str], dict[str, datetime], dict[str, int]]:
        """Return what there is of the remembered sensors.

        - Those in a list: in the schema, or ramses_rf has them, as the
          controller reported them.
        - When they were heard by the passive device scan, or addressed.
        - How many packets the scan counted that were sent to them.
        """
        if not self.sensors:
            return set(), {}, {}
        listed = str({k: v for k, v in schema.items() if k != SZ_DEVICE_COMMENTS})
        heard = {}
        calls = {}
        if (coordinator := loaded_coordinator(self._hass)) is not None:
            for dev in devices_left(coordinator, schema):
                listed += f" {getattr(dev, 'id', '')}"
            for entry in scan_entries(coordinator):
                if (dev_id := str(entry.get("device_id"))) not in self.sensors:
                    continue
                times = [_time(self.sensors[dev_id], SZ_CALLED)]
                if isinstance(count := entry.get("destination_count"), int):
                    calls[dev_id] = count
                try:
                    last = datetime.fromisoformat(str(entry.get("last_seen")))
                    # The scan has the local time, without a time zone.
                    times.append(last.astimezone(UTC))
                except ValueError:
                    pass
                if known := [time for time in times if time]:
                    heard[dev_id] = max(known)
        return {dev_id for dev_id in self.sensors if dev_id in listed}, heard, calls

    async def async_check(self, _now: datetime | None = None) -> None:
        """Send the temperatures that changed, or are due for a repeat.

        Also remembers the faked sensors that the schema has now.

        :param _now: Unused; the time of the check.
        :type _now: datetime | None
        :rtype: None
        """
        # A send can take longer than the time between two checks.
        if self._busy:
            return
        # Looked up each time: ramses_cc makes a new one when it reloads.
        if (coordinator := loaded_coordinator(self._hass)) is None:
            return
        self._busy = True
        try:
            schema = ramses_cc_api.get_schema(coordinator)
            await self._async_remember(schema)
            self._note_missing(coordinator, schema)
            for dev_id, source in list(self.sources.items()):
                await self._async_send(coordinator, dev_id, source)
        finally:
            self._busy = False

    def _note_missing(
        self, coordinator: CcCoordinator, schema: Mapping[str, Any]
    ) -> None:
        """Keep since when zones are there without the faked sensor they had."""
        now = dt_util.utcnow()
        # Removed on purpose, with the ramses_cc action.
        removed = ramses_cc_api.get_removed_device_ids(coordinator)
        self._missing = {
            was["id"]: self._missing.get(was["id"], now)
            for was in self.restorable(schema)
            if not was["seen"]
            and was["id"] not in str(schema)
            and was["id"] not in removed
            and has_zone(schema, was[SZ_ZONE])
        }

    async def _async_send(
        self, coordinator: CcCoordinator, dev_id: str, source: str
    ) -> None:
        """Send the temperature of one faked sensor, if it is time to."""
        schema = ramses_cc_api.get_schema(coordinator)
        kind = sensor_kind(schema, dev_id)
        # The controller does not know a sensor before it is bound.
        if kind is None or placed_in(schema, dev_id) is None:
            return
        try:
            value = read_source(self._hass, source)
            if not KINDS[kind].lowest <= value <= KINDS[kind].highest:
                raise SourceError(f"{value} °C is out of range.")
            if not self._is_due(dev_id, value):
                self._problems.pop(dev_id, None)
                return
            entity = ramses_cc_api.get_entities(coordinator).get(
                f"{dev_id}-temperature"
            )
            if not (entity_id := getattr(entity, "entity_id", None)):
                raise SourceError("RAMSES RF has no temperature entity for it.")
            await self._hass.services.async_call(
                CC_DOMAIN,
                KINDS[kind].action,
                {"entity_id": entity_id, "temperature": value},
                blocking=True,
            )
        # Whatever goes wrong, the others are sent, and this one is tried
        # again at the next check.
        except Exception as err:  # noqa: BLE001
            text = str(err) or type(err).__name__
            if self._problems.get(dev_id) != text:
                _LOGGER.warning("RAMSES RF UI: nothing sent for %s: %s", dev_id, text)
            self._problems[dev_id] = text
            return
        _LOGGER.debug("RAMSES RF UI: sent %s °C as %s", value, dev_id)
        self._problems.pop(dev_id, None)
        self._sent[dev_id] = (value, dt_util.utcnow())

    def _is_due(self, dev_id: str, value: float) -> bool:
        """Return whether a temperature is to be sent now."""
        if (sent := self._sent.get(dev_id)) is None:
            return True
        last, when = sent
        if round(abs(value - last), 2) >= FEED_CHANGE:
            return True
        # The checks are not to the second: do not skip to the next one.
        now: datetime = dt_util.utcnow()
        return now - when >= FEED_REPEAT - FEED_CHECK / 2

    def status(self, schema: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
        """Return what the interface shows of each faked sensor.

        :param schema: The ramses_cc system schema.
        :type schema: Mapping[str, Any]
        :returns: By device id: its ``kind``, the ``zone`` it is in
            (None until it is bound), its ``source``, the last ``value``
            sent and when (``sent_at``), and the ``problem``, if any.
        :rtype: dict[str, dict[str, Any]]
        """
        found = {}
        for dev_id in schema:
            if (kind := sensor_kind(schema, dev_id)) is None:
                continue
            value, when = self._sent.get(dev_id, (None, None))
            found[dev_id] = {
                "kind": kind,
                "zone": placed_in(schema, dev_id),
                "source": self.sources.get(dev_id),
                "value": value,
                "sent_at": when.isoformat() if when else None,
                "problem": self._problems.get(dev_id),
            }
        return found

    def restorable(self, schema: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Return the faked sensors that are no longer in a schema.

        Also one that is there, but not as a faked sensor: a controller
        can report it, and RAMSES RF then takes it for a real one.  Not
        one that never was in a zone: no controller has it.  Nor one that
        the user forgot.

        :param schema: The ramses_cc system schema.
        :type schema: Mapping[str, Any]
        :returns: Of each its ``id``, ``kind``, ``type``, ``name``, the
            ``zone`` it was in, and the ``source`` it had; whether it was
            ``seen`` since it was gone, whether it is ``lost``, whether
            it is ``missing`` (its zone is back without it, and its
            controller was not power cycled yet), and ``since`` when
            nothing reported it (None while it is in a list).
        :rtype: list[dict[str, Any]]
        """
        now = dt_util.utcnow()
        listed, heard, _ = self._reports(schema)
        found = []
        for dev_id, was in self.sensors.items():
            if not was[SZ_ZONE] or SZ_FORGOTTEN in was or sensor_kind(schema, dev_id):
                continue
            seen, lost, since = True, False, None
            if dev_id not in listed:
                since = _time(was, SZ_GONE) or now
                if seen := _is_heard(last := heard.get(dev_id), since):
                    since = last
                if lost := now - since >= LOST_AFTER:
                    seen = False
            missing = (
                not (seen or lost or SZ_CYCLED in was)
                # Also not among the devices that wait to be accepted.
                and dev_id not in str(schema)
                and now - self._missing.get(dev_id, now) >= MISSING_AFTER
                and has_zone(schema, was[SZ_ZONE])
            )
            found.append(
                {
                    "id": dev_id,
                    "kind": _kind_of_type(was[SZ_TYPE]),
                    **{key: was[key] for key in (SZ_TYPE, SZ_NAME, SZ_ZONE)},
                    "source": self.sources.get(dev_id),
                    "seen": seen,
                    "lost": lost,
                    "missing": missing,
                    "since": since.isoformat() if since else None,
                }
            )
        return found


def get_feed(hass: HomeAssistant) -> FakedSensorFeed | None:
    """Return the feed of the faked sensors, if the feature is running.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: The feed, or None when the feature is not running.
    :rtype: FakedSensorFeed | None
    """
    feed = hass.data.get(DATA_KEY)
    return feed if isinstance(feed, FakedSensorFeed) else None
