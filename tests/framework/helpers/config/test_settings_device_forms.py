"""The fallback device-setting forms cannot drift from the described ones.

The per-device steps of the options flow predate the described settings and
are still the fallback write path. Their forms, defaults, stored values and
persistence are generated from the same ``device_settings`` (issue 469), so
the two write paths validate the same. These tests prove that mechanically:
they fail when a key, a range, a choice or a default of either path is
changed without the other.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import probatio
import pytest

from custom_components.ramses_extras.features.co2_control.config_flow import (
    async_step_co2_control_config,
)
from custom_components.ramses_extras.features.co2_control.settings import (
    SECTION as CO2_SECTION,
)
from custom_components.ramses_extras.features.humidity_control.config_flow import (
    async_step_humidity_control_config,
)
from custom_components.ramses_extras.features.humidity_control.settings import (
    SECTION as HUMIDITY_SECTION,
)
from custom_components.ramses_extras.features.temp_control.config_flow import (
    async_step_temp_control_config,
)
from custom_components.ramses_extras.features.temp_control.settings import (
    SECTION as TEMP_SECTION,
)
from custom_components.ramses_extras.framework.helpers.config.settings import (
    device_form_defaults,
    device_form_fields,
    device_form_values,
    write_device_settings,
)

SECTIONS = {
    "humidity_control": HUMIDITY_SECTION,
    "temp_control": TEMP_SECTION,
    "co2_control": CO2_SECTION,
}


def _settings_of(section):
    return [s for s in section.device_settings if s.key != "enabled"]


def _schema(section, enabled=True):
    defaults = device_form_defaults(section, {})
    return probatio.Schema(device_form_fields(section, defaults, enabled)), defaults


def _valid_input(section, defaults):
    return {"enabled": True, **defaults}


@pytest.mark.parametrize("feature_id", sorted(SECTIONS))
def test_fallback_form_covers_exactly_the_described_keys(feature_id):
    """The fallback form has enabled plus every described key, nothing more."""
    section = SECTIONS[feature_id]
    defaults = device_form_defaults(section, {})
    fields = device_form_fields(section, defaults, True)
    keys = [getattr(marker, "schema", marker) for marker in fields]
    assert keys == ["enabled"] + [s.key for s in _settings_of(section)]


@pytest.mark.parametrize("feature_id", sorted(SECTIONS))
def test_fallback_defaults_match_the_described_defaults(feature_id):
    """Nothing stored means the form fills in what the settings declare."""
    section = SECTIONS[feature_id]
    defaults = device_form_defaults(section, {})
    assert defaults == {
        setting.key: setting.default for setting in _settings_of(section)
    }


@pytest.mark.parametrize("feature_id", sorted(SECTIONS))
def test_numeric_range_validation_is_the_same_on_both_paths(feature_id):
    """Out of range is refused by the fallback form and the described path."""
    section = SECTIONS[feature_id]
    schema, defaults = _schema(section)
    numeric = [
        s for s in _settings_of(section) if s.kind in (int, float) and not s.choices
    ]
    assert numeric, f"{feature_id} should have numeric device settings"
    for setting in numeric:
        step = setting.step or 1
        probes = [
            (setting.minimum - step, False),
            (setting.minimum, True),
            (setting.maximum, True),
            (setting.maximum + step, False),
        ]
        for raw, allowed in probes:
            # The described write path.
            probe = setting.kind(raw)
            try:
                setting.accept(probe)
                described_ok = True
            except probatio.Invalid:
                described_ok = False
            # The fallback options-flow write path.
            try:
                schema({**_valid_input(section, defaults), setting.key: raw})
                fallback_ok = True
            except probatio.Invalid:
                fallback_ok = False
            where = f"{feature_id}.{setting.key} probe {raw}"
            want = "accept" if allowed else "refuse"
            got = "accepts" if described_ok else "refuses"
            assert described_ok is allowed, f"{where}: described {got}, want {want}"
            got = "accepts" if fallback_ok else "refuses"
            assert fallback_ok is allowed, f"{where}: fallback {got}, want {want}"


@pytest.mark.parametrize("feature_id", sorted(SECTIONS))
def test_choice_validation_is_the_same_on_both_paths(feature_id):
    """Only a described choice is allowed by the fallback form too."""
    section = SECTIONS[feature_id]
    schema, defaults = _schema(section)
    for setting in _settings_of(section):
        if not setting.choices:
            continue
        for value in setting.choices:
            schema({**_valid_input(section, defaults), setting.key: value})
            assert setting.accept(value) == value
        with pytest.raises(probatio.Invalid):
            schema({**_valid_input(section, defaults), setting.key: "not-a-choice"})
        with pytest.raises(probatio.Invalid):
            setting.accept("not-a-choice")


@pytest.mark.parametrize("feature_id", sorted(SECTIONS))
def test_stored_values_keep_their_described_kind(feature_id):
    """What a valid fallback form sends is stored as the described type."""
    section = SECTIONS[feature_id]
    schema, defaults = _schema(section)
    validated = schema(_valid_input(section, defaults))
    values = device_form_values(section, validated)
    assert set(values) == {s.key for s in _settings_of(section)}
    assert "enabled" not in values
    for setting in _settings_of(section):
        assert type(values[setting.key]) is setting.kind, (
            f"{feature_id}.{setting.key}: {type(values[setting.key])} "
            f"is not {setting.kind}"
        )


@pytest.mark.parametrize("feature_id", sorted(SECTIONS))
def test_zero_is_not_confused_with_absent(feature_id):
    """A zero in the form is stored, not replaced by a default."""
    section = SECTIONS[feature_id]
    schema, defaults = _schema(section)
    for setting in _settings_of(section):
        if setting.kind not in (int, float) or setting.choices:
            continue
        if not setting.minimum <= 0 <= setting.maximum:
            continue
        validated = schema({**_valid_input(section, defaults), setting.key: 0})
        values = device_form_values(section, validated)
        assert values[setting.key] == setting.kind(0)


def test_write_device_settings_dual_writes_both_stores():
    """The legacy flat section and the canonical nested one both have it."""
    options: dict = {}
    write_device_settings(
        options, "temp_control", "32:123456", {"comfort_delta_activate": 2.0}
    )
    assert options["temp_control"]["32_123456"]["comfort_delta_activate"] == 2.0
    canonical = options["ramses_extras"]["features"]["temp_control"]
    assert canonical["32_123456"]["comfort_delta_activate"] == 2.0

    # A second write merges instead of replacing.
    write_device_settings(
        options, "temp_control", "32:123456", {"min_outdoor_temp": 8.0}
    )
    both = options["temp_control"]["32_123456"]
    assert both == {"comfort_delta_activate": 2.0, "min_outdoor_temp": 8.0}
    canonical = options["ramses_extras"]["features"]["temp_control"]
    assert canonical["32_123456"] == {
        "comfort_delta_activate": 2.0,
        "min_outdoor_temp": 8.0,
    }


def test_fallback_form_defaults_prefer_stored_then_fallback():
    """Stored wins over the deprecated location, which wins over defaults."""
    stored = {"overrun_minutes": 15.0}
    fallback = {"overrun_minutes": 99.0, "spike_rise_percent": 20.0}
    values = device_form_defaults(HUMIDITY_SECTION, stored, fallback=fallback)
    assert values["overrun_minutes"] == 15.0
    assert values["spike_rise_percent"] == 20.0
    # Nothing anywhere: the described default.
    assert values["spike_window_minutes"] == 5


# ---------------------------------------------------------------------------
# Flow-level parity: probe the schema the fallback step actually renders, so
# a hand-written schema sneaking back in fails here instead of drifting.
# ---------------------------------------------------------------------------

FLOW_STEPS = {
    "humidity_control": (
        async_step_humidity_control_config,
        "_humidity_stage",
        "_humidity_fan",
    ),
    "temp_control": (
        async_step_temp_control_config,
        "_tempctrl_stage",
        "_tempctrl_fan",
    ),
    "co2_control": (async_step_co2_control_config, "_co2_stage", "_co2_fan"),
}


def _mock_flow(stage_attr, fan_attr):
    """A flow mock with one fan, in the settings stage of that fan."""
    flow = MagicMock()
    flow.hass = MagicMock()
    flow._config_entry = MagicMock()
    flow._config_entry.options = {}
    flow._config_entry.data = {}
    flow._refresh_config_entry = MagicMock()
    flow._get_persisted_matrix_state = MagicMock(return_value=None)
    flow._old_matrix_state = None
    flow._get_device_label = MagicMock(return_value="Test Fan")
    flow._extract_device_id = MagicMock(side_effect=lambda dev: dev.get("id"))
    flow._show_matrix_based_confirmation = AsyncMock(return_value=MagicMock())
    flow.async_show_form = MagicMock()
    flow._selected_feature = None
    flow._temp_matrix_state = None
    setattr(flow, stage_attr, "settings")
    setattr(flow, fan_attr, "32:153289")

    helper = MagicMock()
    helper.restore_matrix_state = MagicMock()
    helper.get_devices_for_feature_selection = MagicMock(
        return_value=[{"id": "32:153289"}]
    )
    helper.get_enabled_devices_for_feature = MagicMock(return_value=[])
    helper.get_feature_device_matrix_state = MagicMock(return_value={})
    flow._get_config_flow_helper = MagicMock(return_value=helper)
    return flow


async def _rendered_schema(feature_id):
    """Drive the fallback step to its settings form and capture its schema."""
    step, stage_attr, fan_attr = FLOW_STEPS[feature_id]
    flow = _mock_flow(stage_attr, fan_attr)
    await step(flow, None)
    return flow.async_show_form.call_args.kwargs["data_schema"]


@pytest.mark.parametrize("feature_id", sorted(FLOW_STEPS))
async def test_rendered_fallback_form_refuses_what_is_out_of_range(feature_id):
    """The form the step renders rejects what the described setting rejects."""
    section = SECTIONS[feature_id]
    schema = await _rendered_schema(feature_id)
    defaults = device_form_defaults(section, {})
    valid = {"enabled": True, **defaults}
    # Everything described is allowed as it is.
    schema(valid)
    for setting in _settings_of(section):
        if setting.kind not in (int, float) or setting.choices:
            continue
        step_size = setting.step or 1
        for raw in (setting.minimum - step_size, setting.maximum + step_size):
            with pytest.raises(
                probatio.Invalid,
                match=".",
            ):
                schema({**valid, setting.key: raw})


@pytest.mark.parametrize("feature_id", sorted(FLOW_STEPS))
async def test_rendered_fallback_form_has_exactly_the_described_keys(feature_id):
    """The form the step renders cannot silently gain or lose a setting."""
    section = SECTIONS[feature_id]
    schema = await _rendered_schema(feature_id)
    keys = {str(marker) for marker in schema.schema}
    assert keys == {"enabled"} | {s.key for s in _settings_of(section)}
