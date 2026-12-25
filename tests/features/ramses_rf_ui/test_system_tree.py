"""Tests for the controller/zone/device tree of the web interface."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from custom_components.ramses_extras.features.ramses_rf_ui.system_tree import (
    build_system_tree,
    placements,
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


def test_tree_comes_from_the_schema_only() -> None:
    # Arrange: ramses_rf may know more zones; the tree gets none of them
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
    tree = build_system_tree(SCHEMA, devices, entities)

    # Assert: one system with its schema zones, DHW and the OTB
    (system,) = tree["systems"]
    assert system["id"] == CTL
    assert system["type"] == "CTL"
    assert system["entities"] == ["climate.controller"]
    assert [z["index"] for z in system["zones"]] == ["00", "01"]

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

    assert system["dhw"]["entities"] == ["water_heater.dhw"]
    assert [d["id"] for d in system["dhw"]["devices"]] == ["07:045960"]
    assert system["devices"][0]["role"] == "appliance_control"

    # the FAN is a ventilation system; the gateway is left out
    assert [v["id"] for v in tree["ventilation"]] == ["32:155617"]
    assert tree["ventilation"][0]["type"] == "FAN"
    assert tree["other_devices"] == []


def test_tree_empty() -> None:
    # Arrange / Act
    tree = build_system_tree({}, [], {})

    # Assert
    assert tree == {
        "systems": [],
        "ventilation": [],
        "gateways": [],
        "other_devices": [],
        "device_names": {},
    }


def test_tree_system_without_dhw() -> None:
    # Arrange: a system without stored hot water
    schema = {CTL: {"zones": {"00": {}}}}

    # Act
    tree = build_system_tree(schema, [], {})

    # Assert
    (system,) = tree["systems"]
    assert system["dhw"] is None
    assert system["devices"] == []
    assert system["zones"][0]["devices"] == []


def test_tree_marks_weak_signal_devices() -> None:
    # Arrange: the zone actuator has a weak-signal warning
    schema = {CTL: {"zones": {"00": {"actuators": ["04:111111"]}}}}

    # Act
    weak = {"04:111111": "RSSI -92 dBm"}
    tree = build_system_tree(schema, [], {}, weak_signal=weak)

    # Assert
    (device,) = tree["systems"][0]["zones"][0]["devices"]
    assert device["weak_signal"] == "RSSI -92 dBm"


def test_tree_without_weak_signal_is_none() -> None:
    # Arrange: no warnings given
    schema = {CTL: {"zones": {"00": {"actuators": ["04:111111"]}}}}

    # Act
    tree = build_system_tree(schema, [], {})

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
    tree = build_system_tree(schema, [], {})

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
    tree = build_system_tree({}, [ctl], {})

    # Assert
    assert [s["id"] for s in tree["systems"]] == ["01:000001"]


def test_gateways_listed_with_transport_and_pool_status() -> None:
    # Arrange: an MQTT gateway in the schema, active, with pool status
    schema = {"18:109940": {"_class": "HGI", "_preferred_type": "mqtt"}}
    pool = [{"hgi_id": "18:109940", "connected": True, "pkts_received": 12}]

    # Act
    hgi = "18:109940"
    tree = build_system_tree(schema, [], {}, active_hgi=hgi, pool_status=pool)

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
    tree = build_system_tree(schema, [], {}, zone_hints=hints)

    # Assert
    others = {d["id"]: d for d in tree["other_devices"]}
    assert others["22:014440"]["suggested_zone"] == {
        "controller": "01:087800",
        "index": "05",
    }
    assert others["04:000001"]["suggested_zone"] is None


def test_zone_missing_from_the_schema_is_not_shown() -> None:
    # Arrange: a controller whose schema has no zones, while ramses_rf
    # may still hold a zone 00 for it at runtime
    schema = {CTL: {"_class": "CTL", "zones": {}}}

    # Act
    tree = build_system_tree(schema, [], {})

    # Assert: the controller is shown, with no zones
    (system,) = tree["systems"]
    assert system["zones"] == []


def test_the_main_controller_is_flagged() -> None:
    # Arrange: two controllers, the second is the main one
    schema = {
        "main_tcs": "01:000002",
        "01:000001": {"_class": "CTL", "zones": {}},
        "01:000002": {"_class": "CTL", "zones": {}},
    }

    # Act
    tree = build_system_tree(schema, [], {})

    # Assert
    assert {s["id"]: s["main"] for s in tree["systems"]} == {
        "01:000001": False,
        "01:000002": True,
    }


def test_only_accepted_controllers_are_flagged_accepted() -> None:
    # Arrange: the main one (no owner), an accepted one, one without an
    # owner, a skipped one, another owner's, and one only known to ramses_rf
    schema = {
        "_owner": "me",
        "main_tcs": "01:000001",
        "01:000001": {"_class": "CTL", "zones": {}},
        "01:000002": {"_class": "CTL", "_owner": "me", "zones": {}},
        "01:000003": {"_class": "CTL", "zones": {}},
        "01:000004": {"_class": "CTL", "_owner": "me", "_skipped": True},
        "01:000005": {"_class": "CTL", "_owner": "neighbour"},
    }
    known = SimpleNamespace(id="01:000006", _SLUG="CTL")

    # Act
    tree = build_system_tree(schema, [known], {})

    # Assert
    assert {s["id"]: s["accepted"] for s in tree["systems"]} == {
        "01:000001": True,
        "01:000002": True,
        "01:000003": False,
        "01:000004": False,
        "01:000005": False,
        "01:000006": False,
    }


def _runtime_zone(index: str, sensor: str | None, *actuators: str) -> Any:
    return SimpleNamespace(
        tcs=SimpleNamespace(id=CTL),
        index=index,
        sensor=SimpleNamespace(id=sensor) if sensor else None,
        actuators=[SimpleNamespace(id=a) for a in actuators],
    )


def _learned(schema: dict, zones: list, devices: list | None = None) -> Any:
    return build_system_tree(
        schema, devices or [], {}, include_runtime=True, runtime_zones=zones
    )


def test_learned_zone_is_added_only_when_asked() -> None:
    # Arrange: zone 00 was deleted from the schema; ramses_rf still has it
    schema = {CTL: {"_class": "CTL", "zones": {}}}
    zones = [_runtime_zone("00", "03:000001", "04:000001")]

    # Act
    plain = build_system_tree(schema, [], {}, runtime_zones=zones)
    shown = _learned(schema, zones)

    # Assert: not by default; learned and badged when asked
    assert plain["systems"][0]["zones"] == []
    (zone,) = shown["systems"][0]["zones"]
    assert (zone["index"], zone["learned"]) == ("00", True)
    assert [(d["id"], d["role"], d["learned"]) for d in zone["devices"]] == [
        ("03:000001", "sensor", True),
        ("04:000001", "actuator", True),
    ]
    assert shown["systems"][0]["learned"] is False


def test_learned_devices_are_taken_out_of_other_devices() -> None:
    # Arrange: a TRV only ramses_rf has in a zone
    schema = {CTL: {"_class": "CTL", "zones": {}}}
    devices = [SimpleNamespace(id="04:000001", _SLUG="TRV")]
    zones = [_runtime_zone("00", None, "04:000001")]

    # Act
    plain = build_system_tree(schema, devices, {}, runtime_zones=zones)
    shown = _learned(schema, zones, devices)

    # Assert: an orphan without the view, placed in its zone with it
    assert [d["id"] for d in plain["other_devices"]] == ["04:000001"]
    assert shown["other_devices"] == []


def test_schema_zone_keeps_its_devices_and_gets_the_learned_ones() -> None:
    # Arrange: the schema has zone 00 with a sensor; ramses_rf has more
    schema = {
        CTL: {
            "_class": "CTL",
            "zones": {"00": {"sensor": "03:000001"}},
        }
    }
    zones = [_runtime_zone("00", "03:000009", "04:000001")]

    # Act
    tree = _learned(schema, zones)

    # Assert: the schema's sensor stays; the TRV is added as learned
    (zone,) = tree["systems"][0]["zones"]
    assert zone["learned"] is False
    assert [(d["id"], d["learned"]) for d in zone["devices"]] == [
        ("03:000001", False),
        ("04:000001", True),
    ]


def test_learned_system_is_flagged() -> None:
    # Arrange: a controller only ramses_rf has a zone for
    zones = [_runtime_zone("00", None)]

    # Act
    tree = _learned({}, zones)

    # Assert
    (system,) = tree["systems"]
    assert (system["id"], system["learned"]) == (CTL, True)


def test_zone_node_has_its_schema_name() -> None:
    # Arrange: an empty zone with a name, one without
    schema = {
        "01:087800": {
            "_class": "CTL",
            "zones": {"00": {"_name": "Hall"}, "01": {}},
        }
    }

    # Act
    tree = build_system_tree(schema, [], {})

    # Assert
    names = {z["index"]: z["name"] for z in tree["systems"][0]["zones"]}
    assert names == {"00": "Hall", "01": None}


def test_controller_gateway_and_device_carry_their_schema_name() -> None:
    # Arrange
    schema = {
        "main_tcs": "01:087800",
        "01:087800": {
            "_class": "CTL",
            "_name": "Main",
            "zones": {"00": {"actuators": ["04:157419"]}},
        },
        "04:157419": {"_class": "TRV", "_name": "Hall"},
        "18:109940": {"_class": "HGI", "_name": "MQTT"},
    }

    # Act
    tree = build_system_tree(schema, [], {})

    # Assert
    (system,) = tree["systems"]
    assert system["schema_name"] == "Main"
    assert system["zones"][0]["devices"][0]["schema_name"] == "Hall"
    assert tree["gateways"][0]["schema_name"] == "MQTT"
    assert tree["device_names"] == {
        "01:087800": "Main",
        "04:157419": "Hall",
        "18:109940": "MQTT",
    }


def test_a_controller_gets_no_zone_hint() -> None:
    # Arrange: the scan has a TRV the controller controls in bound_to
    seen = {"bound_to": "04:120170", "zone_index": "00"}

    # Act
    hints = scan_zone_hints(
        [
            {"device_id": "01:087800", **seen},
            {"device_id": "23:087800", **seen},
            {"device_id": "22:014440", "bound_to": "01:087800", "zone_index": "00"},
        ]
    )

    # Assert
    assert hints == {"22:014440": ("01:087800", "00")}


def test_scan_zone_hints_prefer_the_sticky_metadata() -> None:
    # Arrange: the raw scan-engine fields are null (no current evidence)
    # but the sticky metadata holds the last-known inference
    hints = scan_zone_hints(
        [
            {
                "device_id": "04:000001",
                "bound_to": None,
                "zone_index": None,
                "scan_bound_to": "01:087800",
                "scan_zone_index": "03",
            },
            # Both present: the sticky pair wins.
            {
                "device_id": "04:000002",
                "bound_to": "01:999999",
                "zone_index": "09",
                "scan_bound_to": "01:087800",
                "scan_zone_index": "07",
            },
            # Half a sticky pair: fall back to the raw pair as a whole.
            {
                "device_id": "04:000003",
                "bound_to": "01:087800",
                "zone_index": "5",
                "scan_bound_to": "01:999999",
                "scan_zone_index": None,
            },
            # No sticky metadata (older ramses_cc): the raw pair rules.
            {
                "device_id": "04:000004",
                "bound_to": "01:087800",
                "zone_index": "5",
            },
        ]
    )

    # Assert
    assert hints == {
        "04:000001": ("01:087800", "03"),
        "04:000002": ("01:087800", "07"),
        "04:000003": ("01:087800", "05"),
        "04:000004": ("01:087800", "05"),
    }


@pytest.mark.parametrize(
    ("port", "shown"),
    [
        ("mqtt://me:secret@broker:1883/RAMSES", "mqtt://***@broker:1883/RAMSES"),
        ("mqtt://me:s/e@c?r#t@broker", "mqtt://***@broker"),
        ("mqtt://secret@broker", "mqtt://***@broker"),
        ("mqtt://broker:1883", "mqtt://broker:1883"),
        ("/dev/ttyACM0", "/dev/ttyACM0"),
        ("mqtt_ha", "mqtt_ha"),
        (None, None),
    ],
)
def test_the_login_of_a_gateway_port_is_masked(
    port: str | None, shown: str | None
) -> None:
    # Arrange
    pool = [{"hgi_id": "18:109940", "port_name": port, "connected": True}]

    # Act
    tree = build_system_tree({}, [], {}, pool_status=pool, with_port=True)

    # Assert: nothing of the login, also where the address is shown
    assert tree["gateways"][0]["pool"]["port_name"] == shown
    assert "secret" not in str(tree)


@pytest.mark.parametrize(
    ("port", "preferred", "connection"),
    [
        ("mqtt://me:secret@broker:1883", None, "mqtt"),
        ("mqtt_ha", None, "mqtt"),
        ("mqtt_ha://18:109940", "usb", "mqtt"),
        ("zigbee://00:11/1/2/3/4/5/6", None, "zigbee"),
        ("rfc2217://host:5000", None, "network"),
        ("socket://host:5000", None, "network"),
        ("/dev/ttyACM0", "mqtt", "usb"),
        ("COM4", None, "usb"),
        # Not known from the port: the one preferred in the schema
        ("spy://x", "mqtt", "mqtt"),
        (None, "zigbee", "zigbee"),
        (None, "", None),
        ("spy://x", None, None),
    ],
)
def test_a_gateway_has_its_connection_and_no_address(
    port: str | None, preferred: str | None, connection: str | None
) -> None:
    # Arrange
    schema = {"18:109940": {"_class": "HGI", "_preferred_type": preferred}}
    pool = [{"hgi_id": "18:109940", "port_name": port, "connected": True}]

    # Act
    tree = build_system_tree(schema, [], {}, pool_status=pool)

    # Assert
    (gwy,) = tree["gateways"]
    assert gwy["transport"] == connection
    assert "port_name" not in gwy["pool"]
    assert port is None or port not in str(tree)


@pytest.mark.parametrize("usb_first", [True, False])
def test_a_gateway_in_the_pool_twice_shows_the_one_online(usb_first: bool) -> None:
    # Arrange: the same gateway by USB (online) and MQTT (lost)
    usb = {
        "hgi_id": "18:109940",
        "port_name": "/dev/ttyACM0",
        "connected": True,
        "availability": "ONLINE",
    }
    mqtt = {
        "hgi_id": "18:109940",
        "port_name": "mqtt_ha",
        "connected": False,
        "availability": "OFFLINE",
    }
    pool = [usb, mqtt] if usb_first else [mqtt, usb]

    # Act
    tree = build_system_tree({}, [], {}, pool_status=pool)

    # Assert
    (gwy,) = tree["gateways"]
    assert gwy["transport"] == "usb"
    assert gwy["pool"]["connected"] is True


def test_placements_find_a_device_everywhere_in_the_schema() -> None:
    # Arrange: two controllers with the same zone number
    schema = {
        "main_tcs": "01:000001",
        "01:000001": {
            "system": {"appliance_control": "10:000001"},
            "stored_hotwater": {
                "sensor": "07:000001",
                "hotwater_valve": "13:000001",
                "heating_valve": None,
            },
            "underfloor_heating": {"02:000001": {"circuits": {}}},
            "orphans": ["04:000009", "04:000002"],
            "zones": {"03": {"sensor": "34:000001", "actuators": ["04:000001"]}},
        },
        "01:000002": {
            "zones": {"03": {"sensor": "04:000002", "actuators": ["04:000002"]}},
        },
        "orphans_heat": ["04:000008"],
        "04:000008": {"_owner": "me"},
    }

    # Act / Assert: a zone wins from the orphans of another controller, and
    # a device in no system is not there
    assert placements(schema) == {
        "34:000001": ("01:000001", "03"),
        "04:000001": ("01:000001", "03"),
        "04:000002": ("01:000002", "03"),
        "10:000001": ("01:000001", None),
        "07:000001": ("01:000001", None),
        "13:000001": ("01:000001", None),
        "02:000001": ("01:000001", None),
        "04:000009": ("01:000001", None),
    }


def test_placements_of_a_schema_with_empty_parts() -> None:
    empty = {"system": None, "stored_hotwater": {}, "orphans": None}
    zones = {"00": None, "01": {"sensor": None, "actuators": None}}
    assert placements({}) == {}
    assert placements({"01:000001": {**empty, "zones": zones}}) == {}
    assert placements({"01:000001": {**empty, "zones": None}}) == {}


def test_placements_have_the_devices_of_a_fan_under_it() -> None:
    # Arrange: a fan with both lists, and devices that only say "_bound"
    schema = {
        "32:000001": {
            "_class": "FAN",
            "_bound": "37:000001",
            "remotes": ["37:000001"],
            "sensors": ["37:000002"],
        },
        "37:000001": {"_class": "REM", "_bound": "32:000009"},
        "37:000003": {"_class": "REM", "_bound": "32:000001"},
        "37:000004": {"_class": "REM", "_bound": None},
        "32:000002": {"_class": "FAN", "_bound": "37:000005"},
        "32:000003": {"remotes": [], "_bound": "37:000006"},
        "32:000004": {"_class": "FAN", "_bound": ["37:000001"], "remotes": None},
        "32:000005": {"_class": "HUM", "_bound": "not an id"},
        "orphans_hvac": ["32:000005"],
    }

    # Act / Assert: the list of a fan wins from "_bound", and a fan is
    # under nothing, also when it names its remote
    assert placements(schema) == {
        "37:000001": ("32:000001", None),
        "37:000002": ("32:000001", None),
        "37:000003": ("32:000001", None),
    }


def test_other_devices_say_which_are_of_ventilation() -> None:
    # Arrange: placed fans/remotes go in ventilation; unassigned ones stay
    # in other_devices with ventilation=True alongside heat orphans
    schema = {
        **SCHEMA,
        "37:000001": {"_class": "REM"},
        "32:000002": {"remotes": ["37:000001"]},
        "29:000006": {"_class": "REM"},
        "04:000003": {"_class": "TRV"},
    }
    devices = [
        SimpleNamespace(id="37:000004", _SLUG="CO2"),
        SimpleNamespace(id="13:000005", _SLUG="BDR"),
        SimpleNamespace(id="32:000002", _SLUG="DEV"),
    ]

    # Act
    tree = build_system_tree(schema, devices, {})

    # Assert
    assert [v["id"] for v in tree["ventilation"]] == [
        "32:000002",
        "32:155617",
    ]
    assert [r["id"] for r in tree["ventilation"][0]["remotes"]] == ["37:000001"]
    assert {d["id"]: d["ventilation"] for d in tree["other_devices"]} == {
        "29:000006": True,
        "37:000004": True,
        "04:000003": False,
        "13:000005": False,
    }


def test_ventilation_system_from_orcon_schema_excludes_foreign_fan() -> None:
    # Arrange: real Orcon layout with physical REM, faked command REM,
    # DIS, CO2 sensor, and a neighbour's blocked FAN (not-me)
    schema = {
        "_owner": "me",
        "29:176861": {"_class": "REM", "_owner": "me"},
        "32:153289": {
            "_bound": "37:168270",
            "_class": "FAN",
            "_name": "Attic Orcon",
            "_owner": "me",
            "_scheme": "orcon",
            "remotes": ["29:176861", "37:168270", "37:169161"],
            "sensors": ["37:126776"],
        },
        "37:126776": {"_class": "CO2", "_owner": "me"},
        "37:154519": {"_class": "FAN", "_owner": "not-me"},
        "37:168270": {
            "_class": "REM",
            "_faked": True,
            "_owner": "me",
        },
        "37:169161": {"_class": "DIS", "_owner": "me"},
        "37:199999": {"_class": "HUM", "_bound": "32:153289", "_owner": "me"},
    }
    entities = _entities(
        ("32:153289", "climate.fan_32_153289"),
        ("32:153289-fan_info", "sensor.32_153289_fan_info"),
        ("37:126776-co2_level", "sensor.37_126776_co2_level"),
    )

    # Act
    tree = build_system_tree(schema, [], entities)

    # Assert: only our FAN is in ventilation; neighbour's is excluded
    (fan,) = tree["ventilation"]
    assert fan["id"] == "32:153289"
    assert fan["accepted"] is True
    assert fan["scheme"] == "orcon"
    assert fan["bound_remote"] == "37:168270"
    assert fan["schema_name"] == "Attic Orcon"
    assert fan["entities"] == [
        "climate.fan_32_153289",
        "sensor.32_153289_fan_info",
    ]
    assert [
        (r["id"], r["type"], r["faked"], r["bound_command"]) for r in fan["remotes"]
    ] == [
        ("29:176861", "REM", False, False),
        ("37:168270", "REM", True, True),
        ("37:169161", "DIS", False, False),
    ]
    assert [(s["id"], s["type"]) for s in fan["sensors"]] == [
        ("37:126776", "CO2"),
        ("37:199999", "HUM"),
    ]
    assert fan["sensors"][0]["entities"] == ["sensor.37_126776_co2_level"]
    assert tree["other_devices"] == []
