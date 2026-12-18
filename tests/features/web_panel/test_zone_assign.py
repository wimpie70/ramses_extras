"""Tests for putting a device in a zone (web_panel zone_assign)."""

import pytest

from custom_components.ramses_extras.features.web_panel.zone_assign import (
    ZONE_CLASSES,
    ZoneAssignError,
    add_zone,
    assign_to_zone,
    delete_zone,
    remove_from_zone,
    zone_index,
    zone_of,
    zone_role,
)


def _schema() -> dict:
    return {
        "_owner": "me",
        "main_tcs": "01:087800",
        "device_comments": {
            "22:014440": "Likely THM. bound to 01:087800. zone 05. RSSI -60."
        },
        "orphans_heat": ["22:014440", "04:000009"],
        "01:087800": {
            "_class": "CTL",
            "zones": {
                "00": {"actuators": ["04:157419"], "class": "radiator_valve"},
                "07": {"actuators": ["04:116909"], "class": "radiator_valve"},
            },
        },
        "04:157419": {"_class": "TRV", "_owner": "me"},
    }


def test_thermostat_becomes_zone_sensor() -> None:
    # Arrange
    schema = _schema()

    # Act
    new = assign_to_zone(schema, "22:014440", "DT2", "01:087800", "00")

    # Assert: sensor of the zone, out of the orphans, typed and owned
    zone = new["01:087800"]["zones"]["00"]
    assert zone["sensor"] == "22:014440"
    assert zone["actuators"] == ["04:157419"]
    assert new["orphans_heat"] == ["04:000009"]
    assert new["22:014440"] == {"_class": "DT2", "_owner": "me"}
    assert "zone 00" in new["device_comments"]["22:014440"]
    assert "zone 05" not in new["device_comments"]["22:014440"]
    # The given schema is not changed
    assert schema["orphans_heat"] == ["22:014440", "04:000009"]


def test_valve_becomes_actuator_and_moves_from_other_zone() -> None:
    # Arrange
    schema = _schema()

    # Act: 04:157419 moves from zone 00 to zone 07
    new = assign_to_zone(schema, "04:157419", "TRV", "01:087800", "07")

    # Assert
    zones = new["01:087800"]["zones"]
    assert zones["00"]["actuators"] == []
    assert zones["07"]["actuators"] == ["04:116909", "04:157419"]
    assert new["04:157419"] == {"_class": "TRV", "_owner": "me"}


def test_new_zone_of_valves_gets_radiator_class() -> None:
    # Act
    new = assign_to_zone(_schema(), "04:000009", "TRV", "01:087800", "3")

    # Assert
    assert new["01:087800"]["zones"]["03"] == {
        "actuators": ["04:000009"],
        "class": "radiator_valve",
    }


def test_thermostat_replaces_a_valve_standing_in_as_sensor() -> None:
    # Arrange: the zone's valve is also its sensor
    schema = _schema()
    schema["01:087800"]["zones"]["00"]["sensor"] = "04:157419"

    # Act
    new = assign_to_zone(schema, "22:014440", "THM", "01:087800", "00")

    # Assert: the thermostat is the sensor, the valve stays an actuator
    zone = new["01:087800"]["zones"]["00"]
    assert zone["sensor"] == "22:014440"
    assert zone["actuators"] == ["04:157419"]


def test_zone_with_a_thermostat_refuses_another() -> None:
    # Arrange
    schema = _schema()
    schema["01:087800"]["zones"]["00"]["sensor"] = "34:000001"

    # Act / Assert
    with pytest.raises(ZoneAssignError) as err:
        assign_to_zone(schema, "22:014440", "THM", "01:087800", "00")
    assert err.value.code == "sensor_taken"


@pytest.mark.parametrize(
    ("device_type", "index", "code"),
    [("FAN", "00", "not_zone_device"), ("THM", "zz", "invalid_zone")],
)
def test_refused(device_type: str, index: str, code: str) -> None:
    # Act / Assert
    with pytest.raises(ZoneAssignError) as err:
        assign_to_zone(_schema(), "22:014440", device_type, "01:087800", index)
    assert err.value.code == code


def test_helpers() -> None:
    # Assert
    assert zone_role("thm") == "sensor"
    assert zone_role("BDR") == "actuator"
    assert zone_role(None) is None
    assert zone_index("7") == "07"
    assert zone_index("0a") == "0A"
    assert zone_index("10") is None


def test_take_device_out_of_its_zone() -> None:
    # Arrange: 04:157419 in zone 00, with a comment naming that zone
    schema = _schema()
    schema["device_comments"]["04:157419"] = "Likely TRV. zone 00. RSSI -62."

    # Act
    new = remove_from_zone(schema, "04:157419")

    # Assert: out of the zone, in orphans_heat, still typed, no zone in
    # its comment
    assert new["01:087800"]["zones"]["00"]["actuators"] == []
    assert new["orphans_heat"] == ["22:014440", "04:000009", "04:157419"]
    assert new["04:157419"]["_class"] == "TRV"
    assert new["device_comments"]["04:157419"] == "Likely TRV. RSSI -62."
    assert zone_of(new, "04:157419") is None


def test_take_out_a_device_in_no_zone_is_refused() -> None:
    # Act / Assert
    with pytest.raises(ZoneAssignError) as err:
        remove_from_zone(_schema(), "22:014440")
    assert err.value.code == "not_in_zone"


def test_zone_of() -> None:
    # Assert
    assert zone_of(_schema(), "04:116909") == ("01:087800", "07")


def test_add_empty_zone() -> None:
    # Arrange
    schema = _schema()

    # Act
    new = add_zone(schema, "01:087800", "3")

    # Assert: an empty zone, in upper-case two-digit form; input intact
    assert new["01:087800"]["zones"]["03"] == {}
    assert "03" not in schema["01:087800"]["zones"]


def test_add_zone_with_class() -> None:
    # Act
    new = add_zone(_schema(), "01:087800", "0a", "underfloor_heating")

    # Assert
    zone = new["01:087800"]["zones"]["0A"]
    assert zone == {"class": "underfloor_heating"}


def test_add_zone_to_a_controller_without_zones() -> None:
    # Arrange
    schema = {"01:087800": {"_class": "CTL"}}

    # Act
    new = add_zone(schema, "01:087800", "00")

    # Assert
    assert new["01:087800"]["zones"] == {"00": {}}


@pytest.mark.parametrize(
    ("controller", "index", "zone_class", "code"),
    [
        ("01:087800", "07", None, "zone_exists"),
        ("01:087800", "XX", None, "invalid_zone"),
        ("01:087800", "10", None, "invalid_zone"),
        ("01:087800", "01", "bogus", "invalid_class"),
        ("01:999999", "01", None, "unknown_controller"),
    ],
)
def test_add_zone_refused(
    controller: str, index: str, zone_class: str | None, code: str
) -> None:
    # Act / Assert
    with pytest.raises(ZoneAssignError) as err:
        add_zone(_schema(), controller, index, zone_class)
    assert err.value.code == code


def test_zone_classes_are_the_ramses_rf_ones() -> None:
    # Arrange: every class must pass the ramses_rf schema check
    pytest.importorskip("ramses_rf")
    from ramses_rf.schemas import SCH_GLOBAL_SCHEMAS

    # Act / Assert
    for zone_class in ZONE_CLASSES:
        zone = {"class": zone_class}
        SCH_GLOBAL_SCHEMAS({"01:087800": {"zones": {"00": zone}}})


def test_delete_zone_orphans_its_devices() -> None:
    # Arrange
    schema = _schema()
    zone = schema["01:087800"]["zones"]["07"]
    zone["sensor"] = "03:000007"
    zone["actuators"] = ["04:000007", "13:000007"]

    # Act
    new = delete_zone(schema, "01:087800", "7")

    # Assert: the zone is gone, its devices are orphans, input intact
    assert "07" not in new["01:087800"]["zones"]
    assert "00" in new["01:087800"]["zones"]
    for dev in ("03:000007", "04:000007", "13:000007"):
        assert dev in new["orphans_heat"]
    assert "07" in schema["01:087800"]["zones"]


def test_delete_empty_zone() -> None:
    # Arrange
    schema = add_zone(_schema(), "01:087800", "04")

    # Act
    new = delete_zone(schema, "01:087800", "04")

    # Assert
    assert "04" not in new["01:087800"]["zones"]
    assert new["orphans_heat"] == schema["orphans_heat"]


@pytest.mark.parametrize(
    ("controller", "index", "code"),
    [
        ("01:087800", "05", "no_such_zone"),
        ("01:087800", "XX", "invalid_zone"),
        ("01:999999", "00", "unknown_controller"),
    ],
)
def test_delete_zone_refused(controller: str, index: str, code: str) -> None:
    # Act / Assert
    with pytest.raises(ZoneAssignError) as err:
        delete_zone(_schema(), controller, index)
    assert err.value.code == code
