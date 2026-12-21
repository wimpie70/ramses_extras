"""Tests for what must be accepted first (ramses_rf_ui accept_gate)."""

from custom_components.ramses_extras.features.ramses_rf_ui.accept_gate import (
    accepted_roles,
    foreign_gateways,
    owner_choices,
)


def _entry(device_id: str, status: str) -> dict:
    return {"device_id": device_id, "status": status}


def test_nothing_accepted_in_an_empty_schema() -> None:
    # Arrange / Act
    roles = accepted_roles({}, [_entry("01:000001", "new")])

    # Assert
    assert roles == {"hgi": False, "controller": False}


def test_schema_entries_count_as_accepted() -> None:
    # Arrange
    schema = {
        "_owner": "me",
        "18:000001": {"_class": "HGI", "_owner": "me"},
        "01:000001": {"_class": "CTL", "_owner": "me", "zones": {}},
    }

    # Act
    roles = accepted_roles(schema)

    # Assert
    assert roles == {"hgi": True, "controller": True}


def test_scan_status_accepted_counts() -> None:
    # Arrange: accepted in the scan, not (yet) in the schema
    entries = [_entry("18:000001", "accepted"), _entry("01:000001", "new")]

    # Act
    roles = accepted_roles({}, entries)

    # Assert: the gateway only
    assert roles == {"hgi": True, "controller": False}


def test_foreign_skipped_and_disabled_do_not_count() -> None:
    # Arrange
    schema = {
        "_owner": "me",
        "18:000001": {"_class": "HGI", "_owner": "neighbour"},
        "01:000001": {"_class": "CTL", "_owner": "me", "_skipped": True},
        "01:000002": {"_class": "CTL", "_owner": "me", "_disabled": True},
    }

    # Act
    roles = accepted_roles(schema)

    # Assert
    assert roles == {"hgi": False, "controller": False}


def test_zone_ids_are_not_controllers() -> None:
    # Arrange: a zone id carrying a review note
    schema = {"01:000001_03": {"_owner": "me"}}

    # Act
    roles = accepted_roles(schema, [_entry("01:000001_03", "accepted")])

    # Assert
    assert roles["controller"] is False


def test_a_gateway_the_scan_lists_as_new_is_not_accepted() -> None:
    # Arrange: the schema holds the HGI (no owner), the scan says new
    schema = {"18:000001": {"_class": "HGI"}}

    # Act
    roles = accepted_roles(schema, [_entry("18:000001", "new")])

    # Assert: what the table shows decides
    assert roles["hgi"] is False


def test_a_schema_entry_without_an_owner_is_not_accepted() -> None:
    # Arrange: not in the scan; the schema entry has no _owner
    schema = {"18:000001": {"_class": "HGI"}}

    # Act
    roles = accepted_roles(schema)

    # Assert
    assert roles["hgi"] is False


def test_owner_choices_default_to_me() -> None:
    # Arrange / Act / Assert
    assert owner_choices({}) == ["me"]


def test_owner_choices_put_the_schema_owner_first() -> None:
    # Arrange: two gateways with different owners; the root is another
    schema = {
        "_owner": "root",
        "18:000001": {"_class": "HGI", "_owner": "henk"},
        "18:000002": {"_class": "HGI", "_owner": "piet"},
        "18:000003": {"_class": "HGI", "_owner": "henk"},
        "04:000001": {"_class": "TRV", "_owner": "other"},
    }

    # Act / Assert: the root owner is the default, then the distinct
    # gateway owners that differ from it (as ramses_cc orders them)
    assert owner_choices(schema) == ["root", "henk", "piet"]


def test_owner_choices_skip_a_disabled_gateway() -> None:
    # Arrange
    schema = {
        "18:000001": {"_class": "HGI", "_owner": "henk", "_disabled": True},
        "18:000002": {"_class": "HGI", "_owner": "piet"},
    }

    # Act / Assert: the root owner defaults to "me" when the schema
    # has none, as ramses_cc treats it
    assert owner_choices(schema) == ["me", "piet"]


def test_owner_choices_without_a_gateway_owner_use_the_root() -> None:
    # Arrange
    schema = {"_owner": "root", "18:000001": {"_class": "HGI"}}

    # Act / Assert
    assert owner_choices(schema) == ["root"]


def test_a_gateway_with_another_owner_than_the_schema_is_foreign() -> None:
    # Arrange: the schema is "me", the gateway and controller "HomeG"
    schema = {
        "_owner": "me",
        "01:087800": {"_owner": "HomeG"},
        "18:109940": {"_owner": "HomeG"},
    }

    # Act / Assert: only the gateway is reported
    assert foreign_gateways(schema) == [{"id": "18:109940", "owner": "HomeG"}]


def test_foreign_gateways_none_when_owners_match_or_unset() -> None:
    # Arrange / Act / Assert
    same = {"_owner": "me", "18:000001": {"_owner": "me"}}
    no_owner = {"_owner": "me", "18:000001": {"_class": "HGI"}}
    disabled = {
        "_owner": "me",
        "18:000001": {"_owner": "x", "_disabled": True},
    }
    assert foreign_gateways(same) == []
    assert foreign_gateways(no_owner) == []
    assert foreign_gateways(disabled) == []


def test_foreign_gateways_default_the_root_owner_to_me() -> None:
    # Arrange: the schema has no own owner; ramses_cc treats that as
    # "me", so a gateway with another owner is foreign all the same
    schema = {"18:000001": {"_owner": "HomeG"}}

    # Act / Assert
    assert foreign_gateways(schema) == [{"id": "18:000001", "owner": "HomeG"}]
