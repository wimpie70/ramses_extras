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
from ...framework.helpers.config.settings import (
    device_form_defaults,
    device_form_fields,
    device_form_values,
    persist_device_settings,
)
from .settings import SECTION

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
    return device_form_defaults(SECTION, device_cfg)


def _persist_temp_control_settings(
    flow: Any, device_id: str, settings: dict[str, Any]
) -> None:
    """Persist per-device temp control settings to config entry options."""
    persist_device_settings(
        flow.hass, flow._config_entry, "temp_control", device_id, settings
    )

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

        settings = device_form_values(SECTION, user_input)
        _persist_temp_control_settings(flow, device_id, settings)

        if len(fan_ids) > 1:
            flow._tempctrl_stage = "pick_fan"  # noqa: SLF001
            return await async_step_temp_control_config(flow, None)
        return await _finish()

    is_enabled = device_id in _enabled_fans()
    schema = probatio.Schema(device_form_fields(SECTION, defaults, is_enabled))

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
