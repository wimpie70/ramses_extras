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
    """Handle humidity_control configuration."""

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

    minutes_field = "overrun_minutes_{}"
    speed_field = "overrun_speed_{}"

    if user_input is not None:
        selected_device_ids = user_input.get("enabled_devices", [])
        helper.set_enabled_devices_for_feature(feature_id, selected_device_ids)

        for device_id in selected_device_ids:
            dev_key = _device_key(device_id)
            minutes = user_input.get(minutes_field.format(dev_key))
            speed = user_input.get(speed_field.format(dev_key))
            if minutes is None and speed is None:
                continue
            settings: dict[str, Any] = {}
            if minutes is not None:
                settings["overrun_minutes"] = float(minutes)
            if speed is not None:
                settings["overrun_speed"] = str(speed)
            _persist_overrun_settings(flow, device_id, settings)

        flow._selected_feature = feature_id  # noqa: SLF001
        flow._temp_matrix_state = helper.get_feature_device_matrix_state()  # noqa: SLF001

        return cast("ConfigFlowResult", await flow._show_matrix_based_confirmation())  # noqa: SLF001

    schema_dict: dict[Any, Any] = {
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

    # Per-device overrun fields — same values as the entities expose
    for opt in device_options:
        device_id = str(opt["value"])
        dev_key = _device_key(device_id)
        defaults = _get_device_overrun_defaults(flow, device_id)
        label = flow._get_device_label(device_id)  # noqa: SLF001
        schema_dict[
            vol.Required(
                minutes_field.format(dev_key),
                default=defaults["overrun_minutes"],
                description={"suffix": f" ({label})"},
            )
        ] = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=120,
                step=1,
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="min",
            )
        )
        schema_dict[
            vol.Required(
                speed_field.format(dev_key),
                default=defaults["overrun_speed"],
                description={"suffix": f" ({label})"},
            )
        ] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(value="low", label="Low"),
                    selector.SelectOptionDict(value="medium", label="Medium"),
                ],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )

    schema = vol.Schema(schema_dict)

    info_text = f"💧 **{feature_name}**\n\n"
    info_text += (
        "Per-device post-boost overrun settings. These are the same values "
        "as the `number.overrun_minutes_*` / `select.overrun_speed_*` "
        "entities — editing either side updates both. "
        "overrun_minutes 0 disables the overrun. Per-area overrides can be "
        "set in the sensor_control area editor."
    )

    return cast(
        "ConfigFlowResult",
        flow.async_show_form(
            step_id="feature_config",
            data_schema=schema,
            description_placeholders={"info": info_text},
        ),
    )
