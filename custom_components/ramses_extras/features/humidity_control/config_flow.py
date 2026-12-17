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

    Stage machine (state kept on the flow object):
    - ``devices``: pick which fans the feature is enabled for
    - ``pick_fan``: choose a fan to configure (only when several are
      enabled) or finish
    - ``settings``: per-fan overrun settings — the same values the
      ``number.overrun_minutes_*`` / ``select.overrun_speed_*`` entities
      expose, stored under the same option keys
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
    current_enabled = helper.get_enabled_devices_for_feature(feature_id)

    device_options = [
        selector.SelectOptionDict(
            value=dev_id,
            label=flow._get_device_label(dev),  # noqa: SLF001
        )
        for dev in filtered_devices
        if (dev_id := flow._extract_device_id(dev))  # noqa: SLF001
    ]

    option_values = {opt["value"] for opt in device_options}
    current_enabled = [d for d in current_enabled if d in option_values]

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
        return [d for d in enabled if d in option_values]

    stage = getattr(flow, "_humidity_stage", None) or "devices"

    # ------------------------------------------------------------------
    # Stage: device selection
    # ------------------------------------------------------------------
    if stage == "devices":
        if user_input is not None:
            selected_device_ids = user_input.get("enabled_devices", [])
            helper.set_enabled_devices_for_feature(feature_id, selected_device_ids)
            fans = [d for d in selected_device_ids if d in option_values]
            if not fans:
                return await _finish()
            if len(fans) == 1:
                flow._humidity_fan = fans[0]  # noqa: SLF001
                flow._humidity_stage = "settings"  # noqa: SLF001
            else:
                flow._humidity_stage = "pick_fan"  # noqa: SLF001
            return await async_step_humidity_control_config(flow, None)

        schema = vol.Schema(
            {
                vol.Required(
                    "enabled_devices", default=current_enabled
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=device_options,
                        multiple=True,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
            }
        )
        info_text = f"💧 **{feature_name}**\n\n"
        info_text += (
            "Select the fans humidity control is enabled for. Per-fan "
            "settings (overrun) follow in the next step. Spike detection "
            "sensitivity is configured in Sensor Control — per sensor in "
            "Internal Fan Sensors and per area in the area editor, which "
            "also holds per-area overrun overrides."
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
    # Stage: pick a fan (multi-fan installs only)
    # ------------------------------------------------------------------
    if stage == "pick_fan":
        fans = _enabled_fans()
        if len(fans) <= 1:
            if fans:
                flow._humidity_fan = fans[0]  # noqa: SLF001
                flow._humidity_stage = "settings"  # noqa: SLF001
                return await async_step_humidity_control_config(flow, None)
            return await _finish()

        if user_input is not None:
            picked = str(user_input.get("fan") or "")
            if picked == "done" or picked not in fans:
                return await _finish()
            flow._humidity_fan = picked  # noqa: SLF001
            flow._humidity_stage = "settings"  # noqa: SLF001
            return await async_step_humidity_control_config(flow, None)

        fan_options = [
            selector.SelectOptionDict(
                value=device_id,
                label=flow._get_device_label(device_id),  # noqa: SLF001
            )
            for device_id in fans
        ]
        fan_options.append(
            selector.SelectOptionDict(value="done", label="✔ Done — finish")
        )
        schema = vol.Schema(
            {
                vol.Required("fan", default=fans[0]): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=fan_options,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
            }
        )
        info_text = f"💧 **{feature_name}**\n\nSelect a fan to configure."
        return cast(
            "ConfigFlowResult",
            flow.async_show_form(
                step_id="feature_config",
                data_schema=schema,
                description_placeholders={"info": info_text},
            ),
        )

    # ------------------------------------------------------------------
    # Stage: per-fan settings
    # ------------------------------------------------------------------
    fans = _enabled_fans()
    device_id = getattr(flow, "_humidity_fan", None) or (fans[0] if fans else None)
    if device_id is None:
        return await _finish()
    flow._humidity_fan = device_id  # noqa: SLF001

    if user_input is not None:
        settings: dict[str, Any] = {}
        if user_input.get("overrun_minutes") is not None:
            settings["overrun_minutes"] = float(user_input["overrun_minutes"])
        if user_input.get("overrun_speed") is not None:
            settings["overrun_speed"] = str(user_input["overrun_speed"])
        if settings:
            _persist_overrun_settings(flow, device_id, settings)
        if len(fans) > 1:
            flow._humidity_stage = "pick_fan"  # noqa: SLF001
            return await async_step_humidity_control_config(flow, None)
        return await _finish()

    defaults = _get_device_overrun_defaults(flow, device_id)
    label = flow._get_device_label(device_id)  # noqa: SLF001
    schema = vol.Schema(
        {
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
        "Post-boost overrun settings for this fan. These are the same "
        "values as the `number.overrun_minutes_*` / `select.overrun_speed_*` "
        "entities — editing either side updates both. overrun_minutes 0 "
        "disables the fallback overrun. Per-area overrides live in the "
        "sensor_control area editor."
    )
    return cast(
        "ConfigFlowResult",
        flow.async_show_form(
            step_id="feature_config",
            data_schema=schema,
            description_placeholders={"info": info_text},
        ),
    )
