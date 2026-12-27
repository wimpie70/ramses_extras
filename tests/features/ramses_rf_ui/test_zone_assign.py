"""Tests for putting a device in a zone (ramses_rf_ui zone_assign)."""

from typing import Any

import pytest

from custom_components.ramses_extras.features.ramses_rf_ui.zone_assign import (
    ZONE_CLASSES,
    ZoneAssignError,
    add_zone,
    assign_to_zone,
    delete_zone,
    is_ventilation,
    remove_from_zone,
    rename_zone,
    set_device_name,
    set_device_owner,
    set_main_tcs,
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


def test_moves_to_the_same_zone_number_of_another_controller() -> None:
    # Arrange: heard on the first controller, in zone 00
    schema = _schema()
    schema["01:222222"] = {"_class": "CTL", "zones": {"00": {}}}
    schema["device_comments"]["04:157419"] = (
        "Likely TRV. bound to 01:087800. zone 00. RSSI -62."
    )

    # Act
    new = assign_to_zone(schema, "04:157419", "TRV", "01:222222", "00")

    # Assert: only there, and its comment does not put it back
    assert new["01:087800"]["zones"]["00"]["actuators"] == []
    assert new["01:222222"]["zones"]["00"]["actuators"] == ["04:157419"]
    assert (
        new["device_comments"]["04:157419"]
        == "Likely TRV. bound to 01:222222. zone 00. RSSI -62."
    )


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


@pytest.mark.parametrize(
    "zone",
    [
        {"sensor": "04:157419", "actuators": ["04:157419", "04:000008"]},
        {"sensor": "04:157419"},
        {"actuators": ["04:157419", "04:000008"]},
        {"sensor": "22:014440", "actuators": ["04:157419", "04:000008"]},
    ],
)
def test_same_zone_and_type_changes_nothing(zone: dict) -> None:
    # Arrange: a valve in its zone, also as (or without) the sensor
    schema = _schema()
    schema["orphans_heat"] = []
    schema["01:087800"]["zones"]["00"] = {"class": "radiator_valve", **zone}

    # Act
    new = assign_to_zone(schema, "04:157419", "TRV", "01:087800", "00")

    # Assert: still the sensor when it was, in the same place in the list
    assert new == schema


def test_a_valve_that_was_only_the_sensor_is_added_when_not_typed_yet() -> None:
    # Arrange: the schema does not say it is a valve
    schema = _schema()
    schema["01:087800"]["zones"]["00"] = {"sensor": "04:000007"}

    # Act
    new = assign_to_zone(schema, "04:000007", "TRV", "01:087800", "00")

    # Assert
    zone = new["01:087800"]["zones"]["00"]
    assert (zone["sensor"], zone["actuators"]) == ("04:000007", ["04:000007"])


def test_a_type_corrected_from_sensor_to_actuator_frees_the_sensor() -> None:
    # Arrange: saved as a thermostat by mistake
    schema = _schema()
    schema["04:157419"]["_class"] = "THM"
    schema["01:087800"]["zones"]["00"] = {"sensor": "04:157419"}

    # Act
    new = assign_to_zone(schema, "04:157419", "TRV", "01:087800", "00")

    # Assert
    zone = new["01:087800"]["zones"]["00"]
    assert "sensor" not in zone
    assert zone["actuators"] == ["04:157419"]


def test_a_relay_does_not_stay_the_sensor() -> None:
    # Arrange
    schema = _schema()
    schema["01:087800"]["zones"]["00"]["sensor"] = "04:157419"

    # Act: the "valve" is a relay, which measures nothing
    new = assign_to_zone(schema, "04:157419", "BDR", "01:087800", "00")

    # Assert
    zone = new["01:087800"]["zones"]["00"]
    assert "sensor" not in zone
    assert zone["actuators"] == ["04:157419"]


def test_a_valve_that_moves_takes_nothing_of_its_old_zone_along() -> None:
    # Arrange: sensor and actuator of zone 00
    schema = _schema()
    schema["01:087800"]["zones"]["00"]["sensor"] = "04:157419"

    # Act
    new = assign_to_zone(schema, "04:157419", "TRV", "01:087800", "07")

    # Assert
    zones = new["01:087800"]["zones"]
    assert "sensor" not in zones["00"]
    assert zones["00"]["actuators"] == []
    assert "sensor" not in zones["07"]
    assert zones["07"]["actuators"] == ["04:116909", "04:157419"]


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


def test_add_zone_with_a_name() -> None:
    # Act
    new = add_zone(_schema(), "01:087800", "03", "radiator_valve", " Hall ")
    blank = add_zone(_schema(), "01:087800", "04", None, "  ")

    # Assert: the name is trimmed; a blank one is left out
    assert new["01:087800"]["zones"]["03"] == {
        "class": "radiator_valve",
        "_name": "Hall",
    }
    assert blank["01:087800"]["zones"]["04"] == {}


def test_rename_zone_without_devices() -> None:
    # Arrange: a zone with no sensor or actuators
    schema = {"01:087800": {"zones": {"05": {}}}}

    # Act
    new = rename_zone(schema, "01:087800", "5", "Garage")

    # Assert
    assert new["01:087800"]["zones"]["05"] == {"_name": "Garage"}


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


def test_assign_to_unknown_controller_is_refused() -> None:
    # Act / Assert: no system is invented for a mistyped controller
    with pytest.raises(ZoneAssignError) as err:
        assign_to_zone(_schema(), "04:000009", "TRV", "01:999999", "00")
    assert err.value.code == "unknown_controller"


def test_rename_zone_sets_the_name_and_keeps_the_rest() -> None:
    # Arrange
    schema = _schema()

    # Act
    new = rename_zone(schema, "01:087800", "7", " Living room ")

    # Assert: only the name changed; the given schema is untouched
    zone = new["01:087800"]["zones"]["07"]
    assert zone["_name"] == "Living room"
    assert zone["actuators"] == ["04:116909"]
    assert "_name" not in schema["01:087800"]["zones"]["07"]


def test_rename_zone_with_a_blank_name_removes_it() -> None:
    # Arrange
    schema = rename_zone(_schema(), "01:087800", "7", "Living room")

    # Act
    new = rename_zone(schema, "01:087800", "7", "   ")

    # Assert: the name is gone, the rest of the zone stays
    zone = new["01:087800"]["zones"]["07"]
    assert "_name" not in zone
    assert zone["actuators"] == ["04:116909"]


def test_rename_zone_blank_without_a_name_changes_nothing() -> None:
    # Arrange
    schema = _schema()

    # Act
    new = rename_zone(schema, "01:087800", "7", "")

    # Assert
    assert new == schema


@pytest.mark.parametrize(
    ("ctl", "idx", "name", "code"),
    [
        ("01:999999", "07", "Hall", "unknown_controller"),
        ("01:087800", "09", "Hall", "no_such_zone"),
        ("01:087800", "zz", "Hall", "invalid_zone"),
    ],
)
def test_rename_zone_refused(ctl: str, idx: str, name: str, code: str) -> None:
    # Arrange / Act
    with pytest.raises(ZoneAssignError) as err:
        rename_zone(_schema(), ctl, idx, name)

    # Assert
    assert err.value.code == code


def test_set_main_tcs_sets_the_controller() -> None:
    # Arrange
    schema = _schema()

    # Act
    new = set_main_tcs(schema, "01:087800")
    other = {**schema, "01:226586": {"_class": "CTL", "zones": {}}}
    switched = set_main_tcs(other, "01:226586")

    # Assert
    assert new["main_tcs"] == "01:087800"
    assert switched["main_tcs"] == "01:226586"
    assert schema["main_tcs"] == "01:087800"
    assert other["main_tcs"] == "01:087800"


@pytest.mark.parametrize(
    ("ctl", "code"),
    [("01:999999", "unknown_controller"), ("04:116909", "not_a_controller")],
)
def test_set_main_tcs_refused(ctl: str, code: str) -> None:
    # Arrange / Act
    with pytest.raises(ZoneAssignError) as err:
        set_main_tcs(_schema(), ctl)

    # Assert
    assert err.value.code == code


def test_set_device_owner_sets_the_trait() -> None:
    # Arrange
    schema = _schema()
    schema["18:000001"] = {"_class": "HGI", "_owner": "henk"}
    schema["18:000002"] = {"_class": "HGI", "_owner": "piet"}
    schema["04:116909"] = {"_class": "TRV", "_owner": "henk"}

    # Act
    new = set_device_owner(schema, "04:116909", " piet ")

    # Assert: a gateway's owner, trimmed; the given schema is unchanged
    assert new["04:116909"]["_owner"] == "piet"
    assert schema["04:116909"]["_owner"] == "henk"


def test_set_device_owner_refuses_a_name_that_is_no_gateway_owner() -> None:
    # Arrange
    schema = _schema()
    schema["18:000001"] = {"_class": "HGI", "_owner": "henk"}
    schema["04:116909"] = {"_class": "TRV", "_owner": "henk"}

    # Act
    with pytest.raises(ZoneAssignError) as err:
        set_device_owner(schema, "04:116909", "neighbour")

    # Assert: typing an owner is for a gateway only
    assert err.value.code == "owner_not_allowed"


def test_a_gateway_can_take_any_owner() -> None:
    # Arrange
    schema = {"_owner": "me", "18:000001": {"_class": "HGI"}}

    # Act
    new = set_device_owner(schema, "18:000001", "neighbour")

    # Assert
    assert new["18:000001"]["_owner"] == "neighbour"


@pytest.mark.parametrize(
    ("dev", "owner", "code"),
    [
        ("04:999999", "me", "unknown_device"),
        ("01:087800", "  ", "invalid_owner"),
    ],
)
def test_set_device_owner_refused(dev: str, owner: str, code: str) -> None:
    # Arrange / Act
    with pytest.raises(ZoneAssignError) as err:
        set_device_owner(_schema(), dev, owner)

    # Assert
    assert err.value.code == code


def test_a_gateway_owner_also_becomes_the_schema_owner_if_none() -> None:
    # Arrange: no root owner yet; the gateway is in the schema
    schema = {"18:000001": {"_class": "HGI"}}

    # Act
    new = set_device_owner(schema, "18:000001", "henk")

    # Assert: as when ramses_cc adopts a gateway
    assert new["18:000001"]["_owner"] == "henk"
    assert new["_owner"] == "henk"


@pytest.mark.parametrize("set_root", [False, True])
def test_the_devices_of_me_follow_when_the_schema_gets_its_first_owner(
    set_root: bool,
) -> None:
    # Arrange: without a root owner, ramses_cc takes it as "me"
    schema = _owned_schema()
    del schema["_owner"]
    schema["01:000001"]["_owner"] = schema["04:000001"]["_owner"] = "me"

    # Act
    new = set_device_owner(schema, "18:000001", "jan", set_root=set_root)

    # Assert: ramses_cc would block a device that is still of "me"
    assert new["_owner"] == "jan"
    assert new["18:000001"]["_owner"] == "jan"
    assert new["01:000001"]["_owner"] == "jan"
    assert new["04:000001"]["_owner"] == "jan"
    assert new["04:000002"]["_owner"] == "piet"
    assert "_owner" not in new["04:000003"]


def test_a_gateway_owner_leaves_an_existing_schema_owner() -> None:
    # Arrange
    schema = {"_owner": "me", "18:000001": {"_class": "HGI"}}

    # Act
    new = set_device_owner(schema, "18:000001", "henk")

    # Assert
    assert new["_owner"] == "me"


def _owned_schema() -> dict:
    return {
        "_owner": "henk",
        "18:000001": {"_class": "HGI", "_owner": "henk"},
        "18:000002": {"_class": "HGI", "_owner": "piet"},
        "01:000001": {"_class": "CTL", "_owner": "henk", "zones": {}},
        "04:000001": {"_class": "TRV", "_owner": "henk"},
        "04:000002": {"_class": "TRV", "_owner": "piet"},
        "04:000003": {"_class": "TRV"},
    }


def test_a_new_gateway_owner_is_not_followed_without_set_root() -> None:
    # Arrange
    schema = _owned_schema()

    # Act
    new = set_device_owner(schema, "18:000001", "jan")

    # Assert: only the gateway changes — ramses_cc mass-renames devices
    # when the schema's own owner is renamed, not when one gateway is
    # tagged with another owner (that way tagging a foreign gateway
    # cannot re-own the devices of every gateway sharing the old name)
    assert new["_owner"] == "henk"
    assert new["18:000001"]["_owner"] == "jan"
    assert new["01:000001"]["_owner"] == "henk"
    assert new["04:000001"]["_owner"] == "henk"
    assert new["04:000002"]["_owner"] == "piet"
    # the given schema is unchanged
    assert schema["04:000001"]["_owner"] == "henk"


def test_a_device_can_keep_an_existing_foreign_owner() -> None:
    # Arrange: a multi-dwelling device carries an owner no gateway has
    schema = _owned_schema()
    schema["04:000001"]["_owner"] = "neighbour"

    # Act: the same owner is written again (e.g. an untouched form)
    new = set_device_owner(schema, "04:000001", "neighbour")

    # Assert: accepted, as ramses_cc keeps such owners representable
    assert new["04:000001"]["_owner"] == "neighbour"


def test_a_gateway_with_no_owner_yet_changes_nothing_else() -> None:
    # Arrange: the gateway has no owner, so there is no previous owner
    schema = _owned_schema()
    del schema["18:000001"]["_owner"]

    # Act
    new = set_device_owner(schema, "18:000001", "jan")

    # Assert
    assert new["_owner"] == "henk"
    assert new["04:000001"]["_owner"] == "henk"


def test_a_device_owner_change_does_not_rename_others() -> None:
    # Arrange: a TRV takes another gateway's owner
    schema = _owned_schema()

    # Act
    new = set_device_owner(schema, "04:000001", "piet")

    # Assert: only that device
    assert new["04:000001"]["_owner"] == "piet"
    assert new["01:000001"]["_owner"] == "henk"
    assert new["_owner"] == "henk"


def test_a_gateway_owner_can_also_become_the_schema_owner() -> None:
    # Arrange
    schema = _owned_schema()
    del schema["18:000001"]["_owner"]

    # Act: the gateway gets "jan", and the schema's own owner follows
    new = set_device_owner(schema, "18:000001", "jan", set_root=True)

    # Assert: devices with the previous own owner follow too
    assert new["18:000001"]["_owner"] == "jan"
    assert new["_owner"] == "jan"
    assert new["04:000001"]["_owner"] == "jan"
    assert new["04:000002"]["_owner"] == "piet"


def test_set_root_does_nothing_for_another_device() -> None:
    # Arrange
    schema = _owned_schema()

    # Act
    new = set_device_owner(schema, "04:000001", "piet", set_root=True)

    # Assert: only a gateway can change the schema's own owner
    assert new["_owner"] == "henk"
    assert new["01:000001"]["_owner"] == "henk"


def test_the_notice_fix_brings_a_foreign_gateway_back() -> None:
    # Arrange: the real case: schema "me", gateway and controller "HomeG"
    schema = {
        "_owner": "me",
        "01:087800": {"_owner": "HomeG"},
        "18:109940": {"_class": "HGI", "_owner": "HomeG"},
    }

    # Act: the notice's button gives the gateway its own owner, with set_root
    new = set_device_owner(schema, "18:109940", "HomeG", set_root=True)

    # Assert: the schema's own owner is now the gateway's
    assert new["_owner"] == "HomeG"
    assert new["18:109940"]["_owner"] == "HomeG"
    assert new["01:087800"]["_owner"] == "HomeG"


def test_a_foreign_gateway_can_become_ours_alone() -> None:
    # Arrange: our own controller, and a gateway tagged as a neighbour's
    schema = {
        "_owner": "me",
        "01:087800": {"_owner": "me"},
        "01:000002": {"_owner": "neighbor"},
        "18:199999": {"_class": "HGI", "_owner": "neighbor"},
    }

    # Act: the note's "Use this gateway as mine"
    new = set_device_owner(schema, "18:199999", "me")

    # Assert: nothing but the gateway changed
    assert new == {**schema, "18:199999": {"_class": "HGI", "_owner": "me"}}


def test_set_device_name_sets_and_clears_the_schema_name() -> None:
    # Arrange: a controller, a gateway and a valve
    schema = {
        "01:087800": {"_class": "CTL", "zones": {}},
        "18:109940": {"_class": "HGI"},
        "04:157419": {"_class": "TRV", "_owner": "me"},
    }

    # Act
    named = schema
    for dev, name in (
        ("01:087800", " Main "),
        ("18:109940", "MQTT"),
        ("04:157419", "Hall"),
    ):
        named = set_device_name(named, dev, name)
    cleared = set_device_name(named, "04:157419", " ")

    # Assert: only `_name` changes; the input is intact
    assert named["01:087800"]["_name"] == "Main"
    assert named["18:109940"]["_name"] == "MQTT"
    assert named["04:157419"]["_name"] == "Hall"
    assert named["04:157419"]["_owner"] == "me"
    assert cleared["04:157419"] == {"_class": "TRV", "_owner": "me"}
    assert "_name" not in schema["01:087800"]


def test_set_device_name_refuses_a_device_not_in_the_schema() -> None:
    # Act / Assert
    with pytest.raises(ZoneAssignError) as err:
        set_device_name({"01:1": {}}, "04:9", "A")
    assert err.value.code == "unknown_device"


@pytest.mark.parametrize("before", ["old", None])
def test_set_device_owner_corrects_a_wrong_or_missing_owner(
    before: str | None,
) -> None:
    # Arrange: an accepted controller, and one owner to choose from
    ctl = {"_class": "CTL", **({"_owner": before} if before else {})}
    schema = {"_owner": "me", "18:000001": {"_owner": "me"}, "01:000001": ctl}

    # Act
    new = set_device_owner(schema, "01:000001", "me")

    # Assert
    assert new["01:000001"] == {"_class": "CTL", "_owner": "me"}


@pytest.mark.parametrize(
    "traits",
    [
        {"_class": "FAN"},
        {"_class": "REM"},
        {"_class": "CO2"},
        {"_class": "HUM"},
        {"_class": "DIS"},
        {"_class": "HVC"},
        {"_class": "ventilator"},
        {"remotes": ["37:000001"]},
        {"sensors": []},
    ],
)
@pytest.mark.parametrize("picked", ["THM", "TRV"])
def test_ventilation_device_goes_in_no_zone(
    traits: dict[str, Any], picked: str
) -> None:
    # Arrange
    schema = {**_schema(), "32:155617": traits}

    # Act / Assert: whatever type was picked for it
    with pytest.raises(ZoneAssignError) as err:
        assign_to_zone(schema, "32:155617", picked, "01:087800", "00")
    assert err.value.code == "not_zone_device"
    assert "ventilation" in str(err.value)
    assert schema["32:155617"] == traits


@pytest.mark.parametrize("traits", [None, {}, {"_class": "DEV"}, {"_class": "BDR"}])
def test_other_devices_can_still_go_in_a_zone(
    traits: dict[str, Any] | None,
) -> None:
    # Arrange: not in the schema, without a type, or with one that says
    # nothing about ventilation
    schema = _schema() if traits is None else {**_schema(), "30:000001": traits}

    # Act
    new = assign_to_zone(schema, "30:000001", "THM", "01:087800", "00")

    # Assert
    assert new["01:087800"]["zones"]["00"]["sensor"] == "30:000001"


def test_the_schema_type_wins_from_the_seen_one() -> None:
    schema = {
        "32:000001": {"_class": "THM"},
        "32:000002": {"_owner": "me"},
        "32:000003": {"_class": "FAN"},
    }
    assert not is_ventilation(schema, "32:000001", "FAN")
    assert is_ventilation(schema, "32:000002", "FAN")
    assert is_ventilation(schema, "32:000003", "THM")
    # Not in the schema: only what was seen counts
    assert is_ventilation(schema, "30:000004", "FAN")
    assert not is_ventilation(schema, "30:000004", "RFG")
    assert not is_ventilation(schema, "30:000004")
