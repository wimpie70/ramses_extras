"""CO2 Control Config Flow Helper.

This module provides config flow helpers for CO2 control feature configuration.

Called by the root options flow via:
- custom_components.ramses_extras.config_flow.RamsesExtrasOptionsFlowHandler
  -> async_step_feature_config()
  -> imports this module and calls async_step_co2_control_config(flow, user_input)
"""

from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any, cast

import probatio
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector

from ...const import AVAILABLE_FEATURES, DOMAIN
from ...framework.helpers.config.migration import get_per_device_settings

_LOGGER = logging.getLogger(__name__)


def get_co2_control_schema(hass: HomeAssistant, device_id: str) -> probatio.Schema:
    """Get CO2 control configuration schema.

    :param hass: Home Assistant instance
    :param device_id: Device identifier
    :return: Configuration schema
    """
    return probatio.Schema(
        {
            probatio.Optional("enabled", default=False): bool,
            probatio.Optional("automation_enabled", default=False): bool,
            probatio.Optional("default_threshold", default=800): probatio.All(
                probatio.Coerce(int), probatio.Range(min=400, max=2000)
            ),
            probatio.Optional("activation_hysteresis", default=25): probatio.All(
                probatio.Coerce(int), probatio.Range(min=0, max=500)
            ),
            probatio.Optional("deactivation_hysteresis", default=-25): probatio.All(
                probatio.Coerce(int), probatio.Range(min=-500, max=0)
            ),
        }
    )


async def async_validate_co2_config(
    hass: HomeAssistant, config: dict[str, Any]
) -> dict[str, str]:
    """Validate CO2 control configuration.

    :param hass: Home Assistant instance
    :param config: Configuration to validate
    :return: Dictionary of validation errors (empty if valid)
    """
    errors: dict[str, str] = {}

    # Validate threshold range
    threshold = config.get("default_threshold", 800)
    if not 400 <= threshold <= 2000:
        errors["default_threshold"] = "threshold_out_of_range"

    # Validate hysteresis
    activation = config.get("activation_hysteresis", 25)
    if activation < 0:
        errors["activation_hysteresis"] = "must_be_positive"

    deactivation = config.get("deactivation_hysteresis", -25)
    if deactivation > 0:
        errors["deactivation_hysteresis"] = "must_be_negative"

    return errors


def _get_device_settings_defaults(flow: Any, device_id: str) -> dict[str, Any]:
    """Read stored per-device CO2 settings (defaults when unset).

    Per-device subsection wins; leftover global section keys (pre-migration
    or yaml-sourced configs) are the fallback.
    """
    options = dict(flow._config_entry.options or {})  # noqa: SLF001
    merged = dict(flow._config_entry.data or {})  # noqa: SLF001
    merged.update(options)

    device_cfg = get_per_device_settings(merged, "co2_control", device_id)

    return {
        "high_threshold": int(device_cfg.get("high_threshold", 1200)),
        "default_threshold": int(device_cfg.get("default_threshold", 800)),
        "activation_hysteresis": int(device_cfg.get("activation_hysteresis", 25)),
        "deactivation_hysteresis": int(device_cfg.get("deactivation_hysteresis", -25)),
        "priority_over_humidity": bool(device_cfg.get("priority_over_humidity", True)),
    }


def _persist_co2_control_settings(
    flow: Any, device_id: str, settings: dict[str, Any]
) -> None:
    """Persist per-device CO2 control settings to config entry options."""
    config_entry = flow._config_entry  # noqa: SLF001
    options = dict(config_entry.options)
    dev_key = device_id.replace(":", "_")

    # Legacy store
    legacy_section = options.get("co2_control")
    legacy_section = legacy_section if isinstance(legacy_section, dict) else {}
    legacy_section = dict(legacy_section)
    legacy_dev = legacy_section.get(dev_key)
    legacy_dev = dict(legacy_dev) if isinstance(legacy_dev, dict) else {}
    legacy_dev.update(settings)
    legacy_section[dev_key] = legacy_dev
    options["co2_control"] = legacy_section

    # Canonical store
    root = options.get("ramses_extras")
    root = root if isinstance(root, dict) else {}
    root = dict(root)
    features = root.get("features")
    features = features if isinstance(features, dict) else {}
    features = dict(features)
    canonical = features.get("co2_control")
    canonical = canonical if isinstance(canonical, dict) else {}
    canonical = dict(canonical)
    canonical_dev = canonical.get(dev_key)
    canonical_dev = dict(canonical_dev) if isinstance(canonical_dev, dict) else {}
    canonical_dev.update(settings)
    canonical[dev_key] = canonical_dev
    features["co2_control"] = canonical
    root["features"] = features
    options["ramses_extras"] = root

    flow.hass.config_entries.async_update_entry(config_entry, options=options)  # noqa: SLF001

    # Sync saved settings to this device's number entities so they take
    # effect immediately without requiring a reload.
    _sync_settings_to_number_entities(flow.hass, settings, device_id)

    refresh = getattr(flow, "_refresh_config_entry", None)  # noqa: SLF001
    if callable(refresh):
        refresh(flow.hass)  # noqa: SLF001


def _sync_settings_to_number_entities(
    hass: Any, settings: dict[str, Any], device_id: str | None = None
) -> None:
    """Update existing CO2 number entities with new config flow values."""
    from .const import CO2_NUMBER_CONFIGS

    # Map config flow keys → number_type
    key_to_number_type = {
        "default_threshold": "co2_threshold",
        "activation_hysteresis": "co2_activation_hysteresis",
        "deactivation_hysteresis": "co2_deactivation_hysteresis",
    }

    device_suffix = (
        device_id.replace(":", "_").lower() if device_id is not None else None
    )
    entities = hass.data.get(DOMAIN, {}).get("entities", {})
    for config_key, value in settings.items():
        number_type = key_to_number_type.get(config_key)
        if not number_type:
            continue
        entity_template = CO2_NUMBER_CONFIGS.get(number_type, {}).get(
            "entity_template", ""
        )
        if not entity_template:
            continue
        # Update the CO2 number entities of this type (per device when given)
        for entity_id, entity in list(entities.items()):
            if number_type not in entity_id:
                continue
            if device_suffix is not None and device_suffix not in entity_id:
                continue
            if hasattr(entity, "async_set_native_value"):
                try:
                    hass.loop.call_soon_threadsafe(
                        lambda e=entity, v=value: hass.async_create_task(
                            e.async_set_native_value(float(v))
                        )
                    )
                except Exception:
                    pass


async def async_step_co2_control_config(
    flow: Any, user_input: dict[str, Any] | None = None
) -> ConfigFlowResult:
    """Handle co2_control configuration — fan-first, per-fan settings.

    Stage machine mirroring the humidity flow: pick a fan (skipped when
    only one), then edit that fan's settings including its enable toggle.
    """
    feature_id = "co2_control"

    flow._refresh_config_entry(flow.hass)  # noqa: SLF001

    feature_config = AVAILABLE_FEATURES.get(feature_id, {})
    feature_name = feature_config.get("name", feature_id)

    helper = flow._get_config_flow_helper()  # noqa: SLF001

    matrix_state = flow._get_persisted_matrix_state()  # noqa: SLF001
    if matrix_state:
        helper.restore_matrix_state(matrix_state)

    flow._old_matrix_state = deepcopy(matrix_state)  # noqa: SLF001

    devices = flow._get_all_devices()  # noqa: SLF001
    filtered_devices = helper.get_devices_for_feature_selection(feature_config, devices)

    fan_ids: list[str] = []
    fan_labels: dict[str, str] = {}
    for dev in filtered_devices:
        dev_id = flow._extract_device_id(dev)  # noqa: SLF001
        if not dev_id:
            continue
        fan_ids.append(dev_id)
        fan_labels[dev_id] = flow._get_device_label(dev)  # noqa: SLF001

    async def _finish() -> ConfigFlowResult:
        flow._selected_feature = feature_id  # noqa: SLF001
        flow._temp_matrix_state = helper.get_feature_device_matrix_state()  # noqa: SLF001
        flow._co2_stage = None  # noqa: SLF001
        flow._co2_fan = None  # noqa: SLF001
        return cast(
            "ConfigFlowResult",
            await flow._show_matrix_based_confirmation(),  # noqa: SLF001
        )

    def _enabled_fans() -> list[str]:
        enabled = helper.get_enabled_devices_for_feature(feature_id)
        return [d for d in enabled if d in fan_ids]

    if not fan_ids:
        return await _finish()

    stage = getattr(flow, "_co2_stage", None) or "pick_fan"

    # ------------------------------------------------------------------
    # Stage: pick a fan — skipped automatically for single-fan installs
    # ------------------------------------------------------------------
    if stage == "pick_fan":
        if len(fan_ids) == 1:
            flow._co2_fan = fan_ids[0]  # noqa: SLF001
            flow._co2_stage = "settings"  # noqa: SLF001
            return await async_step_co2_control_config(flow, None)

        if user_input is not None:
            picked = str(user_input.get("fan") or "")
            if picked == "done" or picked not in fan_ids:
                return await _finish()
            flow._co2_fan = picked  # noqa: SLF001
            flow._co2_stage = "settings"  # noqa: SLF001
            return await async_step_co2_control_config(flow, None)

        enabled = set(_enabled_fans())
        fan_options = [
            selector.SelectOptionDict(
                value=device_id,
                label=(
                    f"{fan_labels[device_id]}"
                    + (" (enabled)" if device_id in enabled else "")
                ),
            )
            for device_id in fan_ids
        ]
        fan_options.append(
            selector.SelectOptionDict(value="done", label="✔ Done — finish")
        )
        schema = probatio.Schema(
            {
                probatio.Required("fan", default="done"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=fan_options,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
            }
        )
        info_text = f"🌫️ **{feature_name}**\n\n"
        info_text += (
            "Select a fan to configure its CO2 control. Enabled fans are "
            "marked. CO2 control has priority over humidity control unless "
            "disabled per fan."
        )
        return cast(
            "ConfigFlowResult",
            flow.async_show_form(
                step_id="feature_config",
                data_schema=schema,
                description_placeholders={"info": info_text},
            ),
        )

    # ------------------------------------------------------------------
    # Stage: per-fan settings — everything here applies to one fan only
    # ------------------------------------------------------------------
    device_id = getattr(flow, "_co2_fan", None)
    if device_id not in fan_ids:
        flow._co2_stage = "pick_fan"  # noqa: SLF001
        return await async_step_co2_control_config(flow, None)

    label = fan_labels.get(device_id, device_id)

    if user_input is not None:
        enabled_now = set(helper.get_enabled_devices_for_feature(feature_id))
        if user_input.get("enabled"):
            enabled_now.add(device_id)
        else:
            enabled_now.discard(device_id)
        helper.set_enabled_devices_for_feature(feature_id, sorted(enabled_now))

        settings = {
            "high_threshold": int(user_input.get("high_threshold") or 1200),
            "default_threshold": int(user_input.get("default_threshold") or 800),
            "activation_hysteresis": int(user_input.get("activation_hysteresis") or 0),
            "deactivation_hysteresis": int(
                user_input.get("deactivation_hysteresis") or 0
            ),
            "priority_over_humidity": bool(
                user_input.get("priority_over_humidity", False)
            ),
        }
        # activation hysteresis may legitimately be 0 — read raw values
        if user_input.get("activation_hysteresis") is not None:
            settings["activation_hysteresis"] = int(user_input["activation_hysteresis"])
        if user_input.get("deactivation_hysteresis") is not None:
            settings["deactivation_hysteresis"] = int(
                user_input["deactivation_hysteresis"]
            )
        _persist_co2_control_settings(flow, device_id, settings)

        if len(fan_ids) > 1:
            flow._co2_stage = "pick_fan"  # noqa: SLF001
            return await async_step_co2_control_config(flow, None)
        return await _finish()

    defaults = _get_device_settings_defaults(flow, device_id)
    is_enabled = device_id in _enabled_fans()
    schema = probatio.Schema(
        {
            probatio.Required("enabled", default=is_enabled): bool,
            probatio.Required(
                "default_threshold",
                default=defaults["default_threshold"],
            ): probatio.All(probatio.Coerce(int), probatio.Range(min=400, max=2000)),
            probatio.Required(
                "high_threshold",
                default=defaults["high_threshold"],
            ): probatio.All(probatio.Coerce(int), probatio.Range(min=400, max=2500)),
            probatio.Required(
                "activation_hysteresis",
                default=defaults["activation_hysteresis"],
            ): probatio.All(probatio.Coerce(int), probatio.Range(min=0, max=500)),
            probatio.Required(
                "deactivation_hysteresis",
                default=defaults["deactivation_hysteresis"],
            ): probatio.All(probatio.Coerce(int), probatio.Range(min=-500, max=0)),
            probatio.Required(
                "priority_over_humidity",
                default=defaults["priority_over_humidity"],
            ): bool,
        }
    )
    info_text = f"🌫️ **{feature_name}** — `{label}`\n\n"
    info_text += (
        "CO2-based ventilation control settings for this fan. The threshold "
        "and hysteresis values (ppm) are the same as the "
        "`number.co2_threshold_*` / hysteresis entities — editing either "
        "side updates both. Priority over humidity decides whether CO2 "
        "demand wins over humidity demand on this fan."
    )
    return cast(
        "ConfigFlowResult",
        flow.async_show_form(
            step_id="feature_config",
            data_schema=schema,
            description_placeholders={"info": info_text},
        ),
    )


__all__ = [
    "get_co2_control_schema",
    "async_validate_co2_config",
    "async_step_co2_control_config",
]
