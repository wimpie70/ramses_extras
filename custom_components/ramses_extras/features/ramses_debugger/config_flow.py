from __future__ import annotations

import logging
from typing import Any

import probatio

from ...const import AVAILABLE_FEATURES
from .settings import SECTION

_LOGGER = logging.getLogger(__name__)


async def async_step_ramses_debugger_config(
    flow: Any,
    user_input: dict[str, Any] | None,
) -> Any:
    feature_id = "ramses_debugger"
    feature_config = AVAILABLE_FEATURES.get(feature_id, {})

    hass: Any = getattr(flow, "hass", None)
    refresh = getattr(flow, "_refresh_config_entry", None)
    if callable(refresh):
        if hass is not None:
            refresh(hass)
        else:
            refresh()

    if user_input is not None:
        new_options = dict(flow._config_entry.options)  # noqa: SLF001

        for setting in SECTION.settings:
            value = user_input.get(setting.key)
            if type(value) is setting.kind:
                new_options[setting.key] = (
                    value.strip() if isinstance(value, str) else value
                )

        flow.hass.config_entries.async_update_entry(
            flow._config_entry,  # noqa: SLF001
            options=new_options,
        )
        return await flow.async_step_main_menu()

    data_schema = probatio.Schema(
        SECTION.fields(hass, flow._config_entry.options)  # noqa: SLF001
    )

    info_text = "🧰 **" + str(feature_config.get("name", feature_id)) + "**\n\n"
    info_text += "Configure options for the Ramses Debugger cards and backend."

    return flow.async_show_form(
        step_id="feature_ramses_debugger",
        data_schema=data_schema,
        description_placeholders={"info": info_text},
    )
