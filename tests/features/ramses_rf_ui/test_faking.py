"""Tests for the faked room and hot water sensors (ramses_rf_ui faking)."""

import copy
import inspect
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ramses_extras.features.ramses_rf_ui import (
    faking,
    websocket_commands,
)
from custom_components.ramses_extras.features.ramses_rf_ui import (
    layout as layout_mod,
)
from custom_components.ramses_extras.features.ramses_rf_ui.zone_assign import (
    ZoneAssignError,
)

CTL = "01:145038"
CTL2 = "01:200000"
ROOM = "03:123456"
WATER = "07:123456"
VALVE = "04:000001"
THERMOSTAT = "34:000001"
HALL = "sensor.hall"
START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

# Past require_admin and async_response, to the coroutines themselves.
ws_faked_add = inspect.unwrap(websocket_commands.ws_faked_add)
ws_faked_bind = inspect.unwrap(websocket_commands.ws_faked_bind)
ws_faked_source = inspect.unwrap(websocket_commands.ws_faked_source)
ws_faked_restore = inspect.unwrap(websocket_commands.ws_faked_restore)
ws_faked_forget = inspect.unwrap(websocket_commands.ws_faked_forget)
ws_faked_power_cycled = inspect.unwrap(websocket_commands.ws_faked_power_cycled)


def _schema() -> dict[str, Any]:
    """Return a schema with both faked sensors, in no zone yet."""
    return {
        "_owner": "me",
        "main_tcs": CTL,
        CTL: {
            "stored_hotwater": {"hotwater_valve": "13:000001"},
            "zones": {
                # A valve that stands in as the sensor, and a real sensor.
                "00": {"sensor": VALVE, "actuators": [VALVE]},
                "01": {"sensor": THERMOSTAT, "actuators": []},
            },
        },
        ROOM: {"_class": "THM", "_faked": True, "_owner": "me"},
        WATER: {"_class": "DHW", "_faked": True, "_owner": "me"},
        "orphans_heat": [ROOM, WATER],
    }


def _placed() -> dict[str, Any]:
    """Return the schema with both faked sensors where they were bound."""
    schema = faking.place_sensor(_schema(), ROOM, f"{CTL}_00")
    return faking.place_sensor(schema, WATER, f"{CTL}_HW")


# ---- The schema -------------------------------------------------------


@pytest.mark.parametrize(
    ("device_type", "name", "trait"),
    [("RND", " Hall ", {"_name": "Hall"}), ("DHW", "  ", {})],
)
def test_add_sensor(device_type: str, name: str, trait: dict[str, str]) -> None:
    # Arrange
    schema = {"_owner": "me", "orphans_heat": [VALVE]}
    before = copy.deepcopy(schema)

    # Act
    new = faking.add_sensor(schema, ROOM, device_type, name)

    # Assert
    assert new[ROOM] == {
        "_class": device_type,
        "_faked": True,
        "_owner": "me",
        **trait,
    }
    assert new["orphans_heat"] == [VALVE, ROOM]
    assert schema == before


def test_add_sensor_has_an_owner_when_the_schema_has_none() -> None:
    # Act
    new = faking.add_sensor({CTL: {}}, ROOM, "THM")

    # Assert: what ramses_cc takes for ours; without one it has to be accepted
    assert new[ROOM]["_owner"] == "me"
    assert "_owner" not in new


def test_new_device_id_is_not_one_in_use() -> None:
    # Arrange: one in a zone of the schema only, one only seen on the air
    schema = {CTL: {"zones": {"00": {"sensor": "03:002000"}}}}
    numbers = [2000, 3000, 4000]

    # Act
    with patch.object(faking.random, "randint", side_effect=numbers):
        dev_id = faking.new_device_id("THM", schema, ["03:003000"])

    # Assert
    assert dev_id == "03:004000"


@pytest.mark.parametrize(
    ("traits", "kind"),
    [
        ({"_class": "THM", "_faked": True}, "room"),
        ({"_class": "dts", "_faked": True}, "room"),
        ({"_class": "DHW", "_faked": True}, "dhw"),
        ({"_class": "THM"}, None),
        ({"_class": "THM", "_faked": False}, None),
        # Faked, but no temperature sensor: a remote, a radiator valve.
        ({"_class": "REM", "_faked": True}, None),
        ({"_class": "TRV", "_faked": True}, None),
        (None, None),
    ],
)
def test_sensor_kind(traits: Any, kind: str | None) -> None:
    assert faking.sensor_kind({ROOM: traits}, ROOM) == kind


def test_place_sensor_takes_the_place_of_a_stand_in_valve() -> None:
    # Arrange
    schema = _schema()
    before = copy.deepcopy(schema)

    # Act
    new = faking.place_sensor(schema, ROOM, f"{CTL}_00")

    # Assert: the valve stays an actuator, and the device stays faked
    assert new[CTL]["zones"]["00"]["sensor"] == ROOM
    assert new[CTL]["zones"]["00"]["actuators"] == [VALVE]
    assert new[ROOM] == schema[ROOM]
    assert new["orphans_heat"] == [WATER]
    assert faking.placed_in(new, ROOM) == f"{CTL}_00"
    assert faking.placed_in(schema, ROOM) is None
    assert schema == before


def test_place_sensor_under_the_hot_water() -> None:
    # Arrange: it was under the hot water of another controller
    schema = _schema()
    schema[CTL2] = {"stored_hotwater": {"sensor": WATER}}

    # Act
    new = faking.place_sensor(schema, WATER, f"{CTL}_HW")

    # Assert
    assert new[CTL]["stored_hotwater"] == {
        "hotwater_valve": "13:000001",
        "sensor": WATER,
    }
    assert new[CTL2]["stored_hotwater"] == {}
    assert new["orphans_heat"] == [ROOM]
    assert faking.placed_in(new, WATER) == f"{CTL}_HW"


@pytest.mark.parametrize(
    ("dev_id", "zone_id", "code"),
    [
        (ROOM, f"{CTL}_01", "sensor_taken"),
        (ROOM, f"{CTL}_HW", "invalid_zone"),
        (WATER, f"{CTL}_00", "invalid_zone"),
        (WATER, f"{CTL2}_HW", "unknown_controller"),
        (THERMOSTAT, f"{CTL}_00", "not_faked"),
        (ROOM, "nonsense", "unknown_controller"),
    ],
)
def test_place_sensor_refused(dev_id: str, zone_id: str, code: str) -> None:
    with pytest.raises(ZoneAssignError) as err:
        faking.place_sensor(_schema(), dev_id, zone_id)
    assert err.value.code == code


def test_place_sensor_not_over_a_real_hot_water_sensor() -> None:
    # Arrange
    schema = _schema()
    schema[CTL]["stored_hotwater"]["sensor"] = "07:000001"

    # Act / Assert
    with pytest.raises(ZoneAssignError) as err:
        faking.place_sensor(schema, WATER, f"{CTL}_HW")
    assert err.value.code == "sensor_taken"


# ---- The temperatures -------------------------------------------------


def _state(value: str, unit: str | None = "°C") -> SimpleNamespace:
    return SimpleNamespace(state=value, attributes={"unit_of_measurement": unit})


class _House:
    """A Home Assistant with ramses_cc loaded, and a clock to move."""

    def __init__(self, schema: dict[str, Any]) -> None:
        self.now = START
        self.states: dict[str, Any] = {HALL: _state("20.0")}
        self.entry = SimpleNamespace(options={"schema": schema})
        self.coordinator = MagicMock(zones=[], devices=[], removed_devices=set())
        self.coordinator.entry = self.entry
        self.listeners: list[Any] = []
        self.coordinator.client.add_msg_handler = self._listen
        self.coordinator.entities = {
            f"{dev}-temperature": SimpleNamespace(
                entity_id=f"sensor.{dev.replace(':', '_')}_temperature"
            )
            for dev in (ROOM, WATER)
        }
        self.coordinator.discovery_manager.get_devices.return_value = []
        self.coordinator.discovery_manager.metadata = {}
        self.loaded = [SimpleNamespace(runtime_data=self.coordinator)]
        self.hass = MagicMock(data={})
        self.hass.states.get = lambda entity_id: self.states.get(entity_id)
        self.hass.services.async_call = AsyncMock()
        self.hass.config_entries.async_loaded_entries = lambda _: self.loaded
        self.hass.config_entries.async_update_entry = self._update_entry
        self.store = MagicMock(
            async_load=AsyncMock(return_value=None), async_save=AsyncMock()
        )

    def _update_entry(self, entry: Any, *, options: dict[str, Any]) -> None:
        entry.options = options

    def _listen(self, handler: Any) -> Any:
        self.listeners.append(handler)
        return lambda: self.listeners.remove(handler)

    def hears(self, *packets: str) -> None:
        """Let ramses_cc receive these packets while it binds."""

        async def bind(*_: Any, **__: Any) -> None:
            for line in packets:
                verb, addr1, addr2, _, code, _, payload = line.split()
                packet = SimpleNamespace(
                    # As ramses_tx has them: two characters.
                    verb=f"{verb:>2}",
                    addr1=addr1,
                    addr2=addr2,
                    code=code,
                    raw_payload=payload,
                )
                for handler in list(self.listeners):
                    handler(packet)

        self.hass.services.async_call.side_effect = bind

    @property
    def schema(self) -> dict[str, Any]:
        return self.entry.options["schema"]

    def feed(self, sources: dict[str, str]) -> faking.FakedSensorFeed:
        with patch.object(faking, "Store", return_value=self.store):
            feed = faking.FakedSensorFeed(self.hass)
        feed.sources = sources
        self.hass.data[faking.DATA_KEY] = feed
        return feed

    async def check(self, feed: faking.FakedSensorFeed, minutes: float = 1) -> list:
        """Move the clock, check, and return the calls it made."""
        self.now += timedelta(minutes=minutes)
        self.hass.services.async_call.reset_mock()
        with patch.object(faking.dt_util, "utcnow", side_effect=lambda: self.now):
            await feed.async_check(self.now)
        return self.calls()

    def calls(self) -> list[tuple[str, Any, Any]]:
        """Return the ramses_cc actions called: name, who for, and what."""
        found = []
        for call in self.hass.services.async_call.await_args_list:
            domain, action, data = call.args
            assert domain == "ramses_cc"
            assert call.kwargs["blocking"] is True
            found.append((action, data.get("entity_id"), data.get("temperature")))
        return found


# The answer of the controller that binds its zone 00.
ANSWER_00 = f"W {CTL} {ROOM} --:------ 1FC9 006 00230906368E"
ROOM_ENTITY = "sensor.03_123456_temperature"
WATER_ENTITY = "sensor.07_123456_temperature"


@pytest.mark.parametrize(
    ("state", "value"),
    [(_state("20.456"), 20.46), (_state("68", "°F"), 20.0), (_state("-3"), -3.0)],
)
def test_read_source(state: Any, value: float) -> None:
    hass = MagicMock()
    hass.states.get.return_value = state
    assert faking.read_source(hass, HALL) == value


@pytest.mark.parametrize(
    "state",
    [
        None,
        _state("unavailable"),
        _state("unknown"),
        _state("nan"),
        _state("55", "%"),
        _state("20", None),
    ],
)
def test_read_source_without_a_temperature(state: Any) -> None:
    hass = MagicMock()
    hass.states.get.return_value = state
    with pytest.raises(faking.SourceError, match=HALL):
        faking.read_source(hass, HALL)


async def test_feed_sends_changes_and_repeats() -> None:
    # Arrange
    house = _House(_placed())
    feed = house.feed({ROOM: HALL})

    # Act / Assert: the first one, then nothing while it is the same
    assert await house.check(feed) == [("put_room_temp", ROOM_ENTITY, 20.0)]
    assert await house.check(feed) == []
    # a change of 0.1 is sent, a smaller one is not
    house.states[HALL] = _state("20.1")
    assert await house.check(feed) == [("put_room_temp", ROOM_ENTITY, 20.1)]
    house.states[HALL] = _state("20.05")
    assert await house.check(feed, 13) == []
    # and 15 minutes after the last one it is repeated
    assert await house.check(feed, 2) == [("put_room_temp", ROOM_ENTITY, 20.05)]


async def test_feed_hot_water_uses_its_own_action() -> None:
    house = _House(_placed())
    house.states[HALL] = _state("55.5")
    feed = house.feed({WATER: HALL})
    assert await house.check(feed) == [("put_dhw_temp", WATER_ENTITY, 55.5)]


async def test_feed_sends_nothing_before_it_is_bound() -> None:
    # Arrange: in no zone, and one that is not faked (any more)
    schema = _schema()
    del schema[WATER]["_faked"]
    house = _House(schema)
    feed = house.feed({ROOM: HALL, WATER: HALL, "03:999999": HALL})

    # Act / Assert
    assert await house.check(feed) == []
    # Bound: sent at the next check
    house.entry.options = {"schema": _placed()}
    calls = await house.check(feed)
    assert ("put_room_temp", ROOM_ENTITY, 20.0) in calls


async def test_feed_stops_while_the_source_is_unavailable() -> None:
    # Arrange
    house = _House(_placed())
    feed = house.feed({ROOM: HALL})
    await house.check(feed)

    # Act / Assert: the last temperature is not repeated
    house.states[HALL] = _state("unavailable")
    assert await house.check(feed, 20) == []
    status = feed.status(house.schema)[ROOM]
    assert status["problem"] == f"{HALL} is unavailable."
    assert (status["value"], status["zone"]) == (20.0, f"{CTL}_00")
    # and it goes on by itself
    house.states[HALL] = _state("20.0")
    assert await house.check(feed) == [("put_room_temp", ROOM_ENTITY, 20.0)]
    status = feed.status(house.schema)[ROOM]
    assert status == {
        "kind": "room",
        "zone": f"{CTL}_00",
        "source": HALL,
        "value": 20.0,
        "sent_at": house.now.isoformat(),
        "problem": None,
    }


async def test_feed_problem_of_one_sensor_does_not_stop_the_others() -> None:
    # Arrange: ramses_cc refuses the first one
    house = _House(_placed())
    feed = house.feed({ROOM: HALL, WATER: HALL})
    house.hass.services.async_call.side_effect = [RuntimeError("no radio"), None]

    # Act
    calls = await house.check(feed)

    # Assert: tried again at the next check, as it was not sent
    assert [c[0] for c in calls] == ["put_room_temp", "put_dhw_temp"]
    status = feed.status(house.schema)
    assert status[ROOM]["problem"] == "no radio"
    assert status[ROOM]["sent_at"] is None
    assert status[WATER]["problem"] is None
    house.hass.services.async_call.side_effect = None
    assert [c[0] for c in await house.check(feed)] == ["put_room_temp"]
    assert feed.status(house.schema)[ROOM]["problem"] is None


async def test_feed_does_not_send_what_ramses_cc_refuses() -> None:
    # Arrange: out of the range of the action; no entity to send it with
    house = _House(_placed())
    house.states[HALL] = _state("-5")
    feed = house.feed({WATER: HALL, ROOM: HALL})
    del house.coordinator.entities[f"{ROOM}-temperature"]

    # Act / Assert
    assert await house.check(feed) == []
    status = feed.status(house.schema)
    assert "out of range" in status[WATER]["problem"]
    assert "no temperature entity" in status[ROOM]["problem"]


async def test_feed_waits_while_ramses_cc_reloads_or_a_send_is_running() -> None:
    # Arrange
    house = _House(_placed())
    feed = house.feed({ROOM: HALL})
    loaded, house.loaded = house.loaded, []

    # Act / Assert
    assert await house.check(feed) == []
    house.loaded = loaded

    async def check_again(*_: Any, **__: Any) -> None:
        await feed.async_check()

    house.hass.services.async_call.side_effect = check_again
    assert len(await house.check(feed)) == 1


# What is saved of the two faked sensors of the schema.
REMEMBERED = {
    ROOM: {"type": "THM", "name": "", "zone": f"{CTL}_00"},
    WATER: {"type": "DHW", "name": "", "zone": f"{CTL}_HW"},
}


async def test_feed_loads_and_saves_its_sources() -> None:
    # Arrange: an entry without a sensor is left out
    house = _House(_placed())
    saved = {"sources": {ROOM: HALL, WATER: None}}
    house.store.async_load.return_value = saved
    feed = house.feed({})
    house.hass.data.clear()
    stop = MagicMock(return_value="truthy")

    # Act
    with patch.object(faking, "async_track_time_interval", return_value=stop) as track:
        await feed.async_start()

    # Assert: running once a minute, with what was saved
    assert faking.get_feed(house.hass) is feed
    assert track.call_args.args == (house.hass, feed.async_check, timedelta(minutes=1))
    assert feed.sources == {ROOM: HALL}
    # A new source is saved and sent at once; without one nothing is
    await feed.async_set_source(ROOM, "sensor.attic")
    assert house.store.async_save.await_args.args == (
        {"sources": {ROOM: "sensor.attic"}, "sensors": REMEMBERED},
    )
    assert feed.status(house.schema)[ROOM]["problem"] == "sensor.attic does not exist."
    await feed.async_set_source(ROOM, HALL)
    assert house.calls() == [("put_room_temp", ROOM_ENTITY, 20.0)]
    await feed.async_set_source(ROOM, None)
    assert house.store.async_save.await_args.args == (
        {"sources": {}, "sensors": REMEMBERED},
    )
    # Stopped; Home Assistant wants None from an unload
    assert feed.async_stop() is None
    stop.assert_called_once_with()
    assert faking.get_feed(house.hass) is None


# ---- The websocket commands ------------------------------------------


class _Connection:
    def __init__(self) -> None:
        self.user = SimpleNamespace(is_admin=True)
        self.errors: list[tuple[str, str]] = []
        self.results: list[Any] = []

    def context(self, _msg: Any) -> str:
        return "the user"

    def send_error(self, _id: int, code: str, message: str) -> None:
        self.errors.append((code, message))

    def send_result(self, _id: int, payload: Any = None) -> None:
        self.results.append(payload)


def _with_layout(house: _House) -> None:
    """Give the house the saved layout, as when the feature is running."""
    with patch.object(layout_mod, "Store", return_value=house.store):
        house.hass.data[layout_mod.DATA_KEY] = layout_mod.PanelLayout(house.hass)


@pytest.mark.parametrize(
    ("device_type", "dev_id", "kind"),
    [
        # What the ramses_cc wiki allows for a faked sensor.
        ("THM", "03:004000", "room"),
        ("DTS", "12:004000", "room"),
        ("DT2", "22:004000", "room"),
        ("RND", "34:004000", "room"),
        ("DHW", "07:004000", "dhw"),
    ],
)
async def test_ws_faked_add_is_of_the_type_picked(
    device_type: str, dev_id: str, kind: str
) -> None:
    # Arrange
    house = _House(_schema())
    _with_layout(house)
    conn = _Connection()

    # Act
    with patch.object(faking.random, "randint", return_value=4000):
        await ws_faked_add(house.hass, conn, {"id": 1, "device_type": device_type})

    # Assert
    assert not conn.errors
    assert conn.results[0]["device_id"] == dev_id
    assert house.schema[dev_id]["_class"] == device_type
    assert faking.sensor_kind(house.schema, dev_id) == kind


def test_ws_systems_tree_has_the_types_to_pick_from() -> None:
    # Arrange
    house = _House(_schema())
    _with_layout(house)
    conn = _Connection()

    # Act
    websocket_commands.ws_systems_tree(house.hass, conn, {"id": 1})

    # Assert: per place, the one that is picked by default first
    types = conn.results[0]["faked_types"]
    assert [(t["kind"], t["type"], t["prefix"]) for t in types] == [
        ("room", "THM", "03"),
        ("room", "DTS", "12"),
        ("room", "DT2", "22"),
        ("room", "RND", "34"),
        ("dhw", "DHW", "07"),
    ]
    assert all(t["name"] for t in types)


async def test_ws_faked_add() -> None:
    # Arrange
    house = _House({"_owner": "me", CTL: {"zones": {"00": {}}}})
    house.coordinator.devices = [SimpleNamespace(id="03:002000")]
    _with_layout(house)
    feed = house.feed({})
    conn = _Connection()
    msg = {"id": 1, "device_type": "THM", "name": "Hall", "source": HALL}

    # Act
    with patch.object(faking.random, "randint", side_effect=[2000, 3000]):
        await ws_faked_add(house.hass, conn, msg)

    # Assert: in the schema, in no zone, and nothing is sent yet
    assert not conn.errors
    (result,) = conn.results
    assert result["device_id"] == "03:003000"
    assert result["schema"] == house.schema
    assert house.schema["03:003000"]["_faked"] is True
    assert house.schema["03:003000"]["_name"] == "Hall"
    assert house.schema["orphans_heat"] == ["03:003000"]
    assert feed.sources == {"03:003000": HALL}
    assert house.calls() == []


async def test_ws_faked_add_with_a_schema_that_is_refused() -> None:
    # Arrange
    house = _House(_schema())
    _with_layout(house)
    feed = house.feed({})
    conn = _Connection()
    msg = {"id": 1, "device_type": "THM", "source": HALL}

    # Act
    with patch.object(websocket_commands, "_schema_problem", return_value="no"):
        await ws_faked_add(house.hass, conn, msg)

    # Assert: no source is saved for a sensor that is not there
    assert conn.errors == [("invalid_schema", "no")]
    assert house.schema == _schema()
    assert feed.sources == {}


@pytest.mark.parametrize("source", [ROOM_ENTITY, "climate.hall"])
async def test_ws_faked_add_with_a_source_it_cannot_have(source: str) -> None:
    # Arrange: the temperature of another faked sensor, and not a sensor
    house = _House(_schema())
    _with_layout(house)
    feed = house.feed({})
    conn = _Connection()
    msg = {"id": 1, "device_type": "THM", "source": source}

    # Act
    await ws_faked_add(house.hass, conn, msg)

    # Assert: no sensor is added
    assert [c for c, _ in conn.errors] == ["invalid_source"]
    assert not conn.results
    assert house.schema == _schema()
    assert feed.sources == {}


async def test_ws_faked_bind() -> None:
    # Arrange: ramses_cc saves something else while it waits
    house = _House(_schema())
    _with_layout(house)
    conn = _Connection()
    house.hears(ANSWER_00)
    bind = house.hass.services.async_call.side_effect

    async def answer(*_: Any, **__: Any) -> None:
        schema = copy.deepcopy(house.schema)
        schema[CTL]["zones"]["02"] = {}
        house.entry.options = {"schema": schema}
        await bind()

    house.hass.services.async_call.side_effect = answer

    # Act
    await ws_faked_bind(
        house.hass, conn, {"id": 1, "device_id": ROOM, "zone_id": f"{CTL}_00"}
    )

    # Assert: ramses_cc binds, then the sensor is in the zone
    house.hass.services.async_call.assert_awaited_once_with(
        "ramses_cc",
        "bind_device",
        {
            "device_id": ROOM,
            "offer": {"2309": "00", "30C9": "00", "0008": "00"},
            "confirm": {"2309": "00"},
        },
        blocking=True,
        context="the user",
    )
    assert not conn.errors
    assert conn.results[0]["zone_id"] == f"{CTL}_00"
    assert faking.placed_in(house.schema, ROOM) == f"{CTL}_00"
    assert "02" in house.schema[CTL]["zones"]
    assert not house.listeners


async def test_ws_faked_bind_hot_water_again() -> None:
    # Arrange: it is in its place already
    house = _House(_placed())
    before = house.entry.options
    _with_layout(house)
    conn = _Connection()
    house.hears(f"W {CTL} {WATER} --:------ 1FC9 006 0010A006368E")

    # Act
    await ws_faked_bind(
        house.hass, conn, {"id": 1, "device_id": WATER, "zone_id": f"{CTL}_HW"}
    )

    # Assert: bound, and no write, so no reload
    data = house.hass.services.async_call.await_args.args[2]
    assert data == {
        "device_id": WATER,
        "offer": {"1260": "00"},
        "confirm": {"1260": "00"},
    }
    assert conn.results == [{"schema": before["schema"], "zone_id": f"{CTL}_HW"}]
    assert house.entry.options is before


async def test_ws_faked_bind_without_an_answer_changes_nothing() -> None:
    # Arrange
    house = _House(_schema())
    before = house.entry.options
    _with_layout(house)
    conn = _Connection()
    house.hass.services.async_call.side_effect = RuntimeError("Timed out")

    # Act
    await ws_faked_bind(
        house.hass, conn, {"id": 1, "device_id": ROOM, "zone_id": f"{CTL}_00"}
    )

    # Assert
    assert conn.errors == [("bind_failed", "Timed out")]
    assert not conn.results
    assert house.entry.options is before
    assert not house.listeners


@pytest.mark.parametrize(
    ("kind", "offer", "confirm"),
    [
        # Recorded from a real DTS92 and a real CS92, see the binding logs
        # and tests of ramses_rf.
        (
            "room",
            "0023095A23FD0030C95A23FD0000085A23FD001FC95A23FD",
            "0023095A23FD",
        ),
        ("dhw", "0012601CB388001FC91CB388", "0012601CB388"),
    ],
)
def test_binds_with_the_codes_of_a_real_sensor(
    kind: str, offer: str, confirm: str
) -> None:
    # Arrange: six bytes for each code; ramses_rf adds the last one
    codes = [offer[i + 2 : i + 6] for i in range(0, len(offer), 12)]

    # Assert
    assert [*faking.KINDS[kind].offer, "1FC9"] == codes
    assert faking.KINDS[kind].confirm == confirm[2:6]


async def test_ws_faked_bind_goes_where_the_controller_answered_for() -> None:
    # Arrange: zone 00 is picked, but another controller binds its zone 03.
    # What else is on the air is not the answer.
    schema = _schema()
    schema[CTL2] = {"zones": {"03": {}}}
    house = _House(schema)
    _with_layout(house)
    conn = _Connection()
    house.hears(
        f"I {ROOM} --:------ {ROOM} 1FC9 012 0030C90DE240001FC90DE240",
        f"W {CTL} {THERMOSTAT} --:------ 1FC9 006 01230906368E",
        f"W {CTL} {ROOM} --:------ 2309 003 0107D0",
        f"W {CTL2} {ROOM} --:------ 1FC9 006 032309070D40",
        ANSWER_00,
    )

    # Act
    await ws_faked_bind(
        house.hass, conn, {"id": 1, "device_id": ROOM, "zone_id": f"{CTL}_00"}
    )

    # Assert
    assert not conn.errors
    assert conn.results[0]["zone_id"] == f"{CTL2}_03"
    assert faking.placed_in(house.schema, ROOM) == f"{CTL2}_03"


@pytest.mark.parametrize(
    ("answer", "code", "text"),
    [
        # Zone 01 has a real thermostat; a controller of the neighbours.
        (f"W {CTL} {ROOM} --:------ 1FC9 006 01230906368E", "sensor_taken", "zone 01"),
        (f"W {CTL2} {ROOM} --:------ 1FC9 006 032309070D40", "not_found", "zone 03"),
    ],
)
async def test_ws_faked_bind_cannot_go_where_the_controller_answered_for(
    answer: str, code: str, text: str
) -> None:
    # Arrange
    house = _House(_schema())
    before = house.entry.options
    _with_layout(house)
    conn = _Connection()
    house.hears(answer)

    # Act
    await ws_faked_bind(
        house.hass, conn, {"id": 1, "device_id": ROOM, "zone_id": f"{CTL}_00"}
    )

    # Assert: it says who answered, and for what
    [(error, message)] = conn.errors
    assert error == code
    assert message.startswith(f"{answer.split()[1]} answered, for its {text}, but")
    assert house.entry.options is before


async def test_ws_faked_bind_is_not_bound_when_it_is_not_known_by_whom() -> None:
    # Arrange: ramses_cc reports no problem, but no answer was seen
    house = _House(_schema())
    before = house.entry.options
    _with_layout(house)
    conn = _Connection()

    # Act
    await ws_faked_bind(
        house.hass, conn, {"id": 1, "device_id": ROOM, "zone_id": f"{CTL}_00"}
    )

    # Assert
    assert [c for c, _ in conn.errors] == ["bind_failed"]
    assert house.entry.options is before


@pytest.mark.parametrize(
    ("dev_id", "zone_id", "code"),
    [
        (ROOM, f"{CTL}_01", "sensor_taken"),
        (THERMOSTAT, f"{CTL}_00", "not_faked"),
        (WATER, f"{CTL2}_HW", "not_found"),
    ],
)
async def test_ws_faked_bind_refused_before_anything_is_sent(
    dev_id: str, zone_id: str, code: str
) -> None:
    # Arrange
    house = _House(_schema())
    _with_layout(house)
    conn = _Connection()

    # Act
    await ws_faked_bind(
        house.hass, conn, {"id": 1, "device_id": dev_id, "zone_id": zone_id}
    )

    # Assert
    assert [c for c, _ in conn.errors] == [code]
    house.hass.services.async_call.assert_not_awaited()


async def test_ws_faked_source() -> None:
    # Arrange
    house = _House(_placed())
    _with_layout(house)
    feed = house.feed({})
    conn = _Connection()

    # Act
    await ws_faked_source(
        house.hass, conn, {"id": 1, "device_id": ROOM, "source": HALL}
    )

    # Assert: sent at once, without a change of the schema
    assert not conn.errors
    assert conn.results[0]["feed"]["value"] == 20.0
    assert house.calls() == [("put_room_temp", ROOM_ENTITY, 20.0)]
    assert house.schema == _placed()
    # None also for a sensor that is gone from the schema
    house.entry.options = {"schema": {}}
    await ws_faked_source(
        house.hass, conn, {"id": 2, "device_id": ROOM, "source": None}
    )
    assert conn.results[1] == {"feed": None}
    assert feed.sources == {}


@pytest.mark.parametrize(
    ("dev_id", "source", "code"),
    [
        # Itself, another faked sensor, and not a sensor.
        (ROOM, ROOM_ENTITY, "invalid_source"),
        (ROOM, WATER_ENTITY, "invalid_source"),
        (ROOM, "climate.hall", "invalid_source"),
        (THERMOSTAT, HALL, "not_found"),
    ],
)
async def test_ws_faked_source_refused(dev_id: str, source: str, code: str) -> None:
    # Arrange
    house = _House(_placed())
    _with_layout(house)
    feed = house.feed({})
    conn = _Connection()

    # Act
    await ws_faked_source(
        house.hass, conn, {"id": 1, "device_id": dev_id, "source": source}
    )

    # Assert
    assert [c for c, _ in conn.errors] == [code]
    assert feed.sources == {}


def test_ws_systems_tree_marks_the_faked_sensors() -> None:
    # Arrange: a room sensor in its zone, the hot water one not bound
    schema = faking.place_sensor(_schema(), ROOM, f"{CTL}_00")
    house = _House(schema)
    _with_layout(house)
    house.feed({ROOM: HALL})
    conn = _Connection()

    # Act
    websocket_commands.ws_systems_tree(house.hass, conn, {"id": 1})

    # Assert
    (tree,) = conn.results
    zones = tree["systems"][0]["zones"]
    room, valve = zones[0]["devices"]
    assert (room["id"], room["faked"]) == (ROOM, True)
    assert room["feed"]["source"] == HALL
    assert room["feed"]["zone"] == f"{CTL}_00"
    assert (valve["faked"], valve["feed"]) == (False, None)
    (water,) = [d for d in tree["other_devices"] if d["id"] == WATER]
    assert (water["faked"], water["feed"]["zone"]) == (True, None)


def test_ws_systems_tree_without_the_devices_that_were_removed() -> None:
    # Arrange: ramses_rf still has all three; one is back in the schema
    house = _House({CTL: {"zones": {}}, "03:000002": {"_class": "THM"}})
    house.coordinator.devices = [
        SimpleNamespace(id=f"03:00000{n}", _SLUG="THM") for n in (1, 2, 3)
    ]
    house.coordinator.removed_devices = {"03:000001", "03:000002"}
    _with_layout(house)
    conn = _Connection()

    # Act
    websocket_commands.ws_systems_tree(house.hass, conn, {"id": 1})

    # Assert
    others = [d["id"] for d in conn.results[0]["other_devices"]]
    assert others == ["03:000002", "03:000003"]


@pytest.mark.parametrize(
    ("traits", "metadata", "status", "enabled"),
    [
        # In the schema as ours: ramses_cc keeps no record of it, and gives
        # one it has no record of the status of a new device.
        ({"_owner": "me"}, {}, "accepted", True),
        # New to ramses_cc as well, someone else's, and not in the schema.
        ({"_owner": "me"}, {ROOM: object()}, "new", False),
        ({"_owner": "neighbour"}, {}, "new", False),
        (None, {}, "new", False),
    ],
)
def test_ws_discovery_devices_new_only_when_ramses_cc_has_it_as_new(
    traits: dict[str, Any] | None,
    metadata: dict[str, Any],
    status: str,
    enabled: bool,
) -> None:
    # Arrange
    house = _House({"_owner": "me", **({ROOM: traits} if traits else {})})
    _with_layout(house)
    entry = MagicMock()
    entry.to_dict.return_value = {
        "device_id": ROOM,
        "status": "new",
        "enabled": False,
    }
    house.coordinator.discovery_manager.get_devices.return_value = [entry]
    house.coordinator.discovery_manager.metadata = metadata
    conn = _Connection()

    # Act
    websocket_commands.ws_discovery_devices(house.hass, conn, {"id": 1})

    # Assert: ramses_cc can only disable what it has a record of
    [device] = conn.results[0]["devices"]
    assert (device["status"], device["enabled"]) == (status, enabled)
    assert device["recorded"] is (ROOM in metadata)


def test_ws_discovery_devices_faked_as_in_the_schema() -> None:
    # Arrange: the scan does not know which devices are faked
    house = _House(_schema())
    _with_layout(house)
    entries = []
    for dev_id, faked in ((ROOM, False), (VALVE, False), ("37:000001", True)):
        entry = MagicMock()
        entry.to_dict.return_value = {
            "device_id": dev_id,
            "status": "accepted",
            "faked": faked,
        }
        entries.append(entry)
    house.coordinator.discovery_manager.get_devices.return_value = entries
    conn = _Connection()

    # Act
    websocket_commands.ws_discovery_devices(house.hass, conn, {"id": 1})

    # Assert
    faked_ids = [d["device_id"] for d in conn.results[0]["devices"] if d["faked"]]
    assert faked_ids == [ROOM, "37:000001"]


# ---- Restored after the schema was cleared ----------------------------


def _cleared(sensor: str | None = None, **traits: Any) -> dict[str, Any]:
    """Return a schema that was cleared, and has its zones again."""
    zone = {"sensor": sensor} if sensor else {}
    schema = {
        "_owner": "home",
        "main_tcs": CTL,
        CTL: {"_owner": "home", "zones": {"00": zone, "01": {}}},
    }
    return {**schema, ROOM: traits} if traits else schema


@pytest.mark.parametrize(
    ("traits", "name"),
    [
        # Not there, or there as a real one: named, or switched off.
        ({}, "Hall"),
        ({"_owner": "home", "_class": "TRV"}, "Hall"),
        ({"_owner": "not-me", "_name": "Attic"}, "Attic"),
        ({"_disabled": True, "_skipped": True}, "Hall"),
    ],
)
@pytest.mark.parametrize("reported", [None, ROOM])
def test_restore_sensor(
    reported: str | None, traits: dict[str, Any], name: str
) -> None:
    # Arrange
    schema = _cleared(reported, **traits)
    before = copy.deepcopy(schema)

    # Act
    new = faking.restore_sensor(
        schema, ROOM, {"type": "THM", "name": "Hall"}, f"{CTL}_00"
    )

    # Assert: as it was, and nothing else has changed
    assert new.pop(ROOM) == {
        "_class": "THM",
        "_faked": True,
        "_owner": "home",
        "_name": name,
    }
    assert new == _cleared(ROOM)
    assert schema == before


def test_restore_sensor_without_a_name() -> None:
    new = faking.restore_sensor(
        _cleared(), ROOM, {"type": "THM", "name": ""}, f"{CTL}_01"
    )
    assert "_name" not in new[ROOM]
    assert new[CTL]["zones"]["01"] == {"sensor": ROOM}


def _tree(house: _House) -> dict[str, Any]:
    """Return the tree the panel gets."""
    conn = _Connection()
    with patch.object(faking.dt_util, "utcnow", return_value=house.now):
        websocket_commands.ws_systems_tree(house.hass, conn, {"id": 1})
    return conn.results[0]


def _rows(house: _House, *entries: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return the rows of Device management, with these in the scan."""
    house.coordinator.discovery_manager.get_devices.return_value = [
        MagicMock(to_dict=MagicMock(return_value=entry)) for entry in entries
    ]
    conn = _Connection()
    with patch.object(faking.dt_util, "utcnow", return_value=house.now):
        websocket_commands.ws_discovery_devices(house.hass, conn, {"id": 1})
    return {row["device_id"]: row for row in conn.results[0]["devices"]}


def _state_of(house: _House, dev_id: str = ROOM) -> tuple[bool, bool] | None:
    """Return whether a sensor to restore was seen, and is lost."""
    for sensor in _tree(house)["faked_restorable"]:
        if sensor["id"] == dev_id:
            return sensor["seen"], sensor["lost"]
    return None


# Still remembered, but not reported (yet); there to restore; lost.
WAITING, SEEN, IS_LOST = (False, False), (True, False), (False, True)
DAYS = 24 * 60


async def test_a_faked_sensor_is_restored_after_the_schema_was_cleared() -> None:
    # Arrange: both send; then the schema is cleared, Home Assistant
    # restarts, and the zones are back, without a word of the sensor
    schema = _placed()
    schema[ROOM]["_name"] = "Hall"
    house = _House(schema)
    _with_layout(house)
    feed = house.feed({ROOM: HALL, WATER: HALL})
    assert len(await house.check(feed)) == 2
    assert _tree(house)["faked_restorable"] == []
    house.entry.options = {"schema": {}}
    await house.check(feed)
    house.store.async_load.return_value = house.store.async_save.await_args.args[0]
    feed = house.feed({})
    with patch.object(faking, "async_track_time_interval"):
        await feed.async_start()
    house.entry.options = {"schema": _cleared()}
    assert await house.check(feed) == []

    # Act: it is offered with all it had
    room, water = _tree(house)["faked_restorable"]
    assert room == {
        "id": ROOM,
        "kind": "room",
        "type": "THM",
        "name": "Hall",
        "zone": f"{CTL}_00",
        "source": HALL,
        # Not reported since the first check without it.
        "seen": False,
        "lost": False,
        "missing": False,
        "since": (house.now - timedelta(minutes=1)).isoformat(),
    }
    assert (water["id"], water["kind"]) == (WATER, "dhw")
    conn = _Connection()
    house.now += timedelta(minutes=1)
    msg = {"id": 2, "device_id": ROOM, "zone_id": room["zone"], "source": HALL}
    with patch.object(faking.dt_util, "utcnow", side_effect=lambda: house.now):
        await ws_faked_restore(house.hass, conn, msg)

    # Assert: faked in its zone, and its temperature is sent again
    assert not conn.errors
    assert conn.results == [{"schema": house.schema}]
    assert faking.placed_in(house.schema, ROOM) == f"{CTL}_00"
    assert faking.sensor_kind(house.schema, ROOM) == "room"
    assert house.calls() == [("put_room_temp", ROOM_ENTITY, 20.0)]
    assert [s["id"] for s in _tree(house)["faked_restorable"]] == [WATER]


async def test_the_tree_marks_what_was_a_faked_sensor() -> None:
    # Arrange: the schema was cleared, and has them back as real ones
    house = _House(_placed())
    _with_layout(house)
    await house.check(house.feed({ROOM: HALL}))
    schema = _cleared(ROOM, _class="THM")
    house.entry.options = {
        "schema": {**schema, WATER: {"_class": "DHW"}, "orphans_heat": [WATER]}
    }

    def marks() -> dict[str, str | None]:
        """Return the zone each device was in as a faked sensor."""
        tree = _tree(house)
        rows = [*tree["systems"][0]["zones"][0]["devices"], *tree["other_devices"]]
        return {d["id"]: d["was_faked"] for d in rows if d["id"] in (ROOM, WATER)}

    # Act / Assert: in a zone and in none, until it is faked again
    assert marks() == {ROOM: f"{CTL}_00", WATER: f"{CTL}_HW"}
    msg = {"id": 1, "device_id": ROOM, "zone_id": f"{CTL}_00", "source": HALL}
    await ws_faked_restore(house.hass, _Connection(), msg)
    assert marks() == {ROOM: None, WATER: f"{CTL}_HW"}


async def test_ws_faked_restore_in_another_zone_with_another_source() -> None:
    # Arrange
    house = _House(_placed())
    _with_layout(house)
    house.states["sensor.attic"] = _state("18")
    feed = house.feed({ROOM: HALL})
    await house.check(feed)
    house.entry.options = {"schema": _cleared()}

    # Act
    conn = _Connection()
    msg = {"id": 1, "device_id": ROOM, "zone_id": f"{CTL}_01", "source": "sensor.attic"}
    await ws_faked_restore(house.hass, conn, msg)

    # Assert
    assert not conn.errors
    assert faking.placed_in(house.schema, ROOM) == f"{CTL}_01"
    assert feed.sources == {ROOM: "sensor.attic"}
    assert house.calls()[-1] == ("put_room_temp", ROOM_ENTITY, 18.0)


@pytest.mark.parametrize(
    ("dev_id", "zone_id", "source", "problem", "code"),
    [
        # Never faked, still faked; a zone with a sensor, a controller that
        # is not there; its own temperature as the source.
        (THERMOSTAT, f"{CTL}_00", HALL, None, "not_found"),
        (WATER, f"{CTL}_HW", HALL, None, "not_found"),
        (ROOM, f"{CTL}_01", HALL, None, "sensor_taken"),
        (ROOM, f"{CTL2}_00", HALL, None, "not_found"),
        (ROOM, f"{CTL}_00", ROOM_ENTITY, None, "invalid_source"),
        (ROOM, f"{CTL}_00", None, "ramses_rf refuses it", "invalid_schema"),
    ],
)
async def test_ws_faked_restore_refused(
    dev_id: str, zone_id: str, source: str | None, problem: str | None, code: str
) -> None:
    # Arrange
    house = _House(_placed())
    _with_layout(house)
    feed = house.feed({ROOM: HALL})
    await house.check(feed)
    now = _cleared() | {WATER: _schema()[WATER]}
    now[CTL]["zones"]["01"] = {"sensor": THERMOSTAT}
    house.entry.options = {"schema": copy.deepcopy(now)}
    conn = _Connection()
    msg = {"id": 1, "device_id": dev_id, "zone_id": zone_id, "source": source}

    # Act
    with patch.object(websocket_commands, "_schema_problem", return_value=problem):
        await ws_faked_restore(house.hass, conn, msg)

    # Assert: nothing has changed, it can still be restored
    assert [c for c, _ in conn.errors] == [code]
    assert not conn.results
    assert house.schema == now
    assert feed.sources == {ROOM: HALL}
    assert [s["id"] for s in feed.restorable(now)] == [ROOM]


async def test_ws_faked_forget() -> None:
    # Arrange: both removed from the schema
    house = _House(_placed())
    feed = house.feed({ROOM: HALL, WATER: HALL})
    await house.check(feed)
    house.entry.options = {"schema": _cleared()}
    assert [s["id"] for s in feed.restorable(house.schema)] == [ROOM, WATER]
    conn = _Connection()

    # Act
    with patch.object(faking.dt_util, "utcnow", return_value=house.now):
        await ws_faked_forget(house.hass, conn, {"id": 1, "device_id": ROOM})

    # Assert: only the other one is offered; both are still saved
    assert conn.results == [None]
    assert [s["id"] for s in feed.restorable(house.schema)] == [WATER]
    forgotten = {**REMEMBERED[ROOM], "forgotten": house.now.isoformat()}
    assert house.store.async_save.await_args.args == (
        {
            "sources": {ROOM: HALL, WATER: HALL},
            "sensors": {**REMEMBERED, ROOM: forgotten},
        },
    )


async def _gone(sources: dict[str, str] | None = None) -> tuple[_House, Any]:
    """Return a house whose schema was cleared a minute ago."""
    house = _House(_placed())
    _with_layout(house)
    feed = house.feed(sources or {ROOM: HALL})
    await house.check(feed)
    house.entry.options = {"schema": _cleared()}
    await house.check(feed)
    return house, feed


async def test_a_sensor_is_lost_when_nothing_reports_it_for_a_month() -> None:
    # Arrange
    house, feed = await _gone()
    gone = house.now
    assert _state_of(house) == WAITING

    # Act / Assert: just before, and also over a restart
    await house.check(feed, 30 * DAYS - 1)
    assert _state_of(house) == WAITING
    house.store.async_load.return_value = house.store.async_save.await_args.args[0]
    feed = house.feed({})
    with patch.object(faking, "async_track_time_interval"):
        await feed.async_start()
    await house.check(feed)
    assert _state_of(house) == IS_LOST
    [room, _] = _tree(house)["faked_restorable"]
    assert room["since"] == gone.isoformat()

    # The controller reports it after all: it can be restored, as it was
    house.entry.options = {"schema": _cleared(ROOM, _class="THM")}
    assert _state_of(house) == SEEN
    await house.check(feed)
    [room, _] = _tree(house)["faked_restorable"]
    assert (room["since"], room["source"]) == (None, HALL)
    # Gone again: a month from now
    house.entry.options = {"schema": _cleared()}
    await house.check(feed, 30 * DAYS)
    assert _state_of(house) == WAITING


async def test_what_counts_as_a_report() -> None:
    # Arrange
    house, feed = await _gone()

    def scan(minutes: float) -> tuple[bool, bool] | None:
        """Return the state with a packet heard then, in local time."""
        last = (house.now + timedelta(minutes=minutes)).astimezone()
        heard = last.replace(tzinfo=None).isoformat(timespec="seconds")
        _rows(house, {"device_id": ROOM, "status": "new", "last_seen": heard})
        return _state_of(house)

    # Act / Assert: a note about it, and a packet from before, do not
    house.entry.options = {"schema": _cleared() | {"device_comments": {ROOM: "x"}}}
    assert _state_of(house) == WAITING
    assert scan(-10) == WAITING
    # A packet since then does, until a month after it
    house.now += timedelta(days=20)
    assert scan(-1) == SEEN
    house.now += timedelta(days=29)
    assert _state_of(house) == SEEN
    house.now += timedelta(days=1)
    assert _state_of(house) == IS_LOST
    _rows(house, {"device_id": ROOM, "status": "new", "last_seen": ""})
    assert _state_of(house) == IS_LOST
    # So does ramses_rf, but not for one that was removed
    house.entry.options = {"schema": _cleared()}
    house.coordinator.devices = [SimpleNamespace(id=ROOM, _SLUG="THM")]
    assert _state_of(house) == SEEN
    house.coordinator.removed_devices = {ROOM}
    assert _state_of(house) == IS_LOST


@pytest.mark.parametrize(
    ("away", "offered"),
    [
        # A restart of ramses_cc is not the controller that reports it again.
        (30, False),
        (60, True),
        (29 * DAYS, True),
        (30 * DAYS, False),
    ],
)
async def test_a_forgotten_sensor_is_offered_when_it_is_reported_again(
    away: float, offered: bool
) -> None:
    # Arrange: forgotten while it is in its zone as a real one
    house = _House(_placed())
    _with_layout(house)
    feed = house.feed({ROOM: HALL})
    await house.check(feed)
    house.entry.options = {"schema": _cleared(ROOM, _class="THM")}
    await house.check(feed)
    assert _state_of(house) == SEEN
    with patch.object(faking.dt_util, "utcnow", return_value=house.now):
        await ws_faked_forget(house.hass, _Connection(), {"id": 1, "device_id": ROOM})
    await house.check(feed, 2 * 60)
    assert _state_of(house) is None

    # Act: gone for a while, then reported again
    house.now -= timedelta(hours=2)
    house.entry.options = {"schema": _cleared()}
    await house.check(feed, 0)
    await house.check(feed, away)
    assert _state_of(house) is None
    house.entry.options = {"schema": _cleared(ROOM, _class="THM")}
    await house.check(feed, 0)

    # Assert: with the Home Assistant sensor it had, or a real one
    assert _state_of(house) == (SEEN if offered else None)
    assert feed.sources == ({ROOM: HALL} if away < 30 * DAYS else {})
    assert (ROOM in feed.sensors) is (away < 30 * DAYS)


async def test_a_forgotten_sensor_is_offered_when_it_is_heard_again() -> None:
    # Arrange: lost, and then forgotten
    house, feed = await _gone()
    await house.check(feed, 30 * DAYS)
    with patch.object(faking.dt_util, "utcnow", return_value=house.now):
        await ws_faked_forget(house.hass, _Connection(), {"id": 1, "device_id": ROOM})

    # Act / Assert: heard before that does not count
    heard = {"device_id": ROOM, "status": "new"}
    before = (house.now - timedelta(days=1)).isoformat()
    _rows(house, {**heard, "last_seen": before})
    await house.check(feed)
    assert _state_of(house) is None
    _rows(house, {**heard, "last_seen": house.now.isoformat()})
    await house.check(feed)
    assert _state_of(house) == SEEN


def _called(
    house: _House, count: int | None, last: str = "2020-01-01T00:00:00"
) -> None:
    """Put it in the scan: how often it was addressed; it never sends."""
    row = {"device_id": ROOM, "status": "removed", "last_seen": last}
    _rows(house, row if count is None else {**row, "destination_count": count})


async def test_a_controller_that_addresses_it_reports_it() -> None:
    # Arrange: in the scan since before the schema was cleared; the scan
    # does not count a packet that is sent to it as seen
    house, feed = await _gone()
    _called(house, 40)
    await house.check(feed, 20 * DAYS)
    assert _state_of(house) == WAITING

    # Act: the controller sends something to it
    _called(house, 41)
    await house.check(feed)
    called = house.now

    # Assert: it is there to restore, for a month, also over a restart
    assert _state_of(house) == SEEN
    house.store.async_load.return_value = house.store.async_save.await_args.args[0]
    feed = house.feed({})
    with patch.object(faking, "async_track_time_interval"):
        await feed.async_start()
    await house.check(feed, 30 * DAYS - 1)
    assert _state_of(house) == SEEN
    [room, _] = _tree(house)["faked_restorable"]
    assert room["since"] == called.isoformat()
    await house.check(feed)
    assert _state_of(house) == IS_LOST

    # Another packet: from then on a month again
    _called(house, 42)
    await house.check(feed)
    assert _state_of(house) == SEEN


async def test_a_busy_controller_is_not_saved_each_time() -> None:
    # Arrange
    house, feed = await _gone()
    _called(house, 0)
    await house.check(feed)

    # Act: a packet each minute for two hours
    saves = house.store.async_save.await_count
    for count in range(1, 121):
        _called(house, count)
        await house.check(feed)

    # Assert: at once, and then once an hour
    assert _state_of(house) == SEEN
    assert house.store.async_save.await_count - saves == 2


async def test_a_new_count_is_not_a_report() -> None:
    # Arrange: saved by a version that did not count
    house, feed = await _gone()
    _called(house, 40)

    # Act / Assert: the first count, and one that starts again, only count
    await house.check(feed)
    assert _state_of(house) == WAITING
    _called(house, 3)
    await house.check(feed)
    assert _state_of(house) == WAITING
    _called(house, 4)
    await house.check(feed)
    assert _state_of(house) == SEEN
    # No longer in the scan: nothing to go by
    _rows(house)
    await house.check(feed)
    assert _state_of(house) == WAITING
    _called(house, 9)
    await house.check(feed)
    assert _state_of(house) == WAITING


async def test_a_forgotten_sensor_is_offered_when_it_is_addressed_again() -> None:
    # Arrange: addressed, and then forgotten
    house, feed = await _gone()
    for count in (1, 2):
        _called(house, count)
        await house.check(feed)
    assert _state_of(house) == SEEN
    with patch.object(faking.dt_util, "utcnow", return_value=house.now):
        await ws_faked_forget(house.hass, _Connection(), {"id": 1, "device_id": ROOM})
    await house.check(feed, 90)
    assert _state_of(house) is None

    # Act
    _called(house, 3)
    await house.check(feed)
    await house.check(feed)

    # Assert
    assert _state_of(house) == SEEN


async def test_a_sensor_in_the_schema_is_not_counted() -> None:
    # Arrange: in the schema, but as a real one; its controller addresses
    # it all the time
    house = _House(_placed())
    _with_layout(house)
    feed = house.feed({ROOM: HALL})
    await house.check(feed)
    house.entry.options = {"schema": _cleared(ROOM, _class="THM")}
    for count in (1, 2):
        _called(house, count)
        await house.check(feed)
    assert not {"calls", "called"} & feed.sensors[ROOM].keys()

    # Act: gone, without another packet
    house.entry.options = {"schema": _cleared()}
    await house.check(feed)
    await house.check(feed)

    # Assert: those from before do not count
    assert _state_of(house) == WAITING


async def test_ws_discovery_devices_with_what_was_faked() -> None:
    # Arrange: the room sensor is in the scan, the hot water sensor is not
    house, feed = await _gone()
    gone = house.now
    entry = {"device_id": ROOM, "status": "removed", "enabled": False}
    other = {"device_id": VALVE, "status": "accepted", "enabled": True}

    # Act / Assert: nothing to restore yet, and its status is as it was
    rows = _rows(house, {**entry, "last_seen": "2020-01-01T00:00:00"}, other)
    assert rows.keys() == {ROOM, VALVE}
    assert "was_faked" not in rows[VALVE]
    row = rows[ROOM]
    assert (row["was_faked"], row["restorable"]) == (f"{CTL}_00", False)
    assert row["status"] == "removed"
    # Heard since then
    row = _rows(house, {**entry, "last_seen": "2100-01-01T00:00:00"})[ROOM]
    assert (row["status"], row["restorable"]) == ("removed", True)
    # Both lost: the one the scan does not have is in the list too
    house.now += timedelta(days=30)
    rows = _rows(house, {**entry, "last_seen": "2020-01-01T00:00:00"}, other)
    assert {dev: row["status"] for dev, row in rows.items()} == {
        ROOM: "lost",
        VALVE: "accepted",
        WATER: "lost",
    }
    assert (rows[ROOM]["restorable"], rows[ROOM]["enabled"]) == (False, True)
    water = rows[WATER]
    assert (water["was_faked"], water["restorable"]) == (f"{CTL}_HW", False)
    assert (water["likely_type"], water["last_seen"]) == ("DHW", gone.isoformat())
    # Without the sending there is nothing to add
    house.hass.data.pop(faking.DATA_KEY)
    assert _rows(house, other).keys() == {VALVE}


@pytest.mark.parametrize(
    "run", [ws_faked_restore, ws_faked_forget, ws_faked_power_cycled]
)
async def test_restore_and_forget_while_the_feature_is_off(run: Any) -> None:
    # Arrange
    house = _House(_cleared())
    conn = _Connection()
    msg = {"id": 1, "device_id": ROOM, "zone_id": f"{CTL}_00", "source": HALL}
    msg["controller_id"] = CTL

    # Act
    await run(house.hass, conn, msg)

    # Assert
    assert [c for c, _ in conn.errors] == ["not_loaded"]
    assert house.schema == _cleared()
    _with_layout(house)
    assert _tree(house)["faked_restorable"] == []


# What each of the commands needs; they do not look at the rest.
MESSAGE = {
    "id": 1,
    "device_id": ROOM,
    "device_type": "THM",
    "zone_id": f"{CTL}_00",
    "source": "sensor.attic",
}


@pytest.mark.parametrize(
    "run", [ws_faked_add, ws_faked_bind, ws_faked_source, ws_faked_restore]
)
async def test_nothing_changes_while_ramses_cc_is_not_loaded(run: Any) -> None:
    # Arrange: as while ramses_cc reloads
    house = _House(_schema())
    _with_layout(house)
    feed = house.feed({ROOM: HALL})
    house.loaded = []
    conn = _Connection()

    # Act
    await run(house.hass, conn, MESSAGE)

    # Assert
    assert conn.errors == [("not_loaded", "RAMSES RF is not loaded")]
    assert not conn.results
    assert not house.calls()
    assert house.schema == _schema()
    assert feed.sources == {ROOM: HALL}


@pytest.mark.parametrize("run", [ws_faked_source, ws_faked_restore])
async def test_nothing_changes_while_the_sending_is_off(run: Any) -> None:
    # Arrange: the layout is there, the feed is not
    house = _House(_schema())
    _with_layout(house)
    conn = _Connection()

    # Act
    await run(house.hass, conn, MESSAGE)

    # Assert
    assert conn.errors == [("not_loaded", "Ramses Extras is still starting")]
    assert not conn.results
    assert house.schema == _schema()


async def test_feed_saves_the_sensors_only_when_they_change() -> None:
    # Arrange
    house = _House(_placed())
    feed = house.feed({})

    # Act / Assert: also those without a source; then once for a new name
    await house.check(feed)
    await house.check(feed)
    house.store.async_save.assert_awaited_once_with(
        {"sources": {}, "sensors": REMEMBERED}
    )
    house.schema[ROOM]["_name"] = "Hall"
    await house.check(feed)
    assert house.store.async_save.await_count == 2
    assert feed.sensors[ROOM] == {**REMEMBERED[ROOM], "name": "Hall"}


async def test_the_zone_a_sensor_was_in_is_remembered() -> None:
    # Arrange: added, but never bound
    house = _House(_schema())
    feed = house.feed({})

    # Act / Assert: no controller has it, so there is nothing to restore
    await house.check(feed)
    assert feed.restorable({}) == []
    # Bound, and later taken out of its zone: a controller still has it
    house.entry.options = {"schema": _placed()}
    await house.check(feed)
    house.entry.options = {"schema": _schema()}
    await house.check(feed)
    assert [s["zone"] for s in feed.restorable({})] == [f"{CTL}_00", f"{CTL}_HW"]


# ---- A zone that is back without its faked sensor ----------------------


def _with(
    zones: dict[str, Any] | None = None, *, hot_water: bool = False
) -> dict[str, Any]:
    """Return a schema that was cleared, with only these zones back."""
    schema = _cleared()
    schema[CTL]["zones"] = zones or {}
    schema[CTL].pop("stored_hotwater", None)
    if hot_water:
        schema[CTL]["stored_hotwater"] = {"hotwater_valve": "13:000001"}
    return schema


async def _reset(schema: dict[str, Any]) -> tuple[_House, Any]:
    """Return a house whose schema was cleared, and is this one now."""
    house = _House(_placed())
    _with_layout(house)
    feed = house.feed({ROOM: HALL, WATER: HALL})
    await house.check(feed)
    house.entry.options = {"schema": schema}
    return house, feed


def _missing(house: _House) -> list[str]:
    """Return the sensors the panel asks to power cycle a controller for."""
    return [s["id"] for s in _tree(house)["faked_restorable"] if s["missing"]]


async def _power_cycled(house: _House, controller: str = CTL) -> None:
    conn = _Connection()
    with patch.object(faking.dt_util, "utcnow", return_value=house.now):
        msg = {"id": 1, "controller_id": controller}
        await ws_faked_power_cycled(house.hass, conn, msg)
    assert (conn.results, conn.errors) == ([None], [])


async def test_a_zone_misses_its_sensor_5_minutes_after_it_is_back() -> None:
    # Arrange: the controller is back, but none of its zones
    house, feed = await _reset(_with())
    await house.check(feed, 60)
    assert _missing(house) == []

    # Act / Assert: the zone is detected, and then the hot water too
    house.entry.options = {"schema": _with({"00": {}})}
    await house.check(feed)
    assert _missing(house) == []
    house.entry.options = {"schema": _with({"00": {}}, hot_water=True)}
    await house.check(feed, 4)
    assert _missing(house) == []
    await house.check(feed, 1)
    assert _missing(house) == [ROOM]
    await house.check(feed, 4)
    assert _missing(house) == [ROOM, WATER]

    # Gone again: the zone at once, and it starts anew when it is back
    house.entry.options = {"schema": _with()}
    assert _missing(house) == []
    await house.check(feed)
    house.entry.options = {"schema": _with({"00": {}})}
    await house.check(feed, 4)
    assert _missing(house) == []


@pytest.mark.parametrize(
    "zone", [{"sensor": VALVE, "actuators": [VALVE]}, {"sensor": THERMOSTAT}]
)
async def test_missing_also_when_the_zone_has_another_sensor(
    zone: dict[str, Any],
) -> None:
    house, feed = await _reset(_with({"00": zone}))
    await house.check(feed)
    await house.check(feed, 5)
    assert _missing(house) == [ROOM]


async def test_not_missing_once_it_is_detected() -> None:
    # Arrange
    house, feed = await _reset(_with({"00": {}}))
    await house.check(feed)
    await house.check(feed, 5)
    assert _missing(house) == [ROOM]

    # Act: ramses_rf hears it; it is not accepted yet
    heard = house.now.astimezone().replace(tzinfo=None).isoformat()
    _rows(house, {"device_id": ROOM, "status": "new", "last_seen": heard})

    # Assert: at once, not only at the next check
    assert (_missing(house), _state_of(house)) == ([], SEEN)

    # After a restart it is not heard yet, but it still waits to be accepted
    _rows(house)
    waits = {**_with({"00": {}}), "device_comments": {ROOM: "new"}}
    house.entry.options = {"schema": waits}
    assert _missing(house) == []
    await house.check(feed, 10)
    house.entry.options = {"schema": _with({"00": {}})}
    assert _missing(house) == []

    # Accepted, as a real sensor
    house.entry.options = {"schema": _with({"00": {"sensor": ROOM}})}
    await house.check(feed, 10)
    assert _missing(house) == []


async def test_not_missing_when_it_is_lost_forgotten_or_removed() -> None:
    # Arrange
    house, feed = await _reset(_with({"00": {}}, hot_water=True))
    await house.check(feed)
    house.coordinator.removed_devices.add(WATER)
    await house.check(feed, 5)
    assert _missing(house) == [ROOM]

    # Act / Assert
    await house.check(feed, 30 * DAYS)
    assert (_missing(house), _state_of(house)) == ([], IS_LOST)
    house, feed = await _reset(_with({"00": {}}))
    await house.check(feed)
    await house.check(feed, 5)
    await feed.async_forget(ROOM)
    assert _missing(house) == []


async def test_power_cycled_is_for_the_sensors_of_that_controller() -> None:
    # Arrange: one under each of two controllers
    other = "34:000002"
    house = _House(_placed())
    _with_layout(house)
    house.entry.options["schema"][CTL2] = {"zones": {"00": {"sensor": other}}}
    house.entry.options["schema"][other] = {"_class": "RND", "_faked": True}
    feed = house.feed({})
    await house.check(feed)
    house.entry.options = {"schema": {**_with({"00": {}}), CTL2: {"zones": {"00": {}}}}}
    await house.check(feed)
    await house.check(feed, 5)
    assert _missing(house) == [ROOM, other]

    # Act
    await _power_cycled(house, CTL2)

    # Assert
    assert _missing(house) == [ROOM]


async def test_power_cycled_is_not_for_a_zone_that_comes_back_later() -> None:
    # Arrange: the button is pressed before the hot water is back
    house, feed = await _reset(_with({"00": {}}))
    await house.check(feed)
    await house.check(feed, 5)
    await _power_cycled(house)

    # Act
    house.entry.options = {"schema": _with({"00": {}}, hot_water=True)}
    await house.check(feed)
    await house.check(feed, 5)

    # Assert
    assert _missing(house) == [WATER]


async def test_after_a_power_cycle_the_rest_of_the_flow_goes_on() -> None:
    # Arrange
    house, feed = await _reset(_with({"00": {}}))
    await house.check(feed)
    await house.check(feed, 5)

    # Act
    await _power_cycled(house)

    # Assert: not asked again, also over a restart, but not forgotten
    assert (_missing(house), _state_of(house)) == ([], WAITING)
    house.store.async_load.return_value = house.store.async_save.await_args.args[0]
    feed = house.feed({})
    with patch.object(faking, "async_track_time_interval"):
        await feed.async_start()
    await house.check(feed, 60)
    await house.check(feed, 60)
    assert _missing(house) == []
    # Nothing reports it for a month: lost, as always
    await house.check(feed, 30 * DAYS)
    assert _state_of(house) == IS_LOST


@pytest.mark.parametrize("listed", [True, False])
async def test_asks_again_when_it_was_detected_and_is_gone_again(listed: bool) -> None:
    # Arrange: detected after the power cycle: accepted, or only heard
    house, feed = await _reset(_with({"00": {}}))
    await house.check(feed)
    await house.check(feed, 5)
    await _power_cycled(house)
    if listed:
        house.entry.options = {"schema": _cleared(ROOM, _class="THM")}
        await house.check(feed)
    else:
        last = (house.now + timedelta(seconds=30)).astimezone().replace(tzinfo=None)
        _rows(house, {"device_id": ROOM, "last_seen": last.isoformat()})
        await house.check(feed)
        assert _state_of(house) == SEEN

    # Act: another reset; or RAMSES RF reloads, and forgets what it heard
    _rows(house)
    house.entry.options = {"schema": _with({"00": {}})}
    await house.check(feed)
    await house.check(feed, 5)

    # Assert
    assert _missing(house) == [ROOM]
