"""Tests for the ramses_rf_ui websocket commands."""

import inspect
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import Unauthorized

from custom_components.ramses_extras.const import AVAILABLE_FEATURES
from custom_components.ramses_extras.features.ramses_rf_ui import (
    layout as layout_mod,
)
from custom_components.ramses_extras.features.ramses_rf_ui import (
    websocket_commands,
)
from custom_components.ramses_extras.features.ramses_rf_ui.const import (
    RAMSES_RF_UI_WEBSOCKET_COMMANDS,
)

LAYOUT_DATA_KEY = layout_mod.DATA_KEY
PanelLayout = layout_mod.PanelLayout


def _patch_debugger_tree_provider():
    """Patch the registry as if the debugger feature definition is loaded."""
    from custom_components.ramses_extras.features.ramses_debugger.systems_tree import (
        systems_tree_status,
    )

    return patch.object(
        websocket_commands.extras_registry,
        "get_systems_tree_providers",
        return_value=[
            {"feature_id": "ramses_debugger", "provider": systems_tree_status}
        ],
    )


def _patch_heating_tree_provider():
    """Patch the registry as if the heating feature definition is loaded."""
    from custom_components.ramses_extras.features.heating_control.systems_tree import (
        heating_status,
    )

    return patch.object(
        websocket_commands.extras_registry,
        "get_systems_tree_providers",
        return_value=[
            {
                "feature_id": "heating_control",
                "provider": heating_status,
                "disabled": {"heating_enabled": False, "schedules": None},
            }
        ],
    )


ERR_NOT_FOUND = websocket_commands.ERR_NOT_FOUND
ERR_NOT_LOADED = websocket_commands.ERR_NOT_LOADED
ws_discovery_devices = websocket_commands.ws_discovery_devices
ws_zone_use_name = websocket_commands.ws_zone_use_name
ws_set_main_tcs = websocket_commands.ws_set_main_tcs
ws_device_owner = websocket_commands.ws_device_owner
ws_systems_tree = websocket_commands.ws_systems_tree

# Past require_admin and async_response, to the coroutine itself.
ws_weak_signal = inspect.unwrap(websocket_commands.ws_weak_signal)
ws_keep_device = inspect.unwrap(websocket_commands.ws_keep_device)


class _FakeConnection:
    def __init__(self, *, admin: bool = True) -> None:
        self.user = SimpleNamespace(is_admin=admin)
        self.errors: list[tuple[int, str, str]] = []
        self.results: list[tuple[int, dict[str, Any]]] = []
        self.subscriptions: dict[int, Any] = {}

    def context(self, msg: dict[str, Any]) -> None:
        return None

    def send_error(self, msg_id: int, code: str, message: str) -> None:
        self.errors.append((msg_id, code, message))

    def send_result(self, msg_id: int, payload: Any = None) -> None:
        self.results.append((msg_id, payload))

    def send_message(self, message: Any) -> None:
        self.errors.append((0, "unauthorized", str(message)))


def _hass(coordinator: Any) -> MagicMock:
    """Return a mock hass with one loaded ramses_cc entry."""
    hass = MagicMock()
    # The feature is running: it has its layout in hass.data.
    layout = PanelLayout.__new__(PanelLayout)
    layout.zone_order = {}
    layout.device_order = {}
    layout.manual_devices = set()
    layout.device_origin = {}
    layout.device_changes = {}
    layout._store = MagicMock(async_save=AsyncMock())
    hass.data = {LAYOUT_DATA_KEY: layout}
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


@pytest.mark.parametrize("admin", [True, False])
def test_systems_tree_gateways_only_for_administrators(admin: bool) -> None:
    # Arrange
    coordinator = _coordinator()
    coordinator.get_pool_child_status.return_value = [
        {"hgi_id": "18:109940", "port_name": "mqtt://me:secret@broker"}
    ]
    conn = _FakeConnection(admin=admin)

    # Act
    ws_systems_tree(_hass(coordinator), conn, {"id": 1})

    # Assert: for others there is nothing of it anywhere in the tree
    tree = conn.results[0][1]
    assert ("gateways" in tree) is admin
    assert ("18:109940" in str(tree)) is admin
    assert ("broker" in str(tree)) is admin
    assert "secret" not in str(tree)
    if admin:
        (gwy,) = tree["gateways"]
        assert gwy["transport"] == "mqtt"
        assert gwy["pool"]["port_name"] == "mqtt://***@broker"


def test_systems_tree_includes_panel_contribution_manifests() -> None:
    # Arrange
    manifests = [{"feature_id": "ramses_debugger", "module": "panel-contribution.js"}]
    conn = _FakeConnection()
    hass = _hass(_coordinator())
    hass.data["ramses_extras"] = {"enabled_features": {"ramses_debugger": True}}

    # Act
    with patch.object(
        websocket_commands.extras_registry,
        "get_panel_contributions",
        return_value=manifests,
    ):
        ws_systems_tree(hass, conn, {"id": 1})

    # Assert
    assert conn.results[0][1]["panel_contributions"] == manifests


def test_systems_tree_omits_panel_contributions_of_disabled_features() -> None:
    # Arrange
    manifests = [{"feature_id": "ramses_debugger", "module": "panel-contribution.js"}]
    conn = _FakeConnection()

    # Act
    with patch.object(
        websocket_commands.extras_registry,
        "get_panel_contributions",
        return_value=manifests,
    ):
        ws_systems_tree(_hass(_coordinator()), conn, {"id": 1})

    # Assert
    assert conn.results[0][1]["panel_contributions"] == []


def test_systems_tree_includes_panel_settings_metadata() -> None:
    metadata = [
        {
            "feature_id": "humidity_control",
            "icon": "M12 3s6 6.5 6 11a6 6 0 0 1-12 0",
        }
    ]
    conn = _FakeConnection()
    with patch.object(
        websocket_commands.extras_registry,
        "get_panel_settings",
        return_value=metadata,
    ):
        ws_systems_tree(_hass(_coordinator()), conn, {"id": 1})
    assert conn.results[0][1]["panel_settings"] == metadata


def test_systems_tree_includes_panel_example_manifests() -> None:
    manifests = [
        {
            "feature_id": "humidity_control",
            "module": "panel-example.js",
            "order": 30,
            "requires_fan": True,
        }
    ]
    conn = _FakeConnection()
    with patch.object(
        websocket_commands.extras_registry,
        "get_panel_examples",
        return_value=manifests,
    ):
        ws_systems_tree(_hass(_coordinator()), conn, {"id": 1})
    assert conn.results[0][1]["panel_examples"] == manifests


def test_gateway_packets_only_for_administrators() -> None:
    coordinator = _coordinator()
    conn = _FakeConnection(admin=False)

    with (
        patch.object(websocket_commands, "async_track_time_interval") as track,
        pytest.raises(Unauthorized),
    ):
        websocket_commands.ws_gateway_packets(_hass(coordinator), conn, {"id": 1})

    assert conn.results == []
    assert conn.subscriptions == {}
    track.assert_not_called()


def test_gateway_packets_tells_which_gateways_received() -> None:
    # Arrange: the first gateway is in the pool twice (USB and MQTT)
    def pool(first: int, first_mqtt: int, second: int) -> list[dict[str, Any]]:
        return [
            {"hgi_id": "18:000001", "pkts_received": first, "port_name": "COM1"},
            {"hgi_id": "18:000001", "pkts_received": first_mqtt},
            {"hgi_id": "18:000002", "pkts_received": second},
            {"hgi_id": None, "pkts_received": 9},
        ]

    coordinator = _coordinator()
    coordinator.get_pool_child_status.return_value = pool(5, 5, 7)
    hass = _hass(coordinator)
    conn = _FakeConnection()
    conn.send_message = MagicMock()  # type: ignore[method-assign]
    stop = MagicMock()

    def received(status: Any) -> Any:
        """Return the gateways told about at the next check, else None."""
        coordinator.get_pool_child_status.return_value = status
        conn.send_message.reset_mock()
        check(None)
        if not conn.send_message.called:
            return None
        message = conn.send_message.call_args.args[0]
        assert message["id"] == 1
        assert set(message["event"]) == {"gateways"}
        return message["event"]["gateways"]

    # Act
    with patch.object(
        websocket_commands, "async_track_time_interval", return_value=stop
    ) as track:
        websocket_commands.ws_gateway_packets(hass, conn, {"id": 1})
    check = track.call_args.args[1]

    # Assert
    assert not conn.errors
    assert conn.results == [(1, None)]
    assert conn.subscriptions == {1: stop}
    assert received(pool(5, 5, 7)) is None
    assert received(pool(5, 6, 7)) == ["18:000001"]
    assert received(pool(6, 6, 8)) == ["18:000001", "18:000002"]
    # ramses_cc reloads: gone, back at 0, then a first packet
    entries = hass.config_entries.async_loaded_entries
    loaded, entries.return_value = entries.return_value, []
    assert received(pool(6, 6, 8)) is None
    entries.return_value = loaded
    assert received(pool(0, 0, 0)) is None
    assert received(pool(0, 0, 1)) == ["18:000002"]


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


def test_systems_tree_autoclears_stale_manual_mark() -> None:
    # Arrange: a device back in zone 00, where discovery had put it
    coordinator = MagicMock(zones=[], devices=[], entities={})
    coordinator.entry.options = {
        "schema": {
            "01:145038": {
                "zones": {
                    "00": {
                        "sensor": "04:000009",
                        "actuators": ["04:000009"],
                    }
                }
            },
            "device_comments": {
                "04:000009": "Likely TRV. bound to 01:145038. zone 00."
            },
        }
    }
    coordinator.discovery_manager.metadata = {}
    hass = _hass(coordinator)
    hass.async_create_task = lambda coro: coro.close()  # schedule + no warning
    layout = hass.data[LAYOUT_DATA_KEY]
    layout.manual_devices = {"04:000009"}
    layout.device_origin = {"04:000009": "00"}
    conn = _FakeConnection()

    # Act
    ws_systems_tree(hass, conn, {"id": 9})

    # Assert: the stale mark is gone and the device is not marked in the tree
    assert not conn.errors
    assert layout.manual_devices == set()
    (_, result) = conn.results[0]
    (system,) = result["systems"]
    (dev,) = system["zones"][0]["devices"]
    assert dev["manual"] is False


def _scan_entry(device_id: str) -> MagicMock:
    entry = MagicMock()
    entry.to_dict.return_value = {"device_id": device_id, "status": "new"}
    return entry


def test_scan_zone_evidence_has_the_controller_when_it_is_one() -> None:
    # Arrange: bound to a controller, to nothing yet, to a gateway, and
    # without a zone
    coordinator = MagicMock()
    entries = []
    for number, bound, zone in [
        (1, "01:145038", "3"),
        (2, None, "03"),
        (3, "18:000001", "03"),
        (4, "01:145038", None),
    ]:
        entry = MagicMock()
        entry.to_dict.return_value = {
            "device_id": f"04:00000{number}",
            "scan_bound_to": bound,
            "scan_zone_index": zone,
        }
        entries.append(entry)
    coordinator.discovery_manager.get_devices.return_value = entries

    # Act / Assert
    assert websocket_commands._scan_zone_evidence(coordinator) == {
        "04:000001": "01:145038_03",
        "04:000002": "03",
        "04:000003": "03",
    }


def test_systems_tree_autoclears_on_scan_evidence() -> None:
    # Arrange: the device sits in zone 00.  Its comment names zone 02
    # (rewritten by an earlier move) and no origin was captured — without
    # scan evidence the mark would stay — but the scan engine's metadata
    # carries the pure RF evidence "00".
    coordinator = MagicMock(zones=[], devices=[], entities={})
    coordinator.entry.options = {
        "schema": {
            "01:145038": {
                "zones": {
                    "00": {
                        "sensor": "04:000009",
                        "actuators": ["04:000009"],
                    }
                }
            },
            "device_comments": {
                "04:000009": "Likely TRV. bound to 01:145038. zone 02."
            },
        }
    }
    entry = MagicMock()
    entry.to_dict.return_value = {
        "device_id": "04:000009",
        "status": "accepted",
        "scan_zone_index": "00",
    }
    coordinator.discovery_manager.get_devices.return_value = [entry]
    coordinator.discovery_manager.metadata = {}
    hass = _hass(coordinator)
    hass.async_create_task = lambda coro: coro.close()  # schedule + no warning
    layout = hass.data[LAYOUT_DATA_KEY]
    layout.manual_devices = {"04:000009"}
    conn = _FakeConnection()

    # Act
    ws_systems_tree(hass, conn, {"id": 9})

    # Assert: the scan evidence decides over the rewritten comment
    assert not conn.errors
    assert layout.manual_devices == set()


def test_systems_tree_scan_evidence_never_erases_a_real_deviation() -> None:
    # Arrange: the device sits in zone 03, but the scan evidence says
    # discovery inferred zone 00 — a genuine manual deviation
    coordinator = MagicMock(zones=[], devices=[], entities={})
    coordinator.entry.options = {
        "schema": {
            "01:145038": {
                "zones": {
                    "03": {
                        "sensor": "04:000009",
                        "actuators": ["04:000009"],
                    }
                }
            },
            "device_comments": {
                "04:000009": "Likely TRV. bound to 01:145038. zone 03."
            },
        }
    }
    entry = MagicMock()
    entry.to_dict.return_value = {
        "device_id": "04:000009",
        "status": "accepted",
        "scan_zone_index": "00",
    }
    coordinator.discovery_manager.get_devices.return_value = [entry]
    coordinator.discovery_manager.metadata = {}
    hass = _hass(coordinator)
    hass.async_create_task = lambda coro: coro.close()  # schedule + no warning
    layout = hass.data[LAYOUT_DATA_KEY]
    layout.manual_devices = {"04:000009"}
    conn = _FakeConnection()

    # Act
    ws_systems_tree(hass, conn, {"id": 9})

    # Assert: the comment would agree (03), but the scan evidence rules —
    # the device deviates from discovery, so the mark stays
    assert not conn.errors
    assert layout.manual_devices == {"04:000009"}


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


def test_discovery_devices_name_the_controllers_in_the_schema() -> None:
    # Arrange: one in the schema, one that was only heard
    coordinator = _coordinator()
    coordinator.discovery_manager.get_devices.return_value = [
        _scan_entry("01:000009"),
    ]
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 4})

    # Assert: the panel can tell which controller has to be accepted first
    (_, result) = conn.results[0]
    assert result["controllers"] == ["01:145038"]


def test_discovery_devices_name_the_main_controller() -> None:
    # Arrange: none in the schema, one that runs
    coordinator = _coordinator()
    coordinator.client.tcs.id = "01:145038"
    coordinator.discovery_manager.get_devices.return_value = []

    def answer() -> Any:
        """Return which one the panel is told."""
        conn = _FakeConnection()
        ws_discovery_devices(_hass(coordinator), conn, {"id": 4})
        return conn.results[0][1]["main_controller"]

    # Act / Assert: as ramses_cc takes it, for a device it is not sure of
    assert answer() == "01:145038"
    coordinator.entry.options["schema"]["main_tcs"] = "01:000009"
    assert answer() == "01:000009"
    # RAMSES RF is not running yet, and the schema has none.
    del coordinator.entry.options["schema"]["main_tcs"]
    coordinator.client = None
    assert answer() is None


def _note_entry(zone_id: str, note: str) -> MagicMock:
    entry = MagicMock()
    entry.to_dict.return_value = {
        "device_id": zone_id,
        "status": "new",
        "name_mismatch": note,
    }
    return entry


def test_discovery_devices_leave_out_zone_ids() -> None:
    # Arrange: ramses_cc keeps a name note under the zone id
    coordinator = _coordinator()
    coordinator.discovery_manager.get_devices.return_value = [
        _scan_entry("04:000001"),
        _note_entry("01:145038_00", "schema=Office, controller=Hall"),
    ]
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 4})

    # Assert: only the real device is listed
    (_, result) = conn.results[0]
    assert [d["device_id"] for d in result["devices"]] == ["04:000001"]


def test_systems_tree_shows_zone_name_mismatch() -> None:
    # Arrange
    coordinator = _coordinator()
    coordinator.discovery_manager.get_devices.return_value = [
        _note_entry("01:145038_00", "schema=Office, controller=Hall"),
    ]
    conn = _FakeConnection()

    # Act
    ws_systems_tree(_hass(coordinator), conn, {"id": 3})

    # Assert: the zone carries both names
    (_, result) = conn.results[0]
    zone = result["systems"][0]["zones"][0]
    assert zone["name_mismatch"] == {"schema": "Office", "controller": "Hall"}


def test_systems_tree_include_runtime_adds_learned_zones() -> None:
    # Arrange: ramses_rf has a zone 05 the schema does not
    coordinator = _coordinator()
    coordinator.zones = [
        SimpleNamespace(
            tcs=SimpleNamespace(id="01:145038"),
            index="05",
            sensor=None,
            actuators=[],
        )
    ]
    conn = _FakeConnection()

    # Act
    hass = _hass(coordinator)
    ws_systems_tree(hass, conn, {"id": 30})
    ws_systems_tree(hass, conn, {"id": 31, "include_runtime": True})

    # Assert: only the second, asked-for tree has it, as learned
    plain, learned = (r for _, r in conn.results)
    assert [z["index"] for z in plain["systems"][0]["zones"]] == ["00"]
    zones = learned["systems"][0]["zones"]
    assert [(z["index"], z["learned"]) for z in zones] == [
        ("00", False),
        ("05", True),
    ]


def test_discovery_devices_report_a_foreign_gateway() -> None:
    # Arrange: the schema is "me", the gateway "HomeG"
    coordinator = _coordinator()
    schema = coordinator.entry.options["schema"]
    schema["_owner"] = "me"
    schema["18:109940"] = {"_class": "HGI", "_owner": "HomeG"}
    coordinator.discovery_manager.get_devices.return_value = []
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 33})

    # Assert: the panel can say why nothing is detected
    (_, result) = conn.results[0]
    (foreign,) = result["foreign_gateways"]
    assert foreign == {"id": "18:109940", "owner": "HomeG"}


@pytest.mark.parametrize(
    ("active", "pool", "owner", "other", "adoptable"),
    [
        ("18:149488", [], "me", True, []),
        ("18:109940", [], "me", False, []),
        # a second gateway, on USB, that the schema does not have yet
        ("18:109940", ["18:109940", "18:149488"], "me", True, []),
        ("18:109940", ["18:109940"], "HomeG", False, ["HomeG"]),
        # ramses_cc is starting: nothing runs yet
        (None, [], "HomeG", False, ["HomeG"]),
    ],
)
def test_discovery_devices_tell_how_to_repair_a_foreign_gateway(
    active: str | None,
    pool: list[str],
    owner: str,
    other: bool,
    adoptable: list[str],
) -> None:
    # Arrange: the gateway is "HomeG", the controller has `owner`
    coordinator = _coordinator()
    coordinator.active_hgi_id = active
    coordinator.get_pool_child_status.return_value = [
        {"hgi_id": gwy_id} for gwy_id in pool
    ]
    schema = coordinator.entry.options["schema"]
    schema["_owner"] = "me"
    schema["18:109940"] = {"_class": "HGI", "_owner": "HomeG"}
    schema["01:145038"]["_owner"] = owner
    coordinator.discovery_manager.get_devices.return_value = []
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 34})

    # Assert
    (_, result) = conn.results[0]
    assert result["other_gateway"] is other
    assert result["adoptable_owners"] == adoptable


def test_discovery_devices_without_a_gateway_pool() -> None:
    # Arrange: a ramses_cc that cannot tell what is in the pool
    coordinator = _coordinator()
    del coordinator.get_pool_child_status
    coordinator.active_hgi_id = "18:149488"
    schema = coordinator.entry.options["schema"]
    schema["18:109940"] = {"_class": "HGI", "_owner": "HomeG"}
    coordinator.discovery_manager.get_devices.return_value = []
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 35})

    # Assert: the foreign gateway is told, the active one is the other
    (_, result) = conn.results[0]
    assert [g["id"] for g in result["foreign_gateways"]] == ["18:109940"]
    assert result["other_gateway"] is True


def test_discovery_devices_without_a_schema_owner() -> None:
    # Arrange: the schema has no own owner yet
    coordinator = _coordinator()
    coordinator.discovery_manager.get_devices.return_value = []
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 32})

    # Assert: reported as "me", the owner ramses_cc then applies
    (_, result) = conn.results[0]
    assert result["root_owner"] == "me"


def test_discovery_devices_scan_off() -> None:
    # Arrange: the passive scan is off in ramses_cc
    coordinator = _coordinator()
    coordinator.discovery_manager = None
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 5})

    # Assert
    (_, result) = conn.results[0]
    settings = result.pop("settings")
    assert result == {"scan_enabled": False, "devices": []}
    assert settings["scan_interval"] == 60


@pytest.mark.parametrize("scan", [True, False])
@pytest.mark.parametrize(
    ("options", "expected"),
    [
        # Nothing saved yet: what ramses_cc then does.
        ({}, (60, True, 7)),
        ({"packet_log": {}}, (60, True, 7)),
        ({"packet_log": None}, (60, True, 7)),
        (
            {
                "scan_interval": 120,
                "packet_log": {
                    "enabled": False,
                    "packet_log_retention_days": 14,
                    "packet_log_path": "/config/secret_path",
                },
            },
            (120, False, 14),
        ),
    ],
)
def test_discovery_devices_settings(
    options: dict[str, Any], expected: tuple[int, bool, int], scan: bool
) -> None:
    # Arrange: the options also hold the login of the MQTT broker
    coordinator = _coordinator()
    coordinator.entry.options |= {
        "serial_port": {"port_name": "mqtt://user:secret@broker:1883"},
        **options,
    }
    coordinator.discovery_manager.get_devices.return_value = []
    if not scan:
        coordinator.discovery_manager = None
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 6})

    # Assert: only the values the list of the settings shows
    (_, result) = conn.results[0]
    assert result["settings"] == dict(
        zip(
            ("scan_interval", "packet_log", "packet_log_days"),
            expected,
            strict=True,
        )
    )
    assert "secret" not in str(result)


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


async def test_keep_device() -> None:
    # Arrange
    coordinator = _coordinator()
    coordinator.entry.options = {"schema": {"03:000001": {}}}
    meta = SimpleNamespace(status="lost", orphaned="not seen", set_status=MagicMock())
    coordinator.discovery_manager.metadata = {"03:000001": meta}
    coordinator.discovery_manager.days_to_keep.return_value = 9
    conn = _FakeConnection()

    # Act
    await ws_keep_device(_hass(coordinator), conn, {"id": 2, "device_id": "03:000001"})

    # Assert
    assert conn.results == [(2, None)]
    assert coordinator.options == {"schema": {"03:000001": {"_suppress_not_seen": 9}}}


@pytest.mark.parametrize("why", ["not loaded", "unknown", "too old"])
async def test_keep_device_refused(why: str) -> None:
    # Arrange
    coordinator = _coordinator()
    coordinator.entry.options = {"schema": {"03:000001": {}}}
    if why == "too old":
        del coordinator.discovery_manager.days_to_keep
    conn = _FakeConnection()

    # Act
    await ws_keep_device(
        _hass(None if why == "not loaded" else coordinator),
        conn,
        {"id": 3, "device_id": "04:999999" if why == "unknown" else "03:000001"},
    )

    # Assert
    code = {
        "not loaded": ERR_NOT_LOADED,
        "unknown": ERR_NOT_FOUND,
        "too old": websocket_commands.ERR_CC_TOO_OLD,
    }[why]
    assert [error[1] for error in conn.errors] == [code]
    assert not conn.results


def test_keep_device_only_for_administrators() -> None:
    conn = _FakeConnection(admin=False)
    with pytest.raises(Unauthorized):
        websocket_commands.ws_keep_device(
            _hass(_coordinator()), conn, {"id": 1, "device_id": "03:000001"}
        )
    assert not conn.results


@pytest.mark.parametrize("able", [True, False])
def test_discovery_devices_tells_whether_one_can_be_kept(able: bool) -> None:
    # Arrange
    coordinator = _coordinator()
    coordinator.discovery_manager.get_devices.return_value = []
    if not able:
        del coordinator.discovery_manager.days_to_keep
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 1})

    # Assert
    assert conn.results[0][1]["can_keep"] is able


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


async def test_zone_assign_without_a_change_saves_nothing() -> None:
    # Arrange: put it in the zone once
    coordinator = _coordinator()
    hass = _hass(coordinator)
    await ws_zone_assign(hass, _FakeConnection(), _assign_msg())
    (_entry,), kwargs = hass.config_entries.async_update_entry.call_args
    schema = kwargs["options"]["schema"]
    coordinator.entry.options = kwargs["options"]
    hass.config_entries.async_update_entry.reset_mock()
    hass.data[LAYOUT_DATA_KEY].manual_devices.clear()
    conn = _FakeConnection()

    # Act: Save again
    await ws_zone_assign(hass, conn, _assign_msg())

    # Assert: answered, no write (so no reload) and no M mark
    assert conn.results[0][1] == {"schema": schema}
    hass.config_entries.async_update_entry.assert_not_called()
    assert not hass.data[LAYOUT_DATA_KEY].manual_devices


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
ws_zone_rename = inspect.unwrap(websocket_commands.ws_zone_rename)
ws_device_name = inspect.unwrap(websocket_commands.ws_device_name)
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


async def test_discovery_place_follows_each_move() -> None:
    # Arrange: two controllers; the scan never saw where the device is
    coordinator = _coordinator()
    coordinator.entry.options["schema"]["01:000002"] = {"zones": {"05": {}}}
    coordinator.discovery_manager.get_devices.return_value = [_scan_entry("04:000001")]
    hass = _hass(coordinator)

    def save(entry: Any, *, options: dict[str, Any]) -> None:
        entry.options = options

    hass.config_entries.async_update_entry.side_effect = save

    async def place_after(handler: Any, msg: dict[str, Any]) -> tuple[Any, Any]:
        conn = _FakeConnection()
        await handler(hass, conn, msg)
        assert not conn.errors
        ws_discovery_devices(hass, conn, {"id": 20})
        (device,) = conn.results[-1][1]["devices"]
        return device["schema_bound_to"], device["schema_zone_index"]

    def to(controller_id: str, zone_idx: str) -> dict[str, Any]:
        return _assign_msg(
            device_id="04:000001",
            device_type="TRV",
            controller_id=controller_id,
            zone_idx=zone_idx,
        )

    # Act / Assert: put in a zone, another zone, another controller, out
    place = await place_after(ws_zone_assign, to("01:145038", "00"))
    assert place == ("01:145038", "00")
    place = await place_after(ws_zone_assign, to("01:145038", "01"))
    assert place == ("01:145038", "01")
    place = await place_after(ws_zone_assign, to("01:000002", "05"))
    assert place == ("01:000002", "05")
    place = await place_after(ws_zone_remove, {"id": 3, "device_id": "04:000001"})
    assert place == (None, None)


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
    layout = MagicMock(
        spec=[
            "zone_order",
            "device_order",
            "mark_tree",
            "autoclear_manual_devices",
        ]
    )
    layout.autoclear_manual_devices.return_value = set()
    layout.zone_order = {"01:145038": ["01", "00"]}
    layout.device_order = {}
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


async def test_zone_add_with_a_name() -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {
        "id": 5,
        "controller_id": "01:145038",
        "zone_idx": "03",
        "zone_name": "Hall",
    }

    # Act
    await ws_zone_add(hass, conn, msg)

    # Assert
    assert not conn.errors
    (_entry,), kwargs = hass.config_entries.async_update_entry.call_args
    zones = kwargs["options"]["schema"]["01:145038"]["zones"]
    assert zones["03"] == {"_name": "Hall"}


@pytest.mark.parametrize("device", ["03:000001", "01:145038"])
async def test_device_name_is_written_as_the_schema_name(
    device: str,
) -> None:
    # Arrange: a sensor and a controller, both in the schema
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {"id": 8, "device_id": device, "name": " Hall "}
    coordinator = hass.config_entries.async_loaded_entries()[0].runtime_data
    schema = coordinator.entry.options["schema"]
    schema.setdefault("03:000001", {"_class": "THM"})

    # Act
    await ws_device_name(hass, conn, msg)

    # Assert: `_name` is on the device's own entry, and it is marked M
    assert not conn.errors
    (_entry,), kwargs = hass.config_entries.async_update_entry.call_args
    assert kwargs["options"]["schema"][device]["_name"] == "Hall"
    assert device in hass.data[LAYOUT_DATA_KEY].manual_devices


async def test_a_name_the_schema_already_has_is_not_written() -> None:
    # Arrange: zone 00 and the controller already have these names
    coordinator = _coordinator()
    ctl = {"_name": "Main", "zones": {"00": {"_name": "Hall"}}}
    coordinator.entry.options = {"schema": {"01:145038": ctl}}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    rename = {
        "id": 2,
        "controller_id": "01:145038",
        "zone_idx": "00",
        "name": "Hall",
    }

    # Act
    await ws_device_name(
        hass, conn, {"id": 1, "device_id": "01:145038", "name": "Main"}
    )
    await ws_zone_rename(hass, conn, rename)

    # Assert: answered, but the schema is not rewritten (no reload)
    assert not conn.errors
    assert [m for m, _ in conn.results] == [1, 2]
    hass.config_entries.async_update_entry.assert_not_called()


async def test_device_name_refused_for_an_unknown_device() -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {"id": 9, "device_id": "04:999999", "name": "A"}

    # Act
    await ws_device_name(hass, conn, msg)

    # Assert
    assert [e[1] for e in conn.errors] == [ERR_NOT_FOUND]
    hass.config_entries.async_update_entry.assert_not_called()


async def test_zone_rename_names_a_zone_without_devices() -> None:
    # Arrange: an empty zone 05 next to zone 00
    coordinator = _coordinator()
    coordinator.entry.options = {
        "schema": {"01:145038": {"zones": {"00": {}, "05": {}}}}
    }
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {
        "id": 6,
        "controller_id": "01:145038",
        "zone_idx": "5",
        "name": " Garage ",
    }

    # Act
    await ws_zone_rename(hass, conn, msg)

    # Assert: only zone 05 is named
    assert not conn.errors
    (_entry,), kwargs = hass.config_entries.async_update_entry.call_args
    zones = kwargs["options"]["schema"]["01:145038"]["zones"]
    assert zones == {"00": {}, "05": {"_name": "Garage"}}


async def test_zone_rename_with_a_blank_name_removes_it() -> None:
    # Arrange: zone 05 has a schema name
    coordinator = _coordinator()
    coordinator.entry.options = {
        "schema": {"01:145038": {"zones": {"05": {"_name": "Garage"}}}}
    }
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {
        "id": 6,
        "controller_id": "01:145038",
        "zone_idx": "5",
        "name": "  ",
    }

    # Act
    await ws_zone_rename(hass, conn, msg)

    # Assert: no error, and the zone is saved without its name
    assert not conn.errors
    (_entry,), kwargs = hass.config_entries.async_update_entry.call_args
    zones = kwargs["options"]["schema"]["01:145038"]["zones"]
    assert zones == {"05": {}}


@pytest.mark.parametrize(
    ("controller", "idx", "name", "code"),
    [
        ("01:999999", "00", "A", ERR_NOT_FOUND),
        ("01:145038", "09", "A", "no_such_zone"),
    ],
)
async def test_zone_rename_refused(
    controller: str, idx: str, name: str, code: str
) -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {
        "id": 7,
        "controller_id": controller,
        "zone_idx": idx,
        "name": name,
    }

    # Act
    await ws_zone_rename(hass, conn, msg)

    # Assert
    assert [e[1] for e in conn.errors] == [code]
    hass.config_entries.async_update_entry.assert_not_called()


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


async def test_zone_use_name_takes_the_name_the_controller_has() -> None:
    # Arrange: the controller calls zone 00 "Hall"
    coordinator = _coordinator()
    coordinator.discovery_manager.get_devices.return_value = [
        _note_entry("01:145038_00", "schema=Office, controller=Hall"),
    ]
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {"id": 11, "controller_id": "01:145038", "zone_idx": "00"}

    # Act
    await inspect.unwrap(ws_zone_use_name)(hass, conn, msg)

    # Assert: the schema _name is the controller's
    assert not conn.errors
    _args, kwargs = hass.config_entries.async_update_entry.call_args
    zone = kwargs["options"]["schema"]["01:145038"]["zones"]["00"]
    assert zone["_name"] == "Hall"


async def test_zone_use_name_refused_without_a_mismatch() -> None:
    # Arrange: no name note for the zone
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {"id": 12, "controller_id": "01:145038", "zone_idx": "00"}

    # Act
    await inspect.unwrap(ws_zone_use_name)(hass, conn, msg)

    # Assert: nothing written
    assert [e[1] for e in conn.errors] == [ERR_NOT_FOUND]
    hass.config_entries.async_update_entry.assert_not_called()


async def test_set_main_tcs_writes_the_schema() -> None:
    # Arrange
    coordinator = _coordinator()
    coordinator.entry.options["schema"]["01:226586"] = {"zones": {}}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {"id": 13, "controller_id": "01:226586"}

    # Act
    await inspect.unwrap(ws_set_main_tcs)(hass, conn, msg)

    # Assert
    assert not conn.errors
    _args, kwargs = hass.config_entries.async_update_entry.call_args
    assert kwargs["options"]["schema"]["main_tcs"] == "01:226586"


async def test_set_main_tcs_refused_for_an_unknown_controller() -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {"id": 14, "controller_id": "01:999999"}

    # Act
    await inspect.unwrap(ws_set_main_tcs)(hass, conn, msg)

    # Assert
    assert [e[1] for e in conn.errors] == [ERR_NOT_FOUND]
    hass.config_entries.async_update_entry.assert_not_called()


def test_discovery_devices_report_what_is_accepted() -> None:
    # Arrange: the schema has a controller but no gateway
    coordinator = _coordinator()
    ctl = coordinator.entry.options["schema"]["01:145038"]
    ctl.update({"_class": "CTL", "_owner": "me"})
    coordinator.discovery_manager.get_devices.return_value = []
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 15})

    # Assert
    (_, result) = conn.results[0]
    assert result["accepted"] == {"hgi": False, "controller": True}


async def test_device_owner_writes_the_trait() -> None:
    # Arrange: a device just accepted, in the schema
    coordinator = _coordinator()
    schema = coordinator.entry.options["schema"]
    schema["18:000009"] = {"_class": "HGI", "_owner": "piet"}
    schema["03:000001"] = {"_class": "THM"}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {"id": 16, "device_id": "03:000001", "owner": "piet"}

    # Act
    await inspect.unwrap(ws_device_owner)(hass, conn, msg)

    # Assert
    assert not conn.errors
    _args, kwargs = hass.config_entries.async_update_entry.call_args
    written = kwargs["options"]["schema"]
    assert written["03:000001"]["_owner"] == "piet"


async def test_gateway_owner_change_marks_only_the_gateway() -> None:
    # Arrange: a gateway and a device with the same owner
    coordinator = _coordinator()
    schema = coordinator.entry.options["schema"]
    schema["18:000009"] = {"_class": "HGI", "_owner": "henk"}
    schema["03:000001"] = {"_class": "THM", "_owner": "henk"}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {"id": 21, "device_id": "18:000009", "owner": "jan"}

    # Act
    await inspect.unwrap(ws_device_owner)(hass, conn, msg)

    # Assert: without set_root nothing follows (ramses_cc mass-renames
    # only on a rename of the schema's own owner), so only the gateway
    # is marked M
    assert not conn.errors
    _args, kwargs = hass.config_entries.async_update_entry.call_args
    written = kwargs["options"]["schema"]
    assert written["03:000001"]["_owner"] == "henk"
    assert hass.data[LAYOUT_DATA_KEY].manual_devices == {"18:000009"}


async def test_owner_write_marks_devices_only() -> None:
    # Arrange: a write that also changes a key that is not a device
    coordinator = _coordinator()
    entry = coordinator.entry
    entry.options["schema"]["04:000001"] = {"_class": "TRV"}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {"id": 22, "device_id": "04:000001", "owner": "me"}
    real = websocket_commands.set_device_owner

    def also_comment(*args: Any) -> dict[str, Any]:
        new = real(*args)
        new["device_comments"] = {"04:000001": "zone 01"}
        return new

    # Act
    with patch.object(websocket_commands, "set_device_owner", also_comment):
        await inspect.unwrap(ws_device_owner)(hass, conn, msg)

    # Assert: only the device is marked, not device_comments
    assert not conn.errors
    marked = hass.data[LAYOUT_DATA_KEY].manual_devices
    assert marked == {"04:000001"}


async def test_gateway_owner_with_set_root_changes_the_schema_owner() -> None:
    # Arrange: the schema's own owner is "me"; the gateway has none
    coordinator = _coordinator()
    schema = coordinator.entry.options["schema"]
    schema["_owner"] = "me"
    schema["18:000009"] = {"_class": "HGI"}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {
        "id": 22,
        "device_id": "18:000009",
        "owner": "jan",
        "set_root": True,
    }

    # Act
    await inspect.unwrap(ws_device_owner)(hass, conn, msg)

    # Assert
    assert not conn.errors
    _args, kwargs = hass.config_entries.async_update_entry.call_args
    written = kwargs["options"]["schema"]
    assert written["_owner"] == "jan"
    assert written["18:000009"]["_owner"] == "jan"


async def test_set_root_followers_get_the_owner_but_no_mark() -> None:
    # Arrange: the schema's own owner is "me", and a device has it too
    coordinator = _coordinator()
    schema = coordinator.entry.options["schema"]
    schema["_owner"] = "me"
    schema["18:000009"] = {"_class": "HGI", "_owner": "me"}
    schema["03:000001"] = {"_class": "THM", "_owner": "me"}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {
        "id": 23,
        "device_id": "18:000009",
        "owner": "jan",
        "set_root": True,
    }

    # Act
    await inspect.unwrap(ws_device_owner)(hass, conn, msg)

    # Assert: the device follows the own owner, but only the gateway,
    # the device edited, is marked M
    assert not conn.errors
    _args, kwargs = hass.config_entries.async_update_entry.call_args
    written = kwargs["options"]["schema"]
    assert written["_owner"] == "jan"
    assert written["03:000001"]["_owner"] == "jan"
    assert hass.data[LAYOUT_DATA_KEY].manual_devices == {"18:000009"}


async def test_device_owner_refuses_a_name_typed_for_a_device() -> None:
    # Arrange: the owner is not a gateway's
    coordinator = _coordinator()
    coordinator.entry.options["schema"]["03:000001"] = {"_class": "THM"}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {"id": 20, "device_id": "03:000001", "owner": "neighbour"}

    # Act
    await inspect.unwrap(ws_device_owner)(hass, conn, msg)

    # Assert
    assert [e[1] for e in conn.errors] == ["owner_not_allowed"]
    hass.config_entries.async_update_entry.assert_not_called()


async def test_device_owner_unchanged_is_not_written() -> None:
    # Arrange: the device already has that owner
    coordinator = _coordinator()
    coordinator.entry.options["schema"]["03:000001"] = {"_owner": "me"}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    msg = {"id": 19, "device_id": "03:000001", "owner": "me"}

    # Act
    await inspect.unwrap(ws_device_owner)(hass, conn, msg)

    # Assert: a result, but no write, so no reload
    assert not conn.errors
    assert conn.results
    hass.config_entries.async_update_entry.assert_not_called()


async def test_device_owner_refused_for_a_device_not_in_the_schema() -> None:
    # Arrange
    hass = _hass(_coordinator())
    conn = _FakeConnection()
    msg = {"id": 17, "device_id": "04:999999", "owner": "neighbour"}

    # Act
    await inspect.unwrap(ws_device_owner)(hass, conn, msg)

    # Assert
    assert [e[1] for e in conn.errors] == [ERR_NOT_FOUND]
    hass.config_entries.async_update_entry.assert_not_called()


def test_discovery_devices_carry_their_place_in_the_schema() -> None:
    # Arrange: the scan saw nothing of the first two, as after an accept
    coordinator = _coordinator()
    coordinator.entry.options["schema"] = {
        "01:145038": {
            "system": {"appliance_control": "10:000001"},
            "zones": {"02": {"actuators": ["04:000001"]}},
        },
        "orphans_heat": ["04:000002"],
    }
    ids = ["04:000001", "10:000001", "04:000002", "04:000003"]
    coordinator.discovery_manager.get_devices.return_value = [
        _scan_entry(dev_id) for dev_id in ids
    ]
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 19})

    # Assert
    (_, result) = conn.results[0]
    places = {
        dev["device_id"]: (dev["schema_bound_to"], dev["schema_zone_index"])
        for dev in result["devices"]
    }
    assert places == {
        "04:000001": ("01:145038", "02"),
        "10:000001": ("01:145038", None),
        "04:000002": (None, None),
        "04:000003": (None, None),
    }


def test_discovery_devices_of_a_fan_carry_it() -> None:
    # Arrange: the scan saw another fan with the remote, and none with
    # the sensor; the type of the new device is only what the scan saw
    coordinator = _coordinator()
    coordinator.entry.options["schema"] = {
        "32:000001": {"_class": "FAN", "remotes": ["37:000001", "37:000002"]},
        "37:000001": {"_class": "REM"},
        "37:000002": {"_class": "CO2"},
        "04:000001": {"_class": "TRV"},
    }
    seen = [
        {"device_id": "32:000001", "likely_type": "FAN"},
        {"device_id": "37:000001", "likely_type": "REM", "bound_to": "32:000009"},
        {"device_id": "37:000002", "likely_type": None},
        {"device_id": "04:000001", "likely_type": "TRV"},
        {"device_id": "30:000001", "likely_type": "FAN"},
        {"device_id": "30:000002", "likely_type": "RFG"},
    ]
    coordinator.discovery_manager.get_devices.return_value = [
        MagicMock(**{"to_dict.return_value": {"status": "new", **d}}) for d in seen
    ]
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 20})

    # Assert
    (_, result) = conn.results[0]
    found = {
        d["device_id"]: (d["schema_bound_to"], d["ventilation"])
        for d in result["devices"]
    }
    assert found == {
        "32:000001": (None, True),
        "37:000001": ("32:000001", True),
        "37:000002": ("32:000001", True),
        "04:000001": (None, False),
        "30:000001": (None, True),
        "30:000002": (None, False),
    }


@pytest.mark.parametrize(
    ("scan", "traits", "faked"),
    [
        (False, {"_faked": True}, True),
        (True, {"_faked": True}, True),
        (True, {}, True),
        (True, None, True),
        (False, {"_faked": False}, False),
        (False, {"_faked": None}, False),
        (False, {}, False),
        (False, None, False),
    ],
)
def test_discovery_device_is_faked_by_the_scan_or_the_schema(
    scan: bool, traits: dict[str, Any] | None, faked: bool
) -> None:
    # Arrange: ramses_cc sets it for a remote added with its action only
    coordinator = _coordinator()
    if traits is not None:
        coordinator.entry.options["schema"]["03:150000"] = traits
    entry = _scan_entry("03:150000")
    entry.to_dict.return_value["faked"] = scan
    coordinator.discovery_manager.get_devices.return_value = [entry]
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 21})

    # Assert
    (_, result) = conn.results[0]
    assert result["devices"][0]["faked"] is faked


def test_discovery_devices_carry_the_schema_owner() -> None:
    # Arrange: one device in the schema with an owner, one not in it
    coordinator = _coordinator()
    coordinator.entry.options["schema"]["_owner"] = "me"
    coordinator.entry.options["schema"]["04:000001"] = {"_owner": "other"}
    coordinator.discovery_manager.get_devices.return_value = [
        _scan_entry("04:000001"),
        _scan_entry("04:000002"),
    ]
    conn = _FakeConnection()

    # Act
    ws_discovery_devices(_hass(coordinator), conn, {"id": 18})

    # Assert
    (_, result) = conn.results[0]
    first, second = result["devices"]
    assert (first["in_schema"], first["schema_owner"]) == (True, "other")
    assert (second["in_schema"], second["schema_owner"]) == (False, None)
    assert result["owner"] == "me"
    assert result["root_owner"] == "me"
    # a TRV's owner is not offered, only the schema's and gateways'
    assert result["owners"] == ["me"]


async def test_changes_are_marked_as_manual() -> None:
    # Arrange
    layout = MagicMock()
    layout.async_mark_manual = AsyncMock()
    ws_zone_remove = inspect.unwrap(websocket_commands.ws_zone_remove)

    async def run(handler: Any, msg: dict[str, Any]) -> None:
        hass = _hass(_coordinator())
        with patch.object(websocket_commands, "get_layout") as get:
            get.return_value = layout
            await handler(hass, _FakeConnection(), msg)

    # Act
    await run(
        ws_zone_add,
        {"id": 1, "controller_id": "01:145038", "zone_idx": "03"},
    )
    await run(
        ws_zone_delete,
        {"id": 2, "controller_id": "01:145038", "zone_idx": "00"},
    )
    await run(ws_zone_remove, {"id": 3, "device_id": "03:000001"})

    # Assert: a zone is not marked; the orphaned device is
    awaits = layout.async_mark_manual.await_args_list
    calls = [list(c.args[0]) for c in awaits]
    assert calls == [[], ["03:000001"], ["03:000001"]]


async def test_commands_refuse_when_the_feature_is_off() -> None:
    # Arrange: ramses_cc is loaded, but the feature has no layout
    hass = _hass(_coordinator())
    hass.data = {}
    conn = _FakeConnection()

    # Act
    await ws_zone_add(
        hass, conn, {"id": 9, "controller_id": "01:145038", "zone_idx": "03"}
    )
    ws_systems_tree(hass, conn, {"id": 10})

    # Assert: refused, and the schema was not written
    assert [e[1] for e in conn.errors] == [ERR_NOT_LOADED, ERR_NOT_LOADED]
    hass.config_entries.async_update_entry.assert_not_called()


async def test_device_order_saved_in_layout_and_shown() -> None:
    # Arrange
    coordinator = _coordinator()
    valves = ["04:000001", "04:000002", "04:000003"]
    zone = {"sensor": "03:000001", "actuators": valves}
    coordinator.entry.options = {"schema": {"01:145038": {"zones": {"00": zone}}}}
    hass = _hass(coordinator)
    conn = _FakeConnection()
    ws_device_order = inspect.unwrap(websocket_commands.ws_device_order)
    msg = {"id": 5, "zone_id": "01:145038_00"}

    # Act
    await ws_device_order(hass, conn, {**msg, "order": valves[::-1]})
    ws_systems_tree(hass, conn, {"id": 6})

    # Assert: the sensor first; the schema is not touched
    assert not conn.errors
    (system,) = conn.results[1][1]["systems"]
    shown = [d["id"] for d in system["zones"][0]["devices"]]
    assert shown == ["03:000001", *valves[::-1]]
    hass.config_entries.async_update_entry.assert_not_called()


async def test_device_order_without_the_feature() -> None:
    conn = _FakeConnection()
    ws_device_order = inspect.unwrap(websocket_commands.ws_device_order)
    msg = {"id": 5, "zone_id": "01:145038_00", "order": []}

    with patch.object(websocket_commands, "get_layout", return_value=None):
        await ws_device_order(MagicMock(), conn, msg)

    assert conn.errors[0][1] == ERR_NOT_LOADED


def test_every_command_is_registered() -> None:
    names = {
        value
        for key, value in vars(websocket_commands).items()
        if key.startswith("WS_")
    }
    assert names == set(RAMSES_RF_UI_WEBSOCKET_COMMANDS.values())


@pytest.mark.parametrize(
    ("features", "expected"),
    [
        # Off, or never turned on: the panel shows nothing of it.
        ({"ramses_debugger": False}, None),
        ({}, None),
        (
            {"ramses_debugger": True},
            {"errors": None, "warnings": None, "messages": None},
        ),
    ],
)
def test_systems_tree_has_the_debugger_when_it_is_on(
    features: dict[str, bool], expected: dict[str, None] | None
) -> None:
    hass = _hass(_coordinator())
    hass.data["ramses_extras"] = {"enabled_features": features}
    conn = _FakeConnection()
    with _patch_debugger_tree_provider():
        ws_systems_tree(hass, conn, {"id": 1})
    ((_, tree),) = conn.results
    if expected is None:
        assert "debugger" not in tree
    else:
        assert tree["debugger"] == expected


@pytest.mark.parametrize("admin", [True, False])
@pytest.mark.parametrize("on", [True, False])
def test_systems_tree_names_the_schedules_for_every_user(admin: bool, on: bool) -> None:
    # Arrange
    hass = _hass(_coordinator())
    hass.data["ramses_extras"] = {"enabled_features": {"heating_control": on}}
    conn = _FakeConnection(admin=admin)

    # Act
    with _patch_heating_tree_provider():
        ws_systems_tree(hass, conn, {"id": 1})

    # Assert
    ((_, tree),) = conn.results
    module = {"feature_id": "heating_control", "module": "schedules.js"}
    assert tree["schedules"] == (module if on else None)


def test_systems_tree_says_whether_the_heating_is_on() -> None:
    # The controllers are there either way: the page still names them.
    for on in (True, False):
        hass = _hass(_coordinator())
        hass.data["ramses_extras"] = {"enabled_features": {"heating_control": on}}
        conn = _FakeConnection()
        with _patch_heating_tree_provider():
            ws_systems_tree(hass, conn, {"id": 1})
        ((_, tree),) = conn.results
        assert tree["heating_enabled"] is on
        assert len(tree["systems"]) == 1


@pytest.mark.parametrize(
    ("feature", "options", "shown"),
    [
        (True, {}, True),
        (True, {"heating_control_page": True}, True),
        (True, {"heating_control_page": False}, False),
        # The others are switches by themselves, and nothing is on without
        # the feature.
        (True, {"ramses_rf_ui_card": False}, True),
        (True, {"heating_control_dashboard": False}, True),
        (False, {"heating_control_page": True}, False),
    ],
)
def test_systems_tree_has_the_heating_when_its_page_is_on(
    feature: bool, options: dict[str, bool], shown: bool
) -> None:
    # Arrange
    hass = _hass(_coordinator())
    hass.data["ramses_extras"] = {
        "enabled_features": {"heating_control": feature},
        "config_entry": SimpleNamespace(options=options, data={}),
    }
    conn = _FakeConnection()

    # Act
    with _patch_heating_tree_provider():
        ws_systems_tree(hass, conn, {"id": 1})

    # Assert: the feature stays on in the list, for its settings
    ((_, tree),) = conn.results
    assert tree["heating_enabled"] is shown
    features = {f["id"]: f["enabled"] for f in tree["features"]}
    assert features["heating_control"] is feature


def test_systems_tree_has_the_features_that_can_be_turned_on() -> None:
    hass = _hass(_coordinator())
    hass.data["ramses_extras"] = {"enabled_features": {"co2_control": True}}
    conn = _FakeConnection()
    ws_systems_tree(hass, conn, {"id": 1})
    ((_, tree),) = conn.results
    features = {feature["id"]: feature for feature in tree["features"]}
    # What is always on is no choice.
    assert set(features) == set(AVAILABLE_FEATURES) - {"default", "ramses_rf_ui"}
    assert [id_ for id_, feature in features.items() if feature["enabled"]] == [
        "co2_control"
    ]
    assert features["co2_control"] == {
        "id": "co2_control",
        "name": AVAILABLE_FEATURES["co2_control"]["name"],
        "description": AVAILABLE_FEATURES["co2_control"]["description"],
        "enabled": True,
    }


def test_systems_tree_of_a_dashboard_user_has_what_the_card_shows() -> None:
    hass = _hass(_coordinator())
    hass.data["ramses_extras"] = {
        "enabled_features": {"heating_control": True, "ramses_debugger": True}
    }
    trees = {}
    with _patch_debugger_tree_provider():
        for admin in (True, False):
            conn = _FakeConnection(admin=admin)
            ws_systems_tree(hass, conn, {"id": 1})
            ((_, trees[admin]),) = conn.results

    parts = {"systems", "ventilation", "other_devices", "schedules"}
    assert set(trees[False]) == parts
    assert trees[False]["systems"] == trees[True]["systems"]
    assert len(trees[False]["systems"]) == 1
    # The panel has the rest too.
    assert {"gateways", "features", "debugger"} <= set(trees[True]) - parts


def test_systems_tree_has_the_debugger_without_its_counts() -> None:
    hass = _hass(_coordinator())
    hass.data["ramses_extras"] = {"enabled_features": {"ramses_debugger": True}}
    # Not what Home Assistant has there now.
    hass.data["system_log"] = object()
    conn = _FakeConnection()
    with _patch_debugger_tree_provider():
        ws_systems_tree(hass, conn, {"id": 1})
    ((_, tree),) = conn.results
    assert tree["debugger"] == {}
    assert len(tree["systems"]) == 1


def test_systems_tree_enriches_ventilation_with_extras_state() -> None:
    # Arrange: a FAN in schema with hvac_fan_card enabled, an area sensor,
    # an extras entity in hass.states, and an active arbiter demand
    from custom_components.ramses_extras.features.co2_control.const import (
        FEATURE_DEFINITION as CO2_DEFINITION,
    )
    from custom_components.ramses_extras.features.humidity_control.const import (
        FEATURE_DEFINITION as HUMIDITY_DEFINITION,
    )
    from custom_components.ramses_extras.features.sensor_control.ventilation import (
        resolve_ventilation_fan_areas,
    )
    from custom_components.ramses_extras.features.temp_control.const import (
        FEATURE_DEFINITION as TEMP_DEFINITION,
    )
    from custom_components.ramses_extras.framework.helpers.fan_speed_arbiter import (
        FanSpeedArbiter,
    )

    coordinator = _coordinator()
    coordinator.entry.options["schema"] = {
        "_owner": "me",
        "32:153289": {
            "_class": "FAN",
            "_owner": "me",
            "_scheme": "orcon",
            "remotes": ["37:168270"],
        },
        "37:168270": {"_class": "REM", "_faked": True, "_owner": "me"},
    }
    hass = _hass(coordinator)
    control_features = {
        "humidity_control": True,
        "co2_control": True,
        "temp_control": True,
    }
    extras_entry = SimpleNamespace(
        data={"enabled_features": {"hvac_fan_card": True, **control_features}},
        options={
            "sensor_control": {
                "area_sensors": {
                    "32_153289": [
                        {
                            "area_id": "bathroom",
                            "label": "Bathroom",
                            "enabled": True,
                            "temperature_entity": "sensor.bath_temp",
                            "humidity_entity": "sensor.bath_rh",
                            "area_co2_enabled": True,
                            "co2_entity": "sensor.bath_co2",
                        }
                    ]
                }
            }
        },
    )
    arbiter = FanSpeedArbiter(hass)
    arbiter.set_manual_override_state(
        "32:153289", source_id="card", requested_speed="fan_high"
    )
    hass.data["ramses_extras"] = {
        "config_entry": extras_entry,
        "enabled_features": {
            "hvac_fan_card": True,
            "sensor_control": True,
            **control_features,
        },
        "fan_speed_arbiter": arbiter,
    }
    state_map = {
        "sensor.fan_control_mode_32_153289": SimpleNamespace(state="manual"),
        "sensor.bath_temp": SimpleNamespace(state="22.1"),
        "sensor.bath_rh": SimpleNamespace(state="68"),
        "sensor.bath_co2": SimpleNamespace(state="810"),
        "switch.dehumidify_32_153289": SimpleNamespace(state="on"),
        "number.relative_humidity_minimum_32_153289": SimpleNamespace(state="40"),
        "number.relative_humidity_maximum_32_153289": SimpleNamespace(state="60"),
        "number.co2_threshold_32_153289": SimpleNamespace(state="800"),
        "select.temp_control_desired_speed_32_153289": SimpleNamespace(state="medium"),
    }
    hass.states = SimpleNamespace(get=lambda eid: state_map.get(eid))
    conn = _FakeConnection()

    control_definitions = [
        {
            **definition["ventilation_control"],
            "feature_id": definition["feature_id"],
        }
        for definition in (HUMIDITY_DEFINITION, CO2_DEFINITION, TEMP_DEFINITION)
    ]

    # Act
    with (
        patch.object(
            websocket_commands.extras_registry,
            "get_ventilation_controls",
            return_value=control_definitions,
        ),
        patch.object(
            websocket_commands.extras_registry,
            "get_ventilation_area_providers",
            return_value=[
                {
                    "feature_id": "sensor_control",
                    "label": "sensor_control",
                    "set_enabled_command": (
                        "ramses_extras/sensor_control/set_area_enabled"
                    ),
                    "provider": resolve_ventilation_fan_areas,
                }
            ],
        ),
        patch.object(
            websocket_commands.extras_registry,
            "get_ventilation_cards",
            return_value=[
                {
                    "feature_id": "hvac_fan_card",
                    "element": "hvac-fan-card",
                    "module": "hvac-fan-card.js",
                }
            ],
        ),
    ):
        ws_systems_tree(hass, conn, {"id": 42})

    # Assert
    (_, tree) = conn.results[0]
    assert tree["ventilation_card"] == {
        "feature_id": "hvac_fan_card",
        "element": "hvac-fan-card",
        "module": "hvac-fan-card.js",
    }
    assert "hvac_fan_card_enabled" not in tree
    (fan,) = tree["ventilation"]
    assert "sensor.fan_control_mode_32_153289" in fan["entities"]
    assert len(fan["areas"]) == 1
    assert fan["areas"][0]["label"] == "Bathroom"
    assert fan["areas"][0]["humidity_entity"] == "sensor.bath_rh"
    assert fan["areas"][0]["feature_id"] == "sensor_control"
    assert fan["area_controls"] == [
        {
            "feature_id": "sensor_control",
            "label": "sensor_control",
            "set_enabled_command": "ramses_extras/sensor_control/set_area_enabled",
        }
    ]
    assert fan["control"]["control_mode"] == "manual_override"
    assert fan["control"]["resolved_command"] == "fan_high"
    # The control-row knobs land in the tree next to their switches.
    assert "switch.dehumidify_32_153289" in fan["entities"]
    assert "number.relative_humidity_minimum_32_153289" in fan["entities"]
    assert "number.relative_humidity_maximum_32_153289" in fan["entities"]
    assert "number.co2_threshold_32_153289" in fan["entities"]
    assert "select.temp_control_desired_speed_32_153289" in fan["entities"]
    rows = {row["feature_id"]: row for row in fan["control_rows"]}
    assert rows["humidity_control"]["label"] == "Dehumidify"
    assert rows["co2_control"]["boost_label"] == "CO2 boost"
    assert rows["temp_control"]["knob_prefixes"] == [
        "select.temp_control_desired_speed_32_153289"
    ]


def test_systems_tree_omits_disabled_ventilation_control_entities() -> None:
    """A disabled control feature contributes neither entities nor rows."""
    coordinator = _coordinator()
    coordinator.entry.options["schema"] = {
        "_owner": "me",
        "32:153289": {"_class": "FAN", "_owner": "me"},
    }
    hass = _hass(coordinator)
    extras_entry = SimpleNamespace(
        data={"enabled_features": {}},
        options={},
    )
    hass.data["ramses_extras"] = {
        "config_entry": extras_entry,
        "enabled_features": {},
    }
    state_map = {
        "switch.dehumidify_32_153289": SimpleNamespace(state="on"),
    }
    hass.states = SimpleNamespace(get=lambda eid: state_map.get(eid))
    conn = _FakeConnection()

    from custom_components.ramses_extras.features.humidity_control.const import (
        FEATURE_DEFINITION as HUMIDITY_DEFINITION,
    )

    control_definitions = [
        {
            **HUMIDITY_DEFINITION["ventilation_control"],
            "feature_id": HUMIDITY_DEFINITION["feature_id"],
        }
    ]
    with patch.object(
        websocket_commands.extras_registry,
        "get_ventilation_controls",
        return_value=control_definitions,
    ):
        ws_systems_tree(hass, conn, {"id": 42})

    (_, tree) = conn.results[0]
    (fan,) = tree["ventilation"]
    assert fan["control_rows"] == []
    assert "switch.dehumidify_32_153289" not in fan["entities"]


def test_systems_tree_when_the_features_cannot_be_read() -> None:
    hass = _hass(_coordinator())
    # Not what Ramses Extras has there now.
    hass.data["ramses_extras"] = object()
    conn = _FakeConnection()
    ws_systems_tree(hass, conn, {"id": 1})
    # All of them count as off, and the rest is still there.
    assert not conn.errors
    ((_, tree),) = conn.results
    assert "debugger" not in tree
    assert "ventilation_card" not in tree
    assert len(tree["systems"]) == 1


def test_scan_entries_includes_annotation_carriers_when_accessor_exists():
    """Newer ramses_cc (PR 1527) moves zone-id carriers out of get_devices().

    scan_entries must concatenate get_annotation_entries() so the panel's
    name-mismatch display survives the ramses_cc upgrade.
    """
    from custom_components.ramses_extras.features.ramses_rf_ui.cc import (
        scan_entries,
    )

    class _Entry:
        def __init__(self, dev_id):
            self.dev_id = dev_id

        def to_dict(self):
            return {"device_id": self.dev_id}

    class _ManagerNew:
        """Post-1527 shape: exclusion in get_devices + the new accessor."""

        metadata = {}

        def get_devices(self):
            return [_Entry("04:111111")]

        def get_annotation_entries(self):
            return [_Entry("01:145038_02")]

    class _Coord:
        discovery_manager = _ManagerNew()

    entries = scan_entries(_Coord())
    ids = {e["device_id"] for e in entries}
    assert ids == {"04:111111", "01:145038_02"}


def test_scan_entries_old_ramses_cc_without_accessor():
    """Pre-1527 shape: carriers already in get_devices(), no accessor."""
    from custom_components.ramses_extras.features.ramses_rf_ui.cc import (
        scan_entries,
    )

    class _Entry:
        def __init__(self, dev_id):
            self.dev_id = dev_id

        def to_dict(self):
            return {"device_id": self.dev_id}

    class _ManagerOld:
        metadata = {}

        def get_devices(self):
            return [_Entry("04:111111"), _Entry("01:145038_02")]

    class _Coord:
        discovery_manager = _ManagerOld()

    entries = scan_entries(_Coord())
    ids = {e["device_id"] for e in entries}
    # Both present, and no duplicates from a phantom second source.
    assert sorted(ids) == ["01:145038_02", "04:111111"]
    assert len(entries) == 2


def _entry(
    schema: Any = None,
    scan_interval: int = 60,
    port: str = "/dev/ttyUSB0",
    *,
    loaded: bool = True,
    ready: bool = True,
) -> SimpleNamespace:
    """Return a ramses_cc config entry as the change subscription sees it."""
    from homeassistant.config_entries import ConfigEntryState

    return SimpleNamespace(
        entry_id="cc-entry",
        domain="ramses_cc",
        data={"serial_port": port},
        options={"schema": schema, "scan_interval": scan_interval},
        state=ConfigEntryState.LOADED if loaded else ConfigEntryState.SETUP_IN_PROGRESS,
        # The readiness fallback: a coordinator, with a client once ready.
        runtime_data=SimpleNamespace(client=object() if ready else None),
    )


def _systems_changes(entry: SimpleNamespace, conn: Any) -> tuple[Any, Any, Any]:
    """Subscribe, and return the signal callback, the check and the hass."""
    hass = MagicMock()
    hass.config_entries.async_entries.return_value = [entry]
    stop = MagicMock()
    with (
        patch.object(
            websocket_commands, "async_dispatcher_connect", return_value=MagicMock()
        ) as connect,
        patch.object(
            websocket_commands, "async_track_time_interval", return_value=stop
        ) as track,
    ):
        websocket_commands.ws_systems_changes(hass, conn, {"id": 1})
    return connect.call_args.args[2], track.call_args.args[1], hass


@pytest.mark.parametrize(
    ("old", "new", "categories", "told"),
    [
        ("unknown", "t1", ["discovery"], ["discovery"]),
        ("t1", "t2", ["schema", "gateway", "options"], ["gateway"]),
        ("t1", "t2", ["schema"], None),
        # Gone and back with the last event of before a reload: not new.
        ("t1", "unavailable", ["discovery"], None),
        ("unavailable", "t1", ["discovery"], None),
        ("t1", "t1", ["discovery"], None),
    ],
)
def test_systems_changes_follows_the_change_event_of_ramses_cc(
    old: str, new: str, categories: list[str], told: list[str] | None
) -> None:
    conn = _FakeConnection()
    conn.send_message = MagicMock()  # type: ignore[method-assign]
    stop_following = MagicMock()
    with (
        patch.object(
            websocket_commands.ramses_cc_api,
            "get_change_event_entity_id",
            return_value="event.changes",
        ),
        patch.object(
            websocket_commands,
            "async_track_state_change_event",
            return_value=stop_following,
        ) as follow,
    ):
        _, check, _ = _systems_changes(_entry(), conn)
    assert follow.call_args.args[1] == "event.changes"

    follow.call_args.args[2](
        SimpleNamespace(
            data={
                "old_state": SimpleNamespace(state=old),
                "new_state": SimpleNamespace(
                    state=new, attributes={"categories": categories}
                ),
            }
        )
    )
    check(None)

    if told is None:
        assert not conn.send_message.called
    else:
        assert conn.send_message.call_args.args[0]["event"]["changed"] == told

    conn.subscriptions[1]()
    stop_following.assert_called_once()


def test_systems_changes_only_for_administrators() -> None:
    conn = _FakeConnection(admin=False)
    with pytest.raises(Unauthorized):
        websocket_commands.ws_systems_changes(MagicMock(), conn, {"id": 1})
    assert conn.results == []
    assert conn.subscriptions == {}


def test_systems_changes_tells_schema_and_options_apart() -> None:
    entry = _entry(schema={"01:000001": {}}, scan_interval=60)
    conn = _FakeConnection()
    conn.send_message = MagicMock()  # type: ignore[method-assign]
    entry_changed, check, _hass = _systems_changes(entry, conn)
    from homeassistant.config_entries import ConfigEntryChange

    def fire() -> list[str] | None:
        """Run the settling check; return the categories told about."""
        conn.send_message.reset_mock()
        check(None)
        if not conn.send_message.called:
            return None
        return conn.send_message.call_args.args[0]["event"]["changed"]

    assert conn.results == [(1, None)]
    assert conn.subscriptions.get(1) is not None

    # A schema move is told as schema, once ramses_cc is settled.
    entry.options = {"schema": {"01:000002": {}}, "scan_interval": 60}
    entry_changed(ConfigEntryChange.UPDATED, entry)
    assert fire() == ["schema"]

    # Another option is told as options.
    entry.options = {"schema": {"01:000002": {}}, "scan_interval": 30}
    entry_changed(ConfigEntryChange.UPDATED, entry)
    assert fire() == ["options"]

    # Both at once are both, sorted.
    entry.options = {"schema": {"01:000003": {}}, "scan_interval": 15}
    entry_changed(ConfigEntryChange.UPDATED, entry)
    assert fire() == ["options", "schema"]

    # The serial port is in the data; for the panel that is options.
    entry.data = {"serial_port": "/dev/ttyUSB1"}
    entry_changed(ConfigEntryChange.UPDATED, entry)
    assert fire() == ["options"]

    # An update that changed nothing told about stays silent.
    entry_changed(ConfigEntryChange.UPDATED, entry)
    assert fire() is None


def test_systems_changes_ignores_other_entries_and_changes() -> None:
    entry = _entry(schema={"01:000001": {}})
    conn = _FakeConnection()
    conn.send_message = MagicMock()  # type: ignore[method-assign]
    entry_changed, check, _ = _systems_changes(entry, conn)
    from homeassistant.config_entries import ConfigEntryChange

    other = SimpleNamespace(
        entry_id="other",
        domain="mqtt",
        data={},
        options={"schema": {"x": {}}},
    )
    entry_changed(ConfigEntryChange.UPDATED, other)
    entry_changed(ConfigEntryChange.ADDED, entry)
    entry_changed(ConfigEntryChange.REMOVED, entry)
    check(None)
    assert not conn.send_message.called


def test_systems_changes_waits_for_the_reload() -> None:
    entry = _entry(schema={"01:000001": {}})
    conn = _FakeConnection()
    conn.send_message = MagicMock()  # type: ignore[method-assign]
    entry_changed, check, _ = _systems_changes(entry, conn)
    from homeassistant.config_entries import ConfigEntryChange, ConfigEntryState

    # The schema changed, and the entry is mid-reload: nothing is told yet.
    entry.options = {"schema": {"01:000002": {}}, "scan_interval": 60}
    entry.state = ConfigEntryState.SETUP_IN_PROGRESS
    entry_changed(ConfigEntryChange.UPDATED, entry)
    check(None)
    assert not conn.send_message.called

    # Back up and ready: told now.
    entry.state = ConfigEntryState.LOADED
    check(None)
    assert conn.send_message.call_args.args[0]["event"]["changed"] == ["schema"]


def test_systems_changes_waits_for_a_ready_coordinator() -> None:
    entry = _entry(schema={"01:000001": {}}, ready=False)
    conn = _FakeConnection()
    conn.send_message = MagicMock()  # type: ignore[method-assign]
    entry_changed, check, _ = _systems_changes(entry, conn)
    from homeassistant.config_entries import ConfigEntryChange

    # Loaded but without a ready client yet: nothing is told.
    entry.options = {"schema": {"01:000002": {}}, "scan_interval": 60}
    entry_changed(ConfigEntryChange.UPDATED, entry)
    check(None)
    assert not conn.send_message.called

    # Ready: told.
    entry.runtime_data.client = object()
    check(None)
    assert conn.send_message.call_args.args[0]["event"]["changed"] == ["schema"]


def test_systems_changes_gives_up_waiting_after_the_timeout() -> None:
    entry = _entry(schema={"01:000001": {}}, loaded=False)
    conn = _FakeConnection()
    conn.send_message = MagicMock()  # type: ignore[method-assign]
    entry_changed, check, _ = _systems_changes(entry, conn)
    from homeassistant.config_entries import ConfigEntryChange, ConfigEntryState

    entry.options = {"schema": {"01:000002": {}}, "scan_interval": 60}
    entry.state = ConfigEntryState.SETUP_IN_PROGRESS
    entry_changed(ConfigEntryChange.UPDATED, entry)
    check(None)
    assert not conn.send_message.called

    # It never comes back: after the timeout the change is told anyway.
    with patch.object(websocket_commands, "CHANGE_TIMEOUT", 0):
        check(None)
    assert conn.send_message.call_args.args[0]["event"]["changed"] == ["schema"]
