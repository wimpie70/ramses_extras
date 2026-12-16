"""Tests for the controller/zone/device tree of the web interface."""

from __future__ import annotations

from types import SimpleNamespace

from custom_components.ramses_extras.features.web_panel.system_tree import (
    build_system_tree,
    scan_zone_hints,
)

CTL = "01:145038"

SCHEMA = {
    CTL: {
        "system": {"appliance_control": "10:123456"},
        "zones": {
            "00": {"sensor": "03:123456", "actuators": ["04:111111"]},
            "01": {"actuators": ["04:222222"]},
        },
        "stored_hotwater": {"sensor": "07:045960", "hotwater_valve": None},
    },
    "04:222222": {"_class": "TRV"},
    "32:155617": {"_class": "FAN"},
}


def _entities(*pairs: tuple[str, str]) -> dict[str, SimpleNamespace]:
    return {uid: SimpleNamespace(entity_id=eid) for uid, eid in pairs}


def test_tree_from_schema_and_runtime() -> None:
    # Arrange: zone 02 only known at runtime, with its sensor
    zones = [
        SimpleNamespace(
            tcs=SimpleNamespace(id=CTL),
            index="02",
            sensor=SimpleNamespace(id="34:000002"),
        )
    ]
    devices = [
        SimpleNamespace(id=CTL, _SLUG="CTL"),
        SimpleNamespace(id="04:111111", _SLUG="TRV"),
        SimpleNamespace(id="04:222222", _SLUG=None),
        SimpleNamespace(id="18:000730", _SLUG="HGI"),
        SimpleNamespace(id="32:155617", _SLUG=None),
    ]
    entities = _entities(
        (f"{CTL}_00", "climate.zone_00"),
        (f"{CTL}_00-heat_demand", "sensor.zone_00_heat_demand"),
        (f"{CTL}_01", "climate.zone_01"),
        ("04:111111-temperature", "sensor.trv_temperature"),
        (f"{CTL}_HW", "water_heater.dhw"),
        (CTL, "climate.controller"),
    )

    # Act
    tree = build_system_tree(SCHEMA, zones, devices, entities)

    # Assert: one system with three zones, DHW and the OTB
    (system,) = tree["systems"]
    assert system["id"] == CTL
    assert system["type"] == "CTL"
    assert system["entities"] == ["climate.controller"]
    assert [z["index"] for z in system["zones"]] == ["00", "01", "02"]

    zone_00 = system["zones"][0]
    assert zone_00["entities"] == [
        "climate.zone_00",
        "sensor.zone_00_heat_demand",
    ]
    assert [(d["id"], d["role"]) for d in zone_00["devices"]] == [
        ("03:123456", "sensor"),
        ("04:111111", "actuator"),
    ]
    assert zone_00["devices"][1]["entities"] == ["sensor.trv_temperature"]

    # schema _class fills in an unknown runtime type
    assert system["zones"][1]["devices"][0]["type"] == "TRV"
    # runtime sensor of a zone that is not in the schema
    assert system["zones"][2]["devices"][0]["id"] == "34:000002"

    assert system["dhw"]["entities"] == ["water_heater.dhw"]
    assert [d["id"] for d in system["dhw"]["devices"]] == ["07:045960"]
    assert system["devices"][0]["role"] == "appliance_control"

    # the FAN is in no system; the gateway is left out
    assert [d["id"] for d in tree["other_devices"]] == ["32:155617"]
    assert tree["other_devices"][0]["type"] == "FAN"


def test_tree_empty() -> None:
    # Arrange / Act
    tree = build_system_tree({}, [], [], {})

    # Assert
    assert tree == {"systems": [], "gateways": [], "other_devices": []}


def test_tree_system_without_dhw() -> None:
    # Arrange: a system without stored hot water
    schema = {CTL: {"zones": {"00": {}}}}

    # Act
    tree = build_system_tree(schema, [], [], {})

    # Assert
    (system,) = tree["systems"]
    assert system["dhw"] is None
    assert system["devices"] == []
    assert system["zones"][0]["devices"] == []


def test_tree_marks_weak_signal_devices() -> None:
    # Arrange: the zone actuator has a weak-signal warning
    schema = {CTL: {"zones": {"00": {"actuators": ["04:111111"]}}}}

    # Act
    tree = build_system_tree(
        schema, [], [], {}, weak_signal={"04:111111": "RSSI -92 dBm"}
    )

    # Assert
    (device,) = tree["systems"][0]["zones"][0]["devices"]
    assert device["weak_signal"] == "RSSI -92 dBm"


def test_tree_without_weak_signal_is_none() -> None:
    # Arrange: no warnings given
    schema = {CTL: {"zones": {"00": {"actuators": ["04:111111"]}}}}

    # Act
    tree = build_system_tree(schema, [], [], {})

    # Assert
    (device,) = tree["systems"][0]["zones"][0]["devices"]
    assert device["weak_signal"] is None


def test_controller_without_zones_is_a_system() -> None:
    # Arrange: a second controller with no zones, known only by its
    # class
    schema = {
        "main_tcs": "01:087800",
        "01:087800": {
            "_class": "CTL",
            "zones": {"00": {"actuators": ["04:157419"]}},
        },
        "01:226586": {"_class": "CTL"},
        "04:157419": {"_class": "TRV"},
    }

    # Act
    tree = build_system_tree(schema, [], [], {})

    # Assert: both controllers are systems, the empty one with no zones
    systems = {s["id"]: s for s in tree["systems"]}
    assert set(systems) == {"01:087800", "01:226586"}
    assert systems["01:226586"]["zones"] == []
    assert systems["01:226586"]["type"] == "CTL"
    assert "01:226586" not in {d["id"] for d in tree["other_devices"]}


def test_runtime_controller_without_schema_is_a_system() -> None:
    # Arrange: a controller seen at runtime only
    ctl = SimpleNamespace(id="01:000001", _SLUG="CTL")

    # Act
    tree = build_system_tree({}, [], [ctl], {})

    # Assert
    assert [s["id"] for s in tree["systems"]] == ["01:000001"]


def test_gateways_listed_with_transport_and_pool_status() -> None:
    # Arrange: an MQTT gateway in the schema, active, with pool status
    schema = {"18:109940": {"_class": "HGI", "_preferred_type": "mqtt"}}
    pool = [{"hgi_id": "18:109940", "connected": True, "pkts_received": 12}]

    # Act
    tree = build_system_tree(
        schema, [], [], {}, active_hgi="18:109940", pool_status=pool
    )

    # Assert: a gateway, not an other device
    (gwy,) = tree["gateways"]
    assert gwy["id"] == "18:109940"
    assert gwy["active"] is True
    assert gwy["transport"] == "mqtt"
    assert gwy["pool"]["connected"] is True
    assert gwy["pool"]["pkts_received"] == 12
    assert tree["other_devices"] == []


def test_unassigned_device_gets_the_zone_the_scan_saw() -> None:
    # Arrange
    schema = {
        "01:087800": {"_class": "CTL", "zones": {"05": {"actuators": []}}},
        "orphans_heat": ["22:014440"],
        "22:014440": {"_class": "THM"},
        "04:000001": {"_class": "TRV"},
    }
    hints = scan_zone_hints(
        [
            {
                "device_id": "22:014440",
                "bound_to": "01:087800",
                "zone_index": "5",
            },
            # A zone the system does not have: no suggestion
            {
                "device_id": "04:000001",
                "bound_to": "01:087800",
                "zone_index": "09",
            },
        ]
    )

    # Act
    tree = build_system_tree(schema, [], [], {}, zone_hints=hints)

    # Assert
    others = {d["id"]: d for d in tree["other_devices"]}
    assert others["22:014440"]["suggested_zone"] == {
        "controller": "01:087800",
        "index": "05",
    }
    assert others["04:000001"]["suggested_zone"] is None
