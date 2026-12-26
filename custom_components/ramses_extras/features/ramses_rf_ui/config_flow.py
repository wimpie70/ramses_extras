"""Options of the RAMSES RF UI feature: sidebar panel, dashboard card."""

from __future__ import annotations

from typing import Any

import probatio

from ...const import AVAILABLE_FEATURES
from .const import FEATURE_ID, OPT_CARD, OPT_EXTRAS, OPT_SIDEBAR

# The switches, and what they are until the user says so.
_SWITCHES = {OPT_SIDEBAR: True, OPT_CARD: True, OPT_EXTRAS: False}


async def async_step_ramses_rf_ui_config(
    # Any, as in the other features' steps: the options flow handler
    # imports this module, and uses private members of it below.
    flow: Any,
    user_input: dict[str, Any] | None,
) -> Any:
    """Show and save the switches of the RAMSES RF UI feature.

    The sidebar panel and the dashboard card are on by default; that the
    panel shows all components is off.  Saving returns to the main menu.

    :param flow: The Ramses Extras options flow.
    :type flow: RamsesExtrasOptionsFlowHandler
    :param user_input: The submitted form, or None to show it.
    :type user_input: dict[str, Any] | None
    :returns: The form, or the main menu after saving.
    :rtype: ConfigFlowResult
    """
    refresh = getattr(flow, "_refresh_config_entry", None)
    if callable(refresh):
        refresh(flow.hass)

    entry = flow._config_entry  # noqa: SLF001
    if user_input is not None:
        new_options = dict(entry.options)
        for option, default in _SWITCHES.items():
            new_options[option] = bool(user_input.get(option, default))
        flow.hass.config_entries.async_update_entry(entry, options=new_options)
        return await flow.async_step_main_menu()

    options = entry.options
    data_schema = probatio.Schema(
        {
            probatio.Optional(option, default=bool(options.get(option, default))): bool
            for option, default in _SWITCHES.items()
        }
    )
    name = AVAILABLE_FEATURES.get(FEATURE_ID, {}).get("name", FEATURE_ID)
    info_text = f"🖥️ **{name}**\n\n"
    info_text += "Choose what to show."
    return flow.async_show_form(
        step_id="feature_ramses_rf_ui",
        data_schema=data_schema,
        description_placeholders={"info": info_text},
    )
