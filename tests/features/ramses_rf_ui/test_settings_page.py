"""Tests for the settings that the features describe, as the page gets them."""

import inspect
import json
import re
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import Unauthorized

from custom_components.ramses_extras import config_flow
from custom_components.ramses_extras.const import (
    ALWAYS_ON_FEATURES,
    AVAILABLE_FEATURES,
    DOMAIN,
    FEATURE_PARTS,
    RELOAD_PENDING_KEY,
)
from custom_components.ramses_extras.features.co2_control import const as co2_const
from custom_components.ramses_extras.features.ramses_rf_ui import (
    websocket_commands,
)
from custom_components.ramses_extras.framework.helpers.config.settings import (
    Contribution,
    Section,
    SectionGroup,
    Setting,
    async_contributions,
    grouped_steps,
)

# What the tests of the page itself get: see test-extras-settings.js.
DESCRIBED = Path(__file__).with_name("settings_page.json")

ws_settings = inspect.unwrap(websocket_commands.ws_settings)
ws_settings_save = inspect.unwrap(websocket_commands.ws_settings_save)
POLL = "ramses_debugger_default_poll_ms"
CARD = "ramses_rf_ui_card"


class _House:
    """Home Assistant with Ramses Extras, and what the page asks of it."""

    def __init__(self, *on: str, **options: Any) -> None:
        self.hass = MagicMock()
        self.hass.data = {}
        self.hass.config.path = lambda name: f"/config/{name}"
        # An import: the module itself, as from the executor.
        self.hass.async_add_import_executor_job = AsyncMock(
            side_effect=lambda job, *args: job(*args)
        )
        self.entry = MagicMock()
        enabled = {f: f in (*on, *ALWAYS_ON_FEATURES) for f in AVAILABLE_FEATURES}
        self.entry.data = {"enabled_features": enabled}
        self.entry.options = options
        self.hass.config_entries.async_entries.return_value = [self.entry]
        self.updates: list[dict[str, Any]] = []
        self.hass.config_entries.async_update_entry.side_effect = self._update
        self.hass.config_entries.async_reload = AsyncMock()
        self.created_tasks = []
        self.hass.async_create_task.side_effect = self._create_task

    def _create_task(self, coro: Any) -> MagicMock:
        """Record a scheduled coroutine without running it."""
        self.created_tasks.append(coro)
        coro.close()
        return MagicMock()

    def _update(self, entry: MagicMock, **changed: Any) -> None:
        self.updates.append(changed)
        for name, value in changed.items():
            setattr(entry, name, value)

    async def _ask(self, command: Any, **msg: Any) -> Any:
        connection = MagicMock()
        await command(self.hass, connection, {"id": 1, **msg})
        if connection.send_error.called:
            return connection.send_error.call_args.args[1]
        # As it arrives at the page
        return json.loads(json.dumps(connection.send_result.call_args.args[1]))

    async def described(self) -> dict[str, Any]:
        """Return the settings."""
        described: dict[str, Any] = await self._ask(ws_settings)
        return described

    async def save(self, **changed: Any) -> Any:
        """Save it, and return the answer."""
        msg = {"features": {}, "options": {}, "understood": {}, **changed}
        return await self._ask(ws_settings_save, **msg)

    @property
    def on(self) -> set[str]:
        """Return the features that are on, without those that always are."""
        enabled = self.entry.data["enabled_features"]
        return {f for f, on in enabled.items() if on} - set(ALWAYS_ON_FEATURES)


class _Fan:
    """A ventilation device as the broker has it."""

    id = "32:123456"
    label = "Living room fan"
    _SLUG = "FAN"


def _with_fan(house: _House) -> None:
    """Give the house one ventilation device."""
    house.hass.data[DOMAIN] = {"devices": [_Fan()]}


def _values(described: dict[str, Any]) -> dict[str, Any]:
    """Return the values of all settings, by key."""
    return {
        setting["key"]: setting["value"]
        for section in described["sections"].values()
        for setting in section["settings"]
    }


def _steps(described: dict[str, Any]) -> dict[str, list[str]]:
    """Return the steps to pick from, by the name of their group."""
    return {group["name"]: group["steps"] for group in described["groups"]}


@pytest.fixture(autouse=True)
def _nothing_on_disk() -> Any:
    """Leave the cards and the device registry alone."""
    with (
        patch.object(config_flow, "_manage_cards_config_flow", AsyncMock()) as cards,
        patch(
            "custom_components.ramses_extras.framework.setup.devices"
            ".cleanup_orphaned_devices",
            AsyncMock(),
        ),
    ):
        yield cards


async def test_the_tests_of_the_page_have_what_is_described() -> None:
    """A difference: run `python -m pytest` on it, and take over what is new."""
    assert await _House().described() == json.loads(
        DESCRIBED.read_text(encoding="utf-8")
    )


async def test_described_as_stored() -> None:
    # Arrange
    house = _House("ramses_debugger", "co2_control", **{POLL: 2500, "debug_mode": True})

    # Act
    described = await house.described()

    # Assert
    assert _values(described)[POLL] == 2500
    # Before it had levels it was on or off
    assert _values(described)["frontend_log_level"] == "debug"
    assert _values(described)["ramses_debugger_log_path"] == (
        "/config/home-assistant.log"
    )
    assert {f["id"] for f in described["features"] if f["on"]} == {
        "ramses_debugger",
        "co2_control",
    }
    assert not {f["id"] for f in described["features"]} & set(ALWAYS_ON_FEATURES)
    # Also one that is only in the options flow
    assert _steps(described) == {
        "Extras Configuration": ["features", "advanced_settings"],
        # The group is of a feature that is off
        "Ventilation": ["feature_co2_control"],
        "Debugger": ["feature_ramses_debugger"],
    }


async def test_groups_have_settings_of_their_section() -> None:
    # Act
    described = await _House().described()

    # Assert
    for section in described["sections"].values():
        keys = [setting["key"] for setting in section["settings"]]
        assert len(set(keys)) == len(keys)
        grouped = [key for group in section["groups"] for key in group["keys"]]
        assert len(set(grouped)) == len(grouped)
        assert set(grouped) < set(keys)
        for group in section["groups"]:
            # What it says when it is closed is of its own settings
            shown = re.findall(r"{(\w+)}", group["summary"])
            assert shown
            assert set(shown) <= set(group["keys"])
    # The switches of a feature are the ones that are asked when it is turned on
    parts = {f["id"]: f["parts"] for f in described["features"] if f["parts"]}
    assert parts == {feature: list(names) for feature, names in FEATURE_PARTS.items()}


async def test_save_options() -> None:
    # Arrange
    house = _House("ramses_debugger", other=1, **{POLL: 1000})

    # Act
    answer = await house.save(
        options={
            POLL: 250,
            "ramses_debugger_packet_log_path": " /config/rf ",
            "frontend_log_level": "debug",
        }
    )

    # Assert: in one go, and the others are kept
    assert house.updates == [
        {
            "options": {
                "other": 1,
                POLL: 250,
                "ramses_debugger_packet_log_path": "/config/rf",
                "frontend_log_level": "debug",
                "debug_mode": True,
            }
        }
    ]
    assert _values(answer)[POLL] == 250

    # Act: the older switch goes along, but only with its own level
    await house.save(options={"frontend_log_level": "error"})
    assert house.entry.options["debug_mode"] is False
    house = _House()
    await house.save(options={"log_level": "debug"})
    assert house.entry.options == {"log_level": "debug"}


async def test_save_nothing() -> None:
    # Arrange
    house = _House("heating_control")

    # Act: on already
    answer = await house.save(features={"heating_control": True})

    # Assert
    assert house.updates == []
    assert answer == await house.described()


async def test_save_features_with_their_options(_nothing_on_disk: AsyncMock) -> None:
    # Arrange
    house = _House("ramses_debugger", device_feature_matrix={"32:1": {"x": True}})
    # As in an entry from before it was always on
    del house.entry.data["enabled_features"]["ramses_rf_ui"]
    house.entry.data["device_feature_matrix"] = {
        "32:150000": {"ramses_debugger": True, "co2_control": True}
    }

    # Act
    answer = await house.save(
        features={"ramses_debugger": False, "heating_control": True},
        options={CARD: False},
    )

    # Assert: as the options flow does it, in one go
    assert len(house.updates) == 1
    assert house.on == {"heating_control"}
    assert house.entry.data["device_feature_matrix"] == {"32:150000": {}}
    assert house.entry.options[CARD] is False
    assert house.entry.options["device_feature_matrix"] == {"32:1": {}}
    stored = house.entry.options["ramses_extras"]["enabled_features"]
    assert stored == house.entry.data["enabled_features"]
    assert all(stored[feature] for feature in ALWAYS_ON_FEATURES)
    assert set(stored) == set(AVAILABLE_FEATURES)
    _nothing_on_disk.assert_awaited_once_with(house.hass, stored)
    assert _steps(answer) == {
        "Extras Configuration": ["features", "advanced_settings"],
        "Heating": ["feature_heating_control"],
    }


@pytest.mark.parametrize(
    ("changed", "errors"),
    [
        ({"options": {POLL: 249}}, {POLL: "Between 0.25 and 60 s."}),
        ({"options": {POLL: 60_001}}, {POLL: "Between 0.25 and 60 s."}),
        (
            {"options": {"ramses_debugger_max_flows": "many"}},
            {"ramses_debugger_max_flows": "Between 1 and 50000."},
        ),
        ({"options": {"debug_mode": True}}, {"debug_mode": "no such setting"}),
        ({"options": {"log_level": "loud"}}, {"log_level": "must be one of"}),
        ({"options": {CARD: "yes"}}, {CARD: "bool"}),
        ({"features": {"default": False}}, {"default": "no such feature"}),
        ({"features": {"nothing": True}}, {"nothing": "no such feature"}),
        ({"features": {"device_simulator": True}}, {"device_simulator": "warning"}),
        # All that is wrong at once
        (
            {"options": {POLL: 1, CARD: 1}, "features": {"ramses_rf_ui": False}},
            {POLL: "Between", CARD: "bool", "ramses_rf_ui": "no such feature"},
        ),
    ],
)
async def test_save_refused(changed: dict[str, Any], errors: dict[str, str]) -> None:
    # Arrange
    house = _House("ramses_debugger")
    changed.setdefault("options", {})["ramses_debugger_log_path"] = "/config/ok.log"

    # Act
    answer = await house.save(**changed)

    # Assert: nothing of it is saved, not even what is right
    assert set(answer) == {"errors"}
    assert set(answer["errors"]) == set(errors)
    for key, why in errors.items():
        assert why in answer["errors"][key]
    assert house.updates == []


async def test_save_the_simulator() -> None:
    # Arrange
    house = _House()

    # Act
    await house.save(
        features={"device_simulator": True}, understood={"device_simulator": True}
    )

    # Assert
    assert house.on == {"device_simulator"}

    # Act: while it is on there is nothing to read again
    answer = await house.save(features={"device_simulator": True})
    assert "errors" not in answer
    await house.save(features={"device_simulator": False})
    assert house.on == set()


async def test_not_set_up() -> None:
    # Arrange
    house = _House()
    house.hass.config_entries.async_entries.return_value = []

    # Act and assert
    assert await house._ask(ws_settings) == "not_found"
    assert await house.save(options={POLL: 1000}) == "not_found"


@pytest.mark.parametrize("command", ["ws_settings", "ws_settings_save"])
def test_only_for_administrators(command: str) -> None:
    # Arrange
    connection = MagicMock()
    connection.user.is_admin = False

    # Act and assert
    with pytest.raises(Unauthorized):
        getattr(websocket_commands, command)(MagicMock(), connection, {"id": 1})


async def test_what_is_stored_and_of_no_use() -> None:
    # Arrange
    contributions = await async_contributions(_House().hass)
    general, debugger = (
        {s.key: s for section in contributions[f].sections for s in section.settings}
        for f in ("default", "ramses_debugger")
    )
    hass = _House().hass

    for setting, stored, value in (
        (general["log_level"], "loud", "info"),
        (general["log_level"], None, "info"),
        (general["log_level"], "error", "error"),
        (debugger[POLL], "2000", 1000),
        # A switch is no number
        (debugger[POLL], True, 1000),
        (debugger[POLL], 2000, 2000),
        (debugger["ramses_debugger_log_path"], "  ", "/config/home-assistant.log"),
        (debugger["ramses_debugger_log_path"], " /x.log ", "/x.log"),
        (debugger["ramses_debugger_packet_log_path"], "", ""),
    ):
        # Act and assert
        assert setting.value(hass, {setting.key: stored}) == value


async def test_device_settings_are_described_per_compatible_device() -> None:
    # Arrange
    house = _House(
        "temp_control",
        device_feature_matrix={"32:123456": {"temp_control": True}},
    )
    _with_fan(house)
    house.entry.options["temp_control"] = {
        "32_123456": {"comfort_delta_activate": 1.7, "untouched": "keep"}
    }

    # Act
    described = await house.described()
    section = described["sections"]["feature_temp_control"]

    # Assert
    assert section["settings"] == []
    assert [setting["key"] for setting in section["device_settings"]] == [
        "enabled",
        "comfort_delta_activate",
        "comfort_delta_deactivate",
        "cooling_delta_activate",
        "cooling_delta_deactivate",
        "min_outdoor_temp",
        "min_bypass_mode_interval_seconds",
        "default_desired_speed",
        "dewpoint_guard_enabled",
        "dewpoint_margin_c",
        "supply_cooler_delta_activate",
        "supply_cooler_delta_deactivate",
        "min_supply_temp",
    ]
    described_delta = next(
        setting
        for setting in section["device_settings"]
        if setting["key"] == "comfort_delta_activate"
    )
    assert described_delta["integer"] is False
    assert described_delta["step"] == 0.1
    assert section["devices"] == [
        {
            "id": "32:123456",
            "name": "Living room fan",
            "enabled": True,
            "settings": {
                "enabled": True,
                "comfort_delta_activate": 1.7,
                "comfort_delta_deactivate": 0.5,
                "cooling_delta_activate": 1.0,
                "cooling_delta_deactivate": 0.5,
                "min_outdoor_temp": 10.0,
                "min_bypass_mode_interval_seconds": 180,
                "default_desired_speed": "high",
                "dewpoint_guard_enabled": False,
                "dewpoint_margin_c": 1.0,
                "supply_cooler_delta_activate": 1.0,
                "supply_cooler_delta_deactivate": 0.5,
                "min_supply_temp": 10.0,
            },
        }
    ]


async def test_device_settings_save_preserves_unrelated_nested_options() -> None:
    # Arrange
    house = _House("temp_control")
    _with_fan(house)
    house.entry.options = {
        "other": {"nested": "kept"},
        "temp_control": {
            "32_123456": {"comfort_delta_activate": 1.7, "untouched": "keep"}
        },
        "ramses_extras": {
            "schema_version": 1,
            "features": {
                "temp_control": {
                    "32_123456": {
                        "comfort_delta_activate": 1.7,
                        "untouched": "keep",
                    }
                },
                "sensor_control": {
                    "devices": {"32:123456": {"area_sensors": ["sensor.keep"]}}
                },
            },
        },
    }

    # Act
    answer = await house.save(
        device_options={
            "temp_control": {
                "32:123456": {
                    "comfort_delta_activate": 1.2,
                    "min_bypass_mode_interval_seconds": 240,
                }
            }
        }
    )

    # Assert: only the options are written, in one go
    assert len(house.updates) == 1
    assert set(house.updates[0]) == {"options"}
    house.hass.config_entries.async_reload.assert_not_called()
    assert len(house.created_tasks) == 1
    assert house.hass.data[RELOAD_PENDING_KEY] is True
    options = house.entry.options
    assert options["other"] == {"nested": "kept"}
    assert options["temp_control"]["32_123456"] == {
        "comfort_delta_activate": 1.2,
        "min_bypass_mode_interval_seconds": 240,
        "untouched": "keep",
    }
    root = options["ramses_extras"]
    assert root["schema_version"] == 1
    assert root["features"]["temp_control"]["32_123456"] == {
        "comfort_delta_activate": 1.2,
        "min_bypass_mode_interval_seconds": 240,
        "untouched": "keep",
    }
    assert root["features"]["sensor_control"]["devices"]["32:123456"] == {
        "area_sensors": ["sensor.keep"]
    }
    device = answer["sections"]["feature_temp_control"]["devices"][0]
    assert device["settings"]["comfort_delta_activate"] == 1.2
    assert device["settings"]["min_bypass_mode_interval_seconds"] == 240


async def test_device_enablement_is_saved_in_the_matrix() -> None:
    # Arrange
    house = _House("temp_control")
    _with_fan(house)
    house.entry.data["device_feature_matrix"] = {"32:123456": {"temp_control": True}}

    # Act
    with patch(
        "custom_components.ramses_extras.framework.helpers.entity."
        "simple_entity_manager.SimpleEntityManager"
    ) as manager_class:
        manager = manager_class.return_value
        manager.remove_entities_for_feature = AsyncMock()
        answer = await house.save(
            device_options={"temp_control": {"32:123456": {"enabled": False}}}
        )

    # Assert: data and options have the same cleaned-up matrix
    assert len(house.updates) == 1
    assert set(house.updates[0]) == {"data", "options"}
    assert house.entry.data["device_feature_matrix"] == {}
    assert house.entry.options["device_feature_matrix"] == {}
    house.hass.config_entries.async_reload.assert_not_called()
    manager_class.assert_called_once_with(house.hass)
    manager.remove_entities_for_feature.assert_awaited_once_with(
        "temp_control", ["32:123456"]
    )
    device = answer["sections"]["feature_temp_control"]["devices"][0]
    assert device["settings"]["enabled"] is False


async def test_device_settings_are_all_or_nothing() -> None:
    # Arrange
    house = _House("temp_control", "humidity_control")
    _with_fan(house)

    # Act
    answer = await house.save(
        device_options={
            "temp_control": {"32:123456": {"comfort_delta_activate": 1.2}},
            "humidity_control": {
                "32:123456": {"overrun_minutes": 121, "unknown": 1},
                "32:000000": {"enabled": True},
            },
        }
    )

    # Assert: even the valid temperature change is not written
    assert set(answer["errors"]) == {
        "device:humidity_control:32:123456:overrun_minutes",
        "device:humidity_control:32:123456:unknown",
        "device:humidity_control:32:000000:enabled",
    }
    assert house.updates == []


async def test_feature_and_device_settings_save_in_one_entry_update(
    _nothing_on_disk: AsyncMock,
) -> None:
    # Arrange
    house = _House()
    _with_fan(house)
    house.entry.options = {
        "temp_control": {"32_123456": {"untouched": "keep"}},
        "ramses_extras": {
            "features": {
                "temp_control": {"32_123456": {"untouched": "keep"}},
                "sensor_control": {"devices": {"32:123456": {"keep": 1}}},
            }
        },
    }

    # Act
    await house.save(
        features={"temp_control": True},
        device_options={
            "temp_control": {
                "32:123456": {"enabled": True, "comfort_delta_activate": 1.2}
            }
        },
    )

    # Assert: the feature save cannot replace the nested device settings
    assert len(house.updates) == 1
    assert house.on == {"temp_control"}
    matrix = {"32:123456": {"temp_control": True}}
    assert house.entry.data["device_feature_matrix"] == matrix
    assert house.entry.options["device_feature_matrix"] == matrix
    assert house.entry.options["temp_control"]["32_123456"] == {
        "comfort_delta_activate": 1.2,
        "untouched": "keep",
    }
    root = house.entry.options["ramses_extras"]
    assert root["features"]["temp_control"]["32_123456"] == {
        "comfort_delta_activate": 1.2,
        "untouched": "keep",
    }
    assert root["features"]["sensor_control"]["devices"]["32:123456"] == {"keep": 1}
    house.hass.config_entries.async_reload.assert_not_called()
    _nothing_on_disk.assert_awaited_once()


async def test_a_feature_registers_its_settings() -> None:
    """Nothing else has to know of it: it can be shown, checked and saved."""
    # Arrange
    house = _House("co2_control")
    assert "feature_co2_control" not in (await house.described())["sections"]
    contribution = Contribution(
        groups=(SectionGroup(id="air", name="Air", order=1),),
        sections=(
            Section(
                step_id="feature_co2_control",
                group="air",
                order=1,
                settings=(
                    Setting(key="co2_limit", name="Limit", default=800, maximum=2000),
                ),
            ),
        ),
    )

    with patch.dict(
        co2_const.FEATURE_DEFINITION, {"settings_contribution": contribution}
    ):
        # Act
        described = await house.described()
        refused = await house.save(options={"co2_limit": 3000})
        await house.save(options={"co2_limit": 900})

    # Assert
    assert _values(described)["co2_limit"] == 800
    assert list(_steps(described)) == ["Air", "Extras Configuration"]
    assert refused == {"errors": {"co2_limit": "Between 0 and 2000."}}
    assert house.entry.options == {"co2_limit": 900}


async def test_groups_of_the_features() -> None:
    # Arrange
    contributions = await async_contributions(_House().hass)
    everything = dict.fromkeys(AVAILABLE_FEATURES, True)

    # Act
    groups = [
        (group.name, steps) for group, steps in grouped_steps(everything, contributions)
    ]

    # Assert
    assert groups == [
        ("Extras Configuration", ["features", "advanced_settings"]),
        (
            "Ventilation",
            [
                "feature_sensor_control",
                "feature_hvac_fan_card",
                "feature_humidity_control",
                "feature_temp_control",
                "feature_co2_control",
            ],
        ),
        ("Heating", ["feature_heating_control"]),
        ("Debugger", ["feature_ramses_debugger"]),
        ("Other", ["feature_floorplan_helper", "feature_hello_world"]),
    ]
    # Those of Ramses Extras itself are there without any feature
    assert [steps for _, steps in grouped_steps({}, contributions)] == [
        ["features", "advanced_settings"]
    ]


async def test_every_section_is_in_a_group_and_has_a_step() -> None:
    """Else it is not shown, or it cannot be opened."""
    # Act
    contributions = await async_contributions(_House().hass)

    # Assert
    sections = [s for c in contributions.values() for s in c.sections]
    groups = [g.id for c in contributions.values() for g in c.groups]
    assert len(set(groups)) == len(groups)
    assert {s.group for s in sections} <= set(groups)
    for section in sections:
        assert hasattr(
            config_flow.RamsesExtrasOptionsFlowHandler,
            f"async_step_{section.step_id}",
        )
    # All that have devices to pick are there
    steps = {s.step_id for s in sections}
    for feature_id, feature in AVAILABLE_FEATURES.items():
        assert not feature["has_device_config"] or f"feature_{feature_id}" in steps


def test_describe_each_kind() -> None:
    # Arrange
    hass = MagicMock()

    # Act and assert: only what a page needs for that kind
    for setting, more in (
        (Setting(key="a", name="A", default=True), {}),
        (Setting(key="a", name="A", default="", empty="none"), {"empty": "none"}),
        (
            Setting(key="a", name="A", default="x", choices={"x": "X"}),
            {"choices": [("x", "X")]},
        ),
        (
            Setting(key="a", name="A", default=2, minimum=1, maximum=3),
            {"minimum": 1, "maximum": 3, "unit": "", "factor": 1},
        ),
    ):
        value = setting.default
        about = {"key": "a", "name": "A", "help": "", "default": value, "value": value}
        assert setting.describe(hass, {}) == {**about, **more}
