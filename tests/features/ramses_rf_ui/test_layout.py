"""Tests for the saved zone order (ramses_rf_ui layout)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ramses_extras.features.ramses_rf_ui import (
    layout as layout_mod,
)
from custom_components.ramses_extras.features.ramses_rf_ui.layout import (
    PanelLayout,
    sort_devices,
    sort_zones,
)


def test_sort_zones_saved_order_first_then_by_index() -> None:
    # Arrange
    zones = [{"index": i} for i in ("00", "01", "02", "03")]

    # Act
    ordered = sort_zones(zones, ["02", "00"])

    # Assert: saved ones first, the others after by index
    assert [z["index"] for z in ordered] == ["02", "00", "01", "03"]


def _device(dev_id: str, role: str = "actuator", learned: bool = False) -> dict:
    return {"id": dev_id, "role": role, "learned": learned}


def test_sort_devices_only_the_actuators_of_the_schema() -> None:
    # Arrange: a new valve (04:4) is not in the saved order; 04:9 is gone
    devices = [
        _device("22:1", "sensor"),
        *(_device(f"04:{n}") for n in (1, 2, 4, 3)),
        _device("04:5", learned=True),
    ]

    # Act
    ordered = sort_devices(devices, ["04:5", "04:3", "04:9", "04:1", "04:2"])

    # Assert
    ids = [d["id"] for d in ordered]
    assert ids == ["22:1", "04:3", "04:1", "04:2", "04:4", "04:5"]
    # Without a saved order: as in the schema.
    assert sort_devices(devices, []) == devices


async def test_layout_loads_and_saves_device_order() -> None:
    # Arrange: an entry not in the expected shape is left out
    store = MagicMock()
    saved = {"device_order": {"01:1_00": ["04:2", "04:1"], "01:1_01": "x"}}
    store.async_load = AsyncMock(return_value=saved)
    store.async_save = AsyncMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())

    # Act
    await layout.async_load()
    await layout.async_set_device_order("01:1_02", ["04:3"])

    # Assert
    order = {"01:1_00": ["04:2", "04:1"], "01:1_02": ["04:3"]}
    assert layout.device_order == order
    assert store.async_save.await_args.args[0]["device_order"] == order


async def test_layout_loads_and_saves_zone_order() -> None:
    # Arrange
    store = MagicMock()
    saved = {"zone_order": {"01:1": ["03", "01"]}}
    store.async_load = AsyncMock(return_value=saved)
    store.async_save = AsyncMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())

        # Act
        await layout.async_load()
        await layout.async_set_zone_order("01:2", ["00"])

    # Assert
    assert layout.zone_order == {"01:1": ["03", "01"], "01:2": ["00"]}
    saved = store.async_save.await_args.args[0]
    assert saved["zone_order"] == {"01:1": ["03", "01"], "01:2": ["00"]}


async def test_manual_marks_are_saved_loaded_and_shown() -> None:
    # Arrange
    store = MagicMock()
    store.async_save = AsyncMock()
    store.async_load = AsyncMock(return_value=None)
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    tree = {
        "systems": [
            {
                "id": "01:1",
                "zones": [
                    {
                        "index": "00",
                        "devices": [{"id": "04:1", "role": "actuator"}],
                    },
                    {"index": "01", "devices": []},
                ],
            }
        ],
        "other_devices": [{"id": "04:2", "weak_signal": None}],
    }

    # Act
    await layout.async_mark_manual(["04:1"])
    layout.mark_tree(tree, {})

    # Assert: marked in the tree and saved; others are not marked, and
    # a zone carries no mark
    zone0, zone1 = tree["systems"][0]["zones"]
    assert "manual" not in zone0
    assert "manual" not in zone1
    assert zone0["devices"][0]["manual"] is True
    assert tree["other_devices"][0]["manual"] is False
    saved = store.async_save.await_args.args[0]
    assert saved["manual_devices"] == ["04:1"]
    assert "manual_zones" not in saved

    # Act: a restart keeps the marks
    last = store.async_save.await_args.args[0]
    store.async_load = AsyncMock(return_value=last)
    with patch.object(layout_mod, "Store", return_value=store):
        again = PanelLayout(MagicMock())
    await again.async_load()

    # Assert
    assert again.manual_devices == {"04:1"}


def test_autoclear_drops_mark_when_back_at_its_origin() -> None:
    # Arrange
    store = MagicMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    layout.manual_devices = {
        "04:kit",
        "04:moved",
        "04:named",
        "04:odd",
        "04:gone",
        "04:out",
    }
    layout.device_origin = {"04:kit": "00", "04:moved": "05"}
    schema = {
        "01:1": {
            "zones": {
                "00": {"sensor": "04:kit", "actuators": ["04:kit"]},
                "03": {"sensor": "04:moved", "actuators": ["04:moved"]},
                "05": {"sensor": "04:named", "actuators": ["04:named"]},
                "07": {"sensor": "04:odd", "actuators": ["04:odd"]},
            },
            # taken out of its zone by hand -> kept
            "orphans_heat": ["04:out"],
        },
        "device_comments": {
            # never moved, in the zone its comment names -> cleared
            "04:named": "Likely TRV. bound to 01:1. zone 05.",
            # never moved, but not in the zone its comment names -> kept
            "04:odd": "Likely TRV. bound to 01:1. zone 02.",
            # moved: the comment follows the move, the origin decides
            "04:moved": "Likely TRV. bound to 01:1. zone 03.",
        },
    }

    # Act
    removed = layout.autoclear_manual_devices(schema)

    # Assert: back in its origin zone, or never placed and not taken out
    assert removed == {"04:kit", "04:named", "04:gone"}
    assert layout.manual_devices == {"04:moved", "04:odd", "04:out"}
    # the origin of a cleared mark is forgotten
    assert layout.device_origin == {"04:moved": "05"}


async def test_a_moved_device_keeps_its_mark_until_put_back() -> None:
    # Arrange: discovery put 04:1 in zone 00; the panel moves it to 03
    # and, like the ramses_cc editor, rewrites its comment to match
    store = MagicMock()
    store.async_save = AsyncMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())

    def schema(zone: str) -> dict:
        return {
            "01:1": {"zones": {zone: {"sensor": "04:1", "actuators": ["04:1"]}}},
            "device_comments": {"04:1": f"Likely TRV. zone {zone}."},
        }

    # Act
    await layout.async_mark_manual(
        ["04:1"], old_schema=schema("00"), new_schema=schema("03")
    )
    kept = layout.autoclear_manual_devices(schema("03"))
    await layout.async_mark_manual(
        ["04:1"], old_schema=schema("03"), new_schema=schema("04")
    )
    kept_again = layout.autoclear_manual_devices(schema("04"))
    cleared = layout.autoclear_manual_devices(schema("00"))

    # Assert: kept in 03 and 04 (first origin stays), gone back in 00
    assert kept == set()
    assert kept_again == set()
    assert cleared == {"04:1"}
    assert layout.manual_devices == set()


async def test_a_name_change_in_place_records_no_origin() -> None:
    # Arrange
    store = MagicMock()
    store.async_save = AsyncMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    old = {
        "01:1": {"zones": {"00": {"sensor": "04:1", "actuators": ["04:1"]}}},
        "device_comments": {"04:1": "Likely TRV. zone 00."},
    }
    new = {**old, "04:1": {"_name": "Kitchen TRV"}}

    # Act
    await layout.async_mark_manual(["04:1"], old_schema=old, new_schema=new)
    removed = layout.autoclear_manual_devices(new)

    # Assert: no origin; it is in the zone its comment names, so, like
    # the other devices, the mark goes
    assert layout.device_origin == {}
    assert removed == {"04:1"}
    assert layout.manual_devices == set()


def test_autoclear_ignores_a_non_mapping_schema() -> None:
    # Arrange
    store = MagicMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    layout.manual_devices = {"04:1"}

    # Act / Assert: nothing removed, no crash
    assert layout.autoclear_manual_devices(None) == set()
    assert layout.manual_devices == {"04:1"}


def test_autoclear_prefers_scan_evidence_over_the_comment() -> None:
    # Arrange: the comment names zone 02, the scan engine's pure RF
    # evidence says zone 05, and the device sits in 05
    store = MagicMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    layout.manual_devices = {"04:1"}
    schema = {
        "01:1": {"zones": {"05": {"sensor": "04:1", "actuators": ["04:1"]}}},
        "device_comments": {"04:1": "Likely TRV. bound to 01:1. zone 02."},
    }

    # Act
    removed = layout.autoclear_manual_devices(schema, scan_zones={"04:1": "05"})

    # Assert: the scan evidence decides, the mark goes
    assert removed == {"04:1"}
    assert layout.manual_devices == set()


def test_autoclear_prefers_scan_evidence_over_a_stale_origin() -> None:
    # Arrange: the origin was captured when discovery inferred 00, but
    # the scan evidence has since been updated to 03 — and the device
    # sits in 03
    store = MagicMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    layout.manual_devices = {"04:1"}
    layout.device_origin = {"04:1": "00"}
    schema = {
        "01:1": {"zones": {"03": {"sensor": "04:1", "actuators": ["04:1"]}}},
        "device_comments": {"04:1": "Likely TRV. bound to 01:1. zone 03."},
    }

    # Act
    removed = layout.autoclear_manual_devices(schema, scan_zones={"04:1": "03"})

    # Assert: the fresher scan evidence decides, the mark goes
    assert removed == {"04:1"}
    assert layout.manual_devices == set()
    assert layout.device_origin == {}


def test_autoclear_falls_back_when_scan_evidence_is_missing() -> None:
    # Arrange: the scan has no zone evidence for the device (older
    # ramses_cc, or none seen yet); the comment and origin rule as before
    store = MagicMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    layout.manual_devices = {"04:scanless", "04:origin"}
    layout.device_origin = {"04:origin": "04"}
    schema = {
        "01:1": {
            "zones": {
                "05": {"sensor": "04:scanless", "actuators": ["04:scanless"]},
                "04": {"sensor": "04:origin", "actuators": ["04:origin"]},
            }
        },
        "device_comments": {
            "04:scanless": "Likely TRV. bound to 01:1. zone 05.",
            "04:origin": "Likely TRV. bound to 01:1. zone 04.",
        },
    }

    # Act: scan evidence covers neither device
    removed = layout.autoclear_manual_devices(schema, scan_zones={})

    # Assert: comment parse and origin each decide as before
    assert removed == {"04:scanless", "04:origin"}
    assert layout.manual_devices == set()


async def test_move_without_a_comment_captures_the_before_zone() -> None:
    # Arrange: a fresh install — no comment written yet when the panel
    # first moves the device.  The zone before that first move is the
    # discovery placement itself.
    store = MagicMock()
    store.async_save = AsyncMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())

    def schema(zone: str) -> dict:
        return {
            "01:1": {"zones": {zone: {"sensor": "04:1", "actuators": ["04:1"]}}},
        }

    # Act: move 00 -> 03, then back to 00
    await layout.async_mark_manual(
        ["04:1"], old_schema=schema("00"), new_schema=schema("03")
    )

    # Assert: the before-zone became the origin
    assert layout.device_origin == {"04:1": "01:1_00"}

    # Act
    kept = layout.autoclear_manual_devices(schema("03"))
    cleared = layout.autoclear_manual_devices(schema("00"))

    # Assert: the mark keeps in 03 and clears back in 00
    assert kept == set()
    assert cleared == {"04:1"}
    assert layout.manual_devices == set()


def _layout() -> PanelLayout:
    """Return an empty layout whose store saves nothing."""
    store = MagicMock(async_save=AsyncMock())
    with patch.object(layout_mod, "Store", return_value=store):
        return PanelLayout(MagicMock())


def _placed(zone: str | None, **traits: str) -> dict:
    """Return a schema with 04:1 in a zone (or an orphan) and its traits."""
    zones: dict = {"00": {}, "03": {}, "04": {}}
    if zone is not None:
        zones[zone] = {"actuators": ["04:1"]}
    return {
        "01:1": {"zones": zones},
        "orphans_heat": [] if zone else ["04:1"],
        "04:1": traits,
    }


def _changes(layout: PanelLayout, schema: dict) -> list:
    """Return the changes the tree gives for 04:1."""
    tree = {"other_devices": [{"id": "04:1", "role": "other"}]}
    layout.mark_tree(tree, schema)
    return tree["other_devices"][0]["changes"]


async def test_the_mark_lists_what_was_changed() -> None:
    # Arrange
    layout = _layout()
    first = _placed("00", _class="TRV", _owner="me")
    moved = _placed("03", _class="BDR", _owner="me")
    last = _placed("04", _class="BDR", _owner="me", _name="Hall")

    # Act: moved with another type, then moved again and named
    await layout.async_mark_manual(["04:1"], first, moved)
    await layout.async_mark_manual(["04:1"], moved, last)

    # Assert: each from its first value; the owner was not changed
    assert _changes(layout, last) == [
        {"field": "zone", "from": "01:1_00", "to": "01:1_04"},
        {"field": "type", "from": "TRV", "to": "BDR"},
        {"field": "name", "from": None, "to": "Hall"},
    ]


async def test_a_change_not_made_by_hand_or_undone_is_not_listed() -> None:
    # Arrange: only the zone and name were changed in the panel
    layout = _layout()
    old = _placed("00", _owner="me")
    new = _placed(None, _owner="me", _name="Hall")
    await layout.async_mark_manual(["04:1"], old, new)

    # Act: the name is gone again, and the owner followed a gateway
    changes = _changes(layout, _placed(None, _owner="other"))

    # Assert
    assert changes == [{"field": "zone", "from": "01:1_00", "to": None}]


async def test_an_old_mark_lists_only_its_origin() -> None:
    # Arrange: marked and moved before the changes were kept
    layout = _layout()
    layout.manual_devices = {"04:1"}
    now = _placed("03", _name="Hall")

    # Act / Assert: nothing is known without an origin
    assert _changes(layout, now) == []

    # Act / Assert: with one, the zone it came from
    layout.device_origin = {"04:1": "00"}
    zone = {"field": "zone", "from": "01:1_00", "to": "01:1_03"}
    assert _changes(layout, now) == [zone]
    orphan = {"field": "zone", "from": "01:1_00", "to": None}
    assert _changes(layout, _placed(None)) == [orphan]

    # Act / Assert: a new move still counts from the origin
    later = _placed("04", _name="Hall")
    await layout.async_mark_manual(["04:1"], now, later)
    assert _changes(layout, later) == [{**zone, "to": "01:1_04"}]


async def test_changes_are_saved_loaded_and_dropped_with_the_mark() -> None:
    # Arrange
    layout = _layout()
    old, new = _placed("00"), _placed("03")
    await layout.async_mark_manual(["04:1"], old, new)
    saved = layout._store.async_save.await_args.args[0]

    # Act: a restart
    again = _layout()
    again._store.async_load = AsyncMock(return_value=saved)
    await again.async_load()

    # Assert
    assert saved["device_changes"] == {"04:1": {"zone": "01:1_00"}}
    assert again.device_changes == saved["device_changes"]

    # Act: put back where it came from
    cleared = again.autoclear_manual_devices(old)

    # Assert
    assert cleared == {"04:1"}
    assert again.device_changes == {}


# Two controllers that both have a zone 03.
CTL_A, CTL_B, VALVE = "01:111111", "01:222222", "04:000001"


def _under(controller: str, comment: str = "") -> dict:
    """Return a schema with the valve in zone 03 of one controller."""
    schema: dict = {CTL_A: {"zones": {"03": {}}}, CTL_B: {"zones": {"03": {}}}}
    schema[controller]["zones"]["03"] = {"actuators": [VALVE]}
    schema["device_comments"] = {VALVE: comment} if comment else {}
    return schema


@pytest.mark.parametrize(
    "scan",
    [
        {VALVE: f"{CTL_A}_03"},  # the scan saw its controller
        {VALVE: "03"},  # or only the zone number
        {},  # or an older ramses_cc without this
    ],
)
@pytest.mark.parametrize(
    "comment",
    [
        f"Likely TRV. bound to {CTL_A}. zone 03. codes: 3150.",
        "Likely TRV. zone 03.",
        f"Likely TRV. bound to {CTL_A}. codes: 3150.",  # no zone seen yet
        "",
    ],
)
async def test_a_move_to_the_same_zone_of_another_controller_stays_marked(
    scan: dict[str, str], comment: str
) -> None:
    # Arrange
    layout = _layout()
    old, new = _under(CTL_A, comment), _under(CTL_B, comment)

    # Act
    await layout.async_mark_manual([VALVE], old, new)
    kept = layout.autoclear_manual_devices(new, scan)

    # Assert: marked, and the hint has both controllers
    assert kept == set()
    assert layout._changes_of(VALVE, new) == [
        {"field": "zone", "from": f"{CTL_A}_03", "to": f"{CTL_B}_03"}
    ]

    # Act / Assert: put back
    assert layout.autoclear_manual_devices(old, scan) == {VALVE}


async def test_the_mark_goes_once_the_scan_sees_the_new_controller() -> None:
    # Arrange
    layout = _layout()
    old, new = _under(CTL_A), _under(CTL_B)
    await layout.async_mark_manual([VALVE], old, new)

    # Act / Assert
    assert layout.autoclear_manual_devices(new, {VALVE: f"{CTL_B}_03"}) == {VALVE}


def test_the_hint_keeps_the_controller_of_the_origin() -> None:
    # Arrange: only its origin is known, with the controller; it is under
    # the other one now, or in no zone
    layout = _layout()
    layout.manual_devices = {VALVE}
    layout.device_origin = {VALVE: f"{CTL_A}_03"}
    out = _under(CTL_B)
    out[CTL_B]["zones"]["03"] = {}

    # Act / Assert: from the first controller, not from the one of today
    change = {"field": "zone", "from": f"{CTL_A}_03", "to": f"{CTL_B}_03"}
    assert layout._changes_of(VALVE, _under(CTL_B)) == [change]
    assert layout._changes_of(VALVE, out) == [{**change, "to": None}]


async def test_stale_scan_evidence_does_not_block_the_move_back() -> None:
    # Arrange: discovery put 04:1 in zone 00; the panel moves it to 03,
    # where the scan engine sees it operate. Then it is put back — and
    # the scan evidence still says 03, because no packet flow has
    # re-proven zone 00 yet (issue 486).
    store = MagicMock()
    store.async_save = AsyncMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())

    def schema(zone: str) -> dict:
        return {
            "01:1": {"zones": {zone: {"sensor": "04:1", "actuators": ["04:1"]}}},
            "device_comments": {"04:1": f"Likely TRV. zone {zone}."},
        }

    await layout.async_mark_manual(
        ["04:1"], old_schema=schema("00"), new_schema=schema("03")
    )

    # Act: back at its origin, with scan evidence from before the move
    cleared = layout.autoclear_manual_devices(schema("00"), scan_zones={"04:1": "03"})

    # Assert: the origin decides for itself — the mark goes
    assert cleared == {"04:1"}
    assert layout.manual_devices == set()


def test_fresh_scan_evidence_clears_without_an_origin() -> None:
    # Arrange: a mark from before origins were kept; the scan evidence
    # agrees with where the device is
    store = MagicMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    layout.manual_devices = {"04:1"}
    layout.device_origin = {}
    schema = {
        "01:1": {"zones": {"03": {"sensor": "04:1", "actuators": ["04:1"]}}},
        "device_comments": {"04:1": "Likely TRV. zone 01."},
    }

    # Act
    cleared = layout.autoclear_manual_devices(schema, scan_zones={"04:1": "03"})

    # Assert: scan agreement is enough, whatever the rewritten comment says
    assert cleared == {"04:1"}


def test_scan_and_origin_disagreeing_with_the_zone_keeps_the_mark() -> None:
    # Arrange: moved to 03 and still there; evidence and origin both say
    # it belongs elsewhere
    store = MagicMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    layout.manual_devices = {"04:1"}
    layout.device_origin = {"04:1": "00"}
    schema = {
        "01:1": {"zones": {"03": {"sensor": "04:1", "actuators": ["04:1"]}}},
        "device_comments": {"04:1": "Likely TRV. zone 03."},
    }

    # Act
    cleared = layout.autoclear_manual_devices(schema, scan_zones={"04:1": "04"})

    # Assert: neither source agrees — the rewritten comment decides nothing
    assert cleared == set()
    assert layout.manual_devices == {"04:1"}


def test_scan_evidence_as_only_an_index_matches_its_zone() -> None:
    # Arrange: the scan engine can give only the index, without its controller;
    # no origin is known, so the evidence decides alone
    store = MagicMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())
    layout.manual_devices = {"04:1"}
    layout.device_origin = {}
    schema = {
        "01:1": {"zones": {"00": {"sensor": "04:1", "actuators": ["04:1"]}}},
    }

    # Act: the evidence is the index of the zone the device sits in
    cleared = layout.autoclear_manual_devices(schema, scan_zones={"04:1": "00"})

    # Assert: a bare index matches by endswith, as before
    assert cleared == {"04:1"}
