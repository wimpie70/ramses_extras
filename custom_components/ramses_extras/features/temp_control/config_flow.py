"""Feature-specific config flow for temp_control.

Provides a combined device-selection + basic settings form.

Called by the root options flow via:
- custom_components.ramses_extras.config_flow.RamsesExtrasOptionsFlowHandler
  -> async_step_feature_config()
  -> imports this module and calls async_step_temp_control_config(flow, user_input)
"""

from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any, cast

import probatio
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.helpers import selector

from ...const import AVAILABLE_FEATURES
from ...framework.helpers.config.migration import get_per_device_settings

_LOGGER = logging.getLogger(__name__)


def _get_device_settings_defaults(flow: Any, device_id: str) -> dict[str, Any]:
    """Read stored per-device temp control settings (defaults when unset).

    Per-device subsection wins; leftover global section keys (pre-migration
    or yaml-sourced configs) are the fallback.
    """
    options = dict(flow._config_entry.options or {})
    merged = dict(flow._config_entry.data or {})
    merged.update(options)

    device_cfg = get_per_device_settings(merged, "temp_control", device_id)

    return {
        "comfort_delta_activate": float(device_cfg.get("comfort_delta_activate", 1.0)),
        "comfort_delta_deactivate": float(
            device_cfg.get("comfort_delta_deactivate", 0.5)
        ),
        "cooling_delta_activate": float(device_cfg.get("cooling_delta_activate", 1.0)),
        "cooling_delta_deactivate": float(
            device_cfg.get("cooling_delta_deactivate", 0.5)
        ),
        "min_outdoor_temp": float(device_cfg.get("min_outdoor_temp", 10.0)),
        "min_bypass_mode_interval_seconds": int(
            device_cfg.get("min_bypass_mode_interval_seconds", 180)
        ),
        "default_desired_speed": str(device_cfg.get("default_desired_speed", "high")),
        "dewpoint_guard_enabled": bool(device_cfg.get("dewpoint_guard_enabled", False)),
        "dewpoint_margin_c": float(device_cfg.get("dewpoint_margin_c", 1.0)),
        "supply_cooler_delta_activate": float(
            device_cfg.get("supply_cooler_delta_activate", 1.0)
        ),
        "supply_cooler_delta_deactivate": float(
            device_cfg.get("supply_cooler_delta_deactivate", 0.5)
        ),
        "min_supply_temp": float(device_cfg.get("min_supply_temp", 10.0)),
    }


def _persist_temp_control_settings(
    flow: Any, device_id: str, settings: dict[str, Any]
) -> None:
    """Persist per-device temp control settings to config entry options."""
    config_entry = flow._config_entry
    options = dict(config_entry.options)
    dev_key = device_id.replace(":", "_")

    # Legacy store
    legacy_section = options.get("temp_control")
    legacy_section = legacy_section if isinstance(legacy_section, dict) else {}
    legacy_section = dict(legacy_section)
    legacy_dev = legacy_section.get(dev_key)
    legacy_dev = dict(legacy_dev) if isinstance(legacy_dev, dict) else {}
    legacy_dev.update(settings)
    legacy_section[dev_key] = legacy_dev
    options["temp_control"] = legacy_section

    # Canonical store
    root = options.get("ramses_extras")
    root = root if isinstance(root, dict) else {}
    root = dict(root)
    features = root.get("features")
    features = features if isinstance(features, dict) else {}
    features = dict(features)
    canonical = features.get("temp_control")
    canonical = canonical if isinstance(canonical, dict) else {}
    canonical = dict(canonical)
    canonical_dev = canonical.get(dev_key)
    canonical_dev = dict(canonical_dev) if isinstance(canonical_dev, dict) else {}
    canonical_dev.update(settings)
    canonical[dev_key] = canonical_dev
    features["temp_control"] = canonical
    root["features"] = features
    options["ramses_extras"] = root

    flow.hass.config_entries.async_update_entry(config_entry, options=options)

    refresh = getattr(flow, "_refresh_config_entry", None)
    if callable(refresh):
        refresh(flow.hass)


async def async_step_temp_control_config(
    flow: Any, user_input: dict[str, Any] | None = None
) -> ConfigFlowResult:
    """Handle temp_control configuration — fan-first, per-fan settings.

    Stage machine mirroring the humidity flow: pick a fan (skipped when
    only one), then edit that fan's settings including its enable toggle.
    """
    feature_id = "temp_control"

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
        flow._tempctrl_stage = None  # noqa: SLF001
        flow._tempctrl_fan = None  # noqa: SLF001
        return cast(
            "ConfigFlowResult",
            await flow._show_matrix_based_confirmation(),  # noqa: SLF001
        )

    def _enabled_fans() -> list[str]:
        enabled = helper.get_enabled_devices_for_feature(feature_id)
        return [d for d in enabled if d in fan_ids]

    if not fan_ids:
        return await _finish()

    stage = getattr(flow, "_tempctrl_stage", None) or "pick_fan"

    # ------------------------------------------------------------------
    # Stage: pick a fan — skipped automatically for single-fan installs
    # ------------------------------------------------------------------
    if stage == "pick_fan":
        if len(fan_ids) == 1:
            flow._tempctrl_fan = fan_ids[0]  # noqa: SLF001
            flow._tempctrl_stage = "settings"  # noqa: SLF001
            return await async_step_temp_control_config(flow, None)

        if user_input is not None:
            picked = str(user_input.get("fan") or "")
            if picked == "done" or picked not in fan_ids:
                return await _finish()
            flow._tempctrl_fan = picked  # noqa: SLF001
            flow._tempctrl_stage = "settings"  # noqa: SLF001
            return await async_step_temp_control_config(flow, None)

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
        info_text = f"🌡️ **{feature_name}**\n\n"
        info_text += (
            "Select a fan to configure its temperature control. Enabled "
            "fans are marked."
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
    device_id = getattr(flow, "_tempctrl_fan", None)
    if device_id not in fan_ids:
        flow._tempctrl_stage = "pick_fan"  # noqa: SLF001
        return await async_step_temp_control_config(flow, None)

    label = fan_labels.get(device_id, device_id)
    defaults = _get_device_settings_defaults(flow, device_id)

    if user_input is not None:
        enabled_now = set(helper.get_enabled_devices_for_feature(feature_id))
        if user_input.get("enabled"):
            enabled_now.add(device_id)
        else:
            enabled_now.discard(device_id)
        helper.set_enabled_devices_for_feature(feature_id, sorted(enabled_now))

        settings: dict[str, Any] = {
            key: float(user_input[key])
            for key in (
                "comfort_delta_activate",
                "comfort_delta_deactivate",
                "cooling_delta_activate",
                "cooling_delta_deactivate",
                "min_outdoor_temp",
                "dewpoint_margin_c",
                "supply_cooler_delta_activate",
                "supply_cooler_delta_deactivate",
                "min_supply_temp",
            )
            if user_input.get(key) is not None
        }
        if user_input.get("min_bypass_mode_interval_seconds") is not None:
            settings["min_bypass_mode_interval_seconds"] = int(
                user_input["min_bypass_mode_interval_seconds"]
            )
        if user_input.get("default_desired_speed") is not None:
            settings["default_desired_speed"] = str(user_input["default_desired_speed"])
        settings["dewpoint_guard_enabled"] = bool(
            user_input.get("dewpoint_guard_enabled", False)
        )
        _persist_temp_control_settings(flow, device_id, settings)

        if len(fan_ids) > 1:
            flow._tempctrl_stage = "pick_fan"  # noqa: SLF001
            return await async_step_temp_control_config(flow, None)
        return await _finish()

    is_enabled = device_id in _enabled_fans()
    schema = probatio.Schema(
        {
            probatio.Required("enabled", default=is_enabled): bool,
            probatio.Required(
                "comfort_delta_activate", default=defaults["comfort_delta_activate"]
            ): probatio.Coerce(float),
            probatio.Required(
                "comfort_delta_deactivate", default=defaults["comfort_delta_deactivate"]
            ): probatio.Coerce(float),
            probatio.Required(
                "cooling_delta_activate",
                default=defaults["cooling_delta_activate"],
            ): probatio.Coerce(float),
            probatio.Required(
                "cooling_delta_deactivate",
                default=defaults["cooling_delta_deactivate"],
            ): probatio.Coerce(float),
            probatio.Required(
                "min_outdoor_temp", default=defaults["min_outdoor_temp"]
            ): probatio.Coerce(float),
            probatio.Required(
                "min_bypass_mode_interval_seconds",
                default=defaults["min_bypass_mode_interval_seconds"],
            ): probatio.Coerce(int),
            probatio.Required(
                "default_desired_speed",
                default=defaults["default_desired_speed"],
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(value="low", label="Low"),
                        selector.SelectOptionDict(value="medium", label="Medium"),
                        selector.SelectOptionDict(value="high", label="High"),
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            probatio.Required(
                "dewpoint_guard_enabled", default=defaults["dewpoint_guard_enabled"]
            ): bool,
            probatio.Required(
                "dewpoint_margin_c", default=defaults["dewpoint_margin_c"]
            ): probatio.Coerce(float),
            probatio.Required(
                "supply_cooler_delta_activate",
                default=defaults["supply_cooler_delta_activate"],
            ): probatio.Coerce(float),
            probatio.Required(
                "supply_cooler_delta_deactivate",
                default=defaults["supply_cooler_delta_deactivate"],
            ): probatio.Coerce(float),
            probatio.Required(
                "min_supply_temp", default=defaults["min_supply_temp"]
            ): probatio.Coerce(float),
        }
    )

    info_text = f"🌡️ **{feature_name}** — `{label}`\n\n"
    info_text += (
        "Temperature control settings for this fan. Controls the bypass to "
        "keep indoor temperature near the comfort temperature: deltas are "
        "in °C around the comfort setpoint; dewpoint guard prevents "
        "condensation when cooling; supply cooler settings protect the "
        "supply air temperature."
    )

    return cast(
        "ConfigFlowResult",
        flow.async_show_form(
            step_id="feature_config",
            data_schema=schema,
            description_placeholders={"info": info_text},
        ),
    )
