"""Feature-specific config flow for humidity_control.

Provides device selection plus per-device overrun settings. The overrun
values are stored under the same per-device option keys that the
``number.overrun_minutes_*`` / ``select.overrun_speed_*`` entities use, so
both write paths stay in sync: editing here updates the entities and vice
versa.

Called by the root options flow via:
- custom_components.ramses_extras.config_flow.RamsesExtrasOptionsFlowHandler
  -> async_step_feature_config()
  -> imports this module and calls async_step_humidity_control_config(flow, user_input)
"""

from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any, cast

import voluptuous as vol
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.helpers import selector

from ...const import AVAILABLE_FEATURES
from ...framework.helpers.config.migration import get_migrated_feature_section

_LOGGER = logging.getLogger(__name__)


def _device_key(device_id: str) -> str:
    return str(device_id).replace(":", "_")


def _get_device_overrun_defaults(flow: Any, device_id: str) -> dict[str, Any]:
    options = dict(flow._config_entry.options or {})
    merged = dict(flow._config_entry.data or {})
    merged.update(options)

    section = get_migrated_feature_section(merged, "humidity_control")
    device_cfg = section.get(_device_key(device_id))
    device_cfg = device_cfg if isinstance(device_cfg, dict) else {}

    return {
        "overrun_minutes": float(device_cfg.get("overrun_minutes", 0)),
        "overrun_speed": str(device_cfg.get("overrun_speed", "medium")),
    }


def _persist_overrun_settings(
    flow: Any, device_id: str, settings: dict[str, Any]
) -> None:
    """Write overrun settings to the same keys the entities use."""
    config_entry = flow._config_entry
    options = dict(config_entry.options)
    dev_key = _device_key(device_id)

    # Legacy store
    legacy_section = options.get("humidity_control")
    legacy_section = legacy_section if isinstance(legacy_section, dict) else {}
    legacy_section = dict(legacy_section)
    legacy_device = legacy_section.get(dev_key)
    legacy_device = legacy_device if isinstance(legacy_device, dict) else {}
    legacy_device = dict(legacy_device)
    legacy_device.update(settings)
    legacy_section[dev_key] = legacy_device
    options["humidity_control"] = legacy_section

    # Canonical store
    root = options.get("ramses_extras")
    root = root if isinstance(root, dict) else {}
    root = dict(root)
    features = root.get("features")
    features = features if isinstance(features, dict) else {}
    features = dict(features)
    canonical = features.get("humidity_control")
    canonical = canonical if isinstance(canonical, dict) else {}
    canonical = dict(canonical)
    canonical_device = canonical.get(dev_key)
    canonical_device = canonical_device if isinstance(canonical_device, dict) else {}
    canonical_device = dict(canonical_device)
    canonical_device.update(settings)
    canonical[dev_key] = canonical_device
    features["humidity_control"] = canonical
    root["features"] = features
    options["ramses_extras"] = root

    flow.hass.config_entries.async_update_entry(config_entry, options=options)

    refresh = getattr(flow, "_refresh_config_entry", None)
    if callable(refresh):
        refresh(flow.hass)


async def async_step_humidity_control_config(
    flow: Any, user_input: dict[str, Any] | None = None
) -> ConfigFlowResult:
    """Handle humidity_control configuration.

    Menu structure (state kept on the flow object):
    - ``pick_fan``: list the fans, annotated with their enabled state —
      skipped when zero or one fan is available.  Everything after this
      step explicitly applies to the picked fan only.
    - ``settings``: per-fan configuration — an enable toggle plus the
      overrun settings.  The overrun values are the same ones the
      ``number.overrun_minutes_*`` / ``select.overrun_speed_*`` entities
      expose, stored under the same option keys.
    """

    feature_id = "humidity_control"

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
        flow._humidity_stage = None  # noqa: SLF001
        flow._humidity_fan = None  # noqa: SLF001
        return cast(
            "ConfigFlowResult",
            await flow._show_matrix_based_confirmation(),  # noqa: SLF001
        )

    def _enabled_fans() -> list[str]:
        enabled = helper.get_enabled_devices_for_feature(feature_id)
        return [d for d in enabled if d in fan_ids]

    if not fan_ids:
        return await _finish()

    stage = getattr(flow, "_humidity_stage", None) or "pick_fan"

    # ------------------------------------------------------------------
    # Stage: pick a fan — skipped automatically for single-fan installs
    # ------------------------------------------------------------------
    if stage == "pick_fan":
        if len(fan_ids) == 1:
            flow._humidity_fan = fan_ids[0]  # noqa: SLF001
            flow._humidity_stage = "settings"  # noqa: SLF001
            return await async_step_humidity_control_config(flow, None)

        if user_input is not None:
            picked = str(user_input.get("fan") or "")
            if picked == "done" or picked not in fan_ids:
                return await _finish()
            flow._humidity_fan = picked  # noqa: SLF001
            flow._humidity_stage = "settings"  # noqa: SLF001
            return await async_step_humidity_control_config(flow, None)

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
        schema = vol.Schema(
            {
                vol.Required("fan", default="done"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=fan_options,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
            }
        )
        info_text = f"💧 **{feature_name}**\n\n"
        info_text += (
            "Select a fan to configure its humidity control. Enabled fans "
            "are marked. Spike detection sensitivity is configured in "
            "Sensor Control — per sensor in Internal Fan Sensors and per "
            "area in the area editor, which also holds per-area overrun "
            "overrides."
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
    device_id = getattr(flow, "_humidity_fan", None)
    if device_id not in fan_ids:
        flow._humidity_stage = "pick_fan"  # noqa: SLF001
        return await async_step_humidity_control_config(flow, None)

    label = fan_labels.get(device_id, device_id)

    if user_input is not None:
        # Enablement is per fan: rewrite the enabled list accordingly
        enabled_now = set(helper.get_enabled_devices_for_feature(feature_id))
        if user_input.get("enabled"):
            enabled_now.add(device_id)
        else:
            enabled_now.discard(device_id)
        helper.set_enabled_devices_for_feature(feature_id, sorted(enabled_now))

        settings: dict[str, Any] = {}
        if user_input.get("overrun_minutes") is not None:
            settings["overrun_minutes"] = float(user_input["overrun_minutes"])
        if user_input.get("overrun_speed") is not None:
            settings["overrun_speed"] = str(user_input["overrun_speed"])
        if settings:
            _persist_overrun_settings(flow, device_id, settings)

        if len(fan_ids) > 1:
            flow._humidity_stage = "pick_fan"  # noqa: SLF001
            return await async_step_humidity_control_config(flow, None)
        return await _finish()

    defaults = _get_device_overrun_defaults(flow, device_id)
    is_enabled = device_id in _enabled_fans()
    schema = vol.Schema(
        {
            vol.Required("enabled", default=is_enabled): bool,
            vol.Required(
                "overrun_minutes", default=defaults["overrun_minutes"]
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=120,
                    step=1,
                    mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="min",
                )
            ),
            vol.Required(
                "overrun_speed", default=defaults["overrun_speed"]
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(value="low", label="Low"),
                        selector.SelectOptionDict(value="medium", label="Medium"),
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
        }
    )
    info_text = f"💧 **{feature_name}** — `{label}`\n\n"
    info_text += (
        "Humidity control settings for this fan. The overrun values are "
        "the same as the `number.overrun_minutes_*` / "
        "`select.overrun_speed_*` entities — editing either side updates "
        "both. overrun_minutes 0 disables the fallback overrun. Per-area "
        "overrides live in the sensor_control area editor."
    )
    return cast(
        "ConfigFlowResult",
        flow.async_show_form(
            step_id="feature_config",
            data_schema=schema,
            description_placeholders={"info": info_text},
        ),
    )
