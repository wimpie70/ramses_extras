"""Options of the Heating Control feature: the dashboard card."""

from __future__ import annotations

from typing import Any

import probatio

from ...const import AVAILABLE_FEATURES
from .const import DOMAIN, OPT_CARD


async def async_step_heating_control_config(
    # Any, as in the other features' steps: the options flow handler
    # imports this module, and uses private members of it below.
    flow: Any,
    user_input: dict[str, Any] | None,
) -> Any:
    """Show and save the switch of the Heating Control feature.

    The dashboard card is on by default.  Saving returns to the main menu.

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
        card = bool(user_input.get(OPT_CARD, True))
        flow.hass.config_entries.async_update_entry(
            entry, options={**entry.options, OPT_CARD: card}
        )
        return await flow.async_step_main_menu()

    card = bool(entry.options.get(OPT_CARD, True))
    name = AVAILABLE_FEATURES.get(DOMAIN, {}).get("name", DOMAIN)
    return flow.async_show_form(
        step_id="feature_heating_control",
        data_schema=probatio.Schema({probatio.Optional(OPT_CARD, default=card): bool}),
        description_placeholders={"info": f"🖥️ **{name}**\n\nChoose what to show."},
    )
