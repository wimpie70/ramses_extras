"""Tests for the web_panel websocket commands."""

import inspect
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ramses_extras.features.web_panel import (
    websocket_commands,
)

ERR_NOT_FOUND = websocket_commands.ERR_NOT_FOUND
ERR_NOT_LOADED = websocket_commands.ERR_NOT_LOADED
ws_discovery_devices = websocket_commands.ws_discovery_devices
ws_systems_tree = websocket_commands.ws_systems_tree

# Past require_admin and async_response, to the coroutine itself.
ws_weak_signal = inspect.unwrap(websocket_commands.ws_weak_signal)


class _FakeConnection:
    def __init__(self, *, admin: bool = True) -> None:
        self.user = SimpleNamespace(is_admin=admin)
        self.errors: list[tuple[int, str, str]] = []
        self.results: list[tuple[int, dict[str, Any]]] = []

    def send_error(self, msg_id: int, code: str, message: str) -> None:
        self.errors.append((msg_id, code, message))

    def send_result(self, msg_id: int, payload: dict[str, Any]) -> None:
        self.results.append((msg_id, payload))

    def send_message(self, message: Any) -> None:
        self.errors.append((0, "unauthorized", str(message)))


def _hass(coordinator: Any) -> MagicMock:
    """Return a mock hass with one loaded ramses_cc entry."""
    hass = MagicMock()
    entries = []
    if coordinator is not None:
        entries.append(SimpleNamespace(runtime_data=coordinator))
    hass.config_entries.async_loaded_entries.return_value = entries
    return hass


def _coordinator() -> MagicMock:
    coordinator = MagicMock(zones=[], devices=[], entities={})
    coordinator.entry.options = {
        "schema": {"01:145038": {"zones": {"00": {"sensor": "03:000001"}}}}
    }
    coordinator.discovery_manager.metadata = {
        "03:000001": SimpleNamespace(
            weak_signal="RSSI -92", weak_signal_dismissed=False
        )
    }
    coordinator.async_save_client_state = AsyncMock()
    return coordinator


def test_systems_tree() -> None:
    # Arrange
    conn = _FakeConnection()

    # Act
    ws_systems_tree(_hass(_coordinator()), conn, {"id": 1})

    # Assert
    assert not conn.errors
    (msg_id, result) = conn.results[0]
    (system,) = result["systems"]
    assert system["id"] == "01:145038"
    (sensor,) = system["zones"][0]["devices"]
    assert sensor["weak_signal"] == "RSSI -92"


def _scan_entry(device_id: str) -> MagicMock:
    entry = MagicMock()
    entry.to_dict.return_value = {"device_id": device_id, "status": "new"}
    return entry


def test_discovery_devices_sorted() -> None:
    # Arrange
    coordinator = _coordinator()
    coordinator.discovery_manager.get_devices.return_value = [
        _scan_entry("04:000002"),
        _scan_entry("04:000001"),
    ]
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 4})

    # Assert
    (msg_id, result) = conn.results[0]
    assert result["scan_enabled"] is True
    assert [d["device_id"] for d in result["devices"]] == [
        "04:000001",
        "04:000002",
    ]


def test_discovery_devices_scan_off() -> None:
    # Arrange: the passive scan is off in ramses_cc
    coordinator = _coordinator()
    coordinator.discovery_manager = None
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 5})

    # Assert
    assert conn.results == [(5, {"scan_enabled": False, "devices": []})]


@pytest.mark.parametrize("command", ["tree", "devices"])
def test_not_loaded(command: str) -> None:
    # Arrange: no loaded ramses_cc entry
    conn = _FakeConnection()
    handler = ws_systems_tree if command == "tree" else ws_discovery_devices

    # Act
    handler(_hass(None), conn, {"id": 6})

    # Assert
    assert conn.errors[0][1] == ERR_NOT_LOADED
    assert not conn.results


async def test_weak_signal_dismiss() -> None:
    # Arrange
    coordinator = _coordinator()
    meta = coordinator.discovery_manager.metadata["03:000001"]
    conn = _FakeConnection()

    # Act
    await ws_weak_signal(
        _hass(coordinator),
        conn,
        {"id": 2, "device_id": "03:000001", "action": "dismiss"},
    )

    # Assert
    assert conn.results == [(2, {"suppressed": False})]
    assert meta.weak_signal_dismissed is True
    assert meta.weak_signal is None


async def test_weak_signal_unknown_device() -> None:
    # Arrange
    conn = _FakeConnection()

    # Act
    await ws_weak_signal(
        _hass(_coordinator()),
        conn,
        {"id": 3, "device_id": "04:999999", "action": "dismiss"},
    )

    # Assert
    assert conn.errors[0][1] == ERR_NOT_FOUND
    assert not conn.results


def test_discovery_devices_admin_only() -> None:
    # Arrange: a user who is not an administrator
    coordinator = _coordinator()
    conn = _FakeConnection(admin=False)

    # Act / Assert: refused before any device is read
    try:
        ws_discovery_devices(_hass(coordinator), conn, {"id": 7})
    except Exception as err:  # HA raises Unauthorized
        assert type(err).__name__ == "Unauthorized"
    assert not conn.results
    coordinator.discovery_manager.get_devices.assert_not_called()


ws_zone_assign = inspect.unwrap(websocket_commands.ws_zone_assign)


def _assign_msg(**kw: Any) -> dict[str, Any]:
    return {
        "id": 7,
        "device_id": "22:014440",
        "device_type": "THM",
        "controller_id": "01:145038",
        "zone_idx": "01",
    } | kw


async def test_zone_assign_writes_schema() -> None:
    # Arrange
    coordinator = _coordinator()
    hass = _hass(coordinator)
    conn = _FakeConnection()

    # Act
    await ws_zone_assign(hass, conn, _assign_msg())

    # Assert: the new schema is saved in the ramses_cc options
    assert not conn.errors
    (_entry,), kwargs = hass.config_entries.async_update_entry.call_args
    schema = kwargs["options"]["schema"]
    assert schema["01:145038"]["zones"]["01"] == {"sensor": "22:014440"}
    assert schema["22:014440"]["_class"] == "THM"


@pytest.mark.parametrize(
    ("msg", "code"),
    [
        (_assign_msg(controller_id="01:999999"), ERR_NOT_FOUND),
        (_assign_msg(zone_idx="00"), "sensor_taken"),
    ],
)
async def test_zone_assign_refused(msg: dict[str, Any], code: str) -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()

    # Act
    await ws_zone_assign(hass, conn, msg)

    # Assert: nothing saved
    assert conn.errors[0][1] == code
    hass.config_entries.async_update_entry.assert_not_called()


def test_systems_tree_lists_zone_device_types() -> None:
    # Arrange
    conn = _FakeConnection()

    # Act
    ws_systems_tree(_hass(_coordinator()), conn, {"id": 1})

    # Assert
    result = conn.results[0][1]
    types = {t["type"]: t["role"] for t in result["zone_device_types"]}
    assert types["THM"] == "sensor"
    assert types["TRV"] == "actuator"
    assert conn.results[0][1]["gateways"] == []


ws_zone_remove = inspect.unwrap(websocket_commands.ws_zone_remove)
ws_zone_order = inspect.unwrap(websocket_commands.ws_zone_order)
ws_zone_add = inspect.unwrap(websocket_commands.ws_zone_add)
ws_zone_delete = inspect.unwrap(websocket_commands.ws_zone_delete)


async def test_zone_remove_writes_schema() -> None:
    # Arrange: 03:000001 is the sensor of zone 00
    hass = _hass(_coordinator())
    conn = _FakeConnection()

    # Act
    await ws_zone_remove(hass, conn, {"id": 3, "device_id": "03:000001"})

    # Assert
    assert not conn.errors
    (_entry,), kwargs = hass.config_entries.async_update_entry.call_args
    schema = kwargs["options"]["schema"]
    assert schema["01:145038"]["zones"]["00"] == {}
    assert schema["orphans_heat"] == ["03:000001"]


async def test_zone_order_saved_in_layout() -> None:
    # Arrange
    layout = MagicMock()
    layout.async_set_zone_order = AsyncMock()
    hass = _hass(_coordinator())
    conn = _FakeConnection()

    # Act
    msg = {"id": 4, "controller_id": "01:145038", "order": ["01", "00"]}
    with patch.object(websocket_commands, "get_layout", return_value=layout):
        await ws_zone_order(hass, conn, msg)

    # Assert
    layout.async_set_zone_order.assert_awaited_once_with(
        "01:145038",
        ["01", "00"],
    )
    assert conn.results == [(4, {"order": ["01", "00"]})]


def test_systems_tree_in_saved_zone_order() -> None:
    # Arrange: two zones, saved as 01 then 00
    coordinator = _coordinator()
    coordinator.entry.options = {
        "schema": {"01:145038": {"zones": {"00": {}, "01": {}}}}
    }
    layout = MagicMock(spec=["zone_order"])
    layout.zone_order = {"01:145038": ["01", "00"]}
    hass = _hass(coordinator)
    hass.data = {}
    conn = _FakeConnection()

    # Act
    with patch.object(websocket_commands, "get_layout", return_value=layout):
        ws_systems_tree(hass, conn, {"id": 1})

    # Assert
    (system,) = conn.results[0][1]["systems"]
    assert [z["index"] for z in system["zones"]] == ["01", "00"]


async def test_zone_add_writes_empty_zone() -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {
        "id": 5,
        "controller_id": "01:145038",
        "zone_idx": "03",
        "zone_class": "radiator_valve",
    }

    # Act
    await ws_zone_add(hass, conn, msg)

    # Assert: the empty zone is saved; the existing one is kept
    assert not conn.errors
    (_entry,), kwargs = hass.config_entries.async_update_entry.call_args
    zones = kwargs["options"]["schema"]["01:145038"]["zones"]
    assert zones["03"] == {"class": "radiator_valve"}
    assert zones["00"] == {"sensor": "03:000001"}


@pytest.mark.parametrize(
    ("controller", "idx", "code"),
    [
        ("01:999999", "03", ERR_NOT_FOUND),
        ("01:145038", "00", "zone_exists"),
        ("01:145038", "ZZ", "invalid_zone"),
    ],
)
async def test_zone_add_refused(controller: str, idx: str, code: str) -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {"id": 6, "controller_id": controller, "zone_idx": idx}

    # Act
    await ws_zone_add(hass, conn, msg)

    # Assert
    assert [e[1] for e in conn.errors] == [code]
    hass.config_entries.async_update_entry.assert_not_called()


def test_systems_tree_lists_zone_classes() -> None:
    # Arrange
    conn = _FakeConnection()

    # Act
    ws_systems_tree(_hass(_coordinator()), conn, {"id": 1})

    # Assert
    classes = [c["class"] for c in conn.results[0][1]["zone_classes"]]
    assert "radiator_valve" in classes


async def test_zone_delete_orphans_devices() -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {"id": 7, "controller_id": "01:145038", "zone_idx": "00"}

    # Act
    await ws_zone_delete(hass, conn, msg)

    # Assert
    assert not conn.errors
    _args, kwargs = hass.config_entries.async_update_entry.call_args
    schema = kwargs["options"]["schema"]
    assert "00" not in schema["01:145038"]["zones"]
    assert "03:000001" in schema["orphans_heat"]


@pytest.mark.parametrize(
    ("ctl", "idx", "code"),
    [
        ("01:999999", "00", ERR_NOT_FOUND),
        ("01:145038", "05", "no_such_zone"),
    ],
)
async def test_zone_delete_refused(ctl: str, idx: str, code: str) -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {"id": 8, "controller_id": ctl, "zone_idx": idx}

    # Act
    await ws_zone_delete(hass, conn, msg)

    # Assert
    assert [e[1] for e in conn.errors] == [code]
    hass.config_entries.async_update_entry.assert_not_called()
