"""Options of the RAMSES RF UI feature: sidebar panel, dashboard card."""

from __future__ import annotations

from typing import Any

import probatio

from ...const import AVAILABLE_FEATURES
from .const import FEATURE_ID, OPT_CARD, OPT_SIDEBAR


async def async_step_ramses_rf_ui_config(
    # Any, as in the other features' steps: the options flow handler
    # imports this module, and uses private members of it below.
    flow: Any,
    user_input: dict[str, Any] | None,
) -> Any:
    """Show and save the two switches of the RAMSES RF UI feature.

    The switches are the sidebar panel and the dashboard card; both are
    on by default.  Saving returns to the main menu.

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
        new_options[OPT_SIDEBAR] = bool(user_input.get(OPT_SIDEBAR, True))
        new_options[OPT_CARD] = bool(user_input.get(OPT_CARD, True))
        flow.hass.config_entries.async_update_entry(entry, options=new_options)
        return await flow.async_step_main_menu()

    options = entry.options
    data_schema = probatio.Schema(
        {
            probatio.Optional(
                OPT_SIDEBAR, default=bool(options.get(OPT_SIDEBAR, True))
            ): bool,
            probatio.Optional(
                OPT_CARD,
                default=bool(options.get(OPT_CARD, True)),
            ): bool,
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
