# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Constants for the Heating Control feature.

The switch of the heating: its part of the RAMSES RF UI, and the
dashboard card with its dashboard strategy. All of it is in the
``ramses_rf_ui`` feature, which is always on and looks whether this one
is. The faked sensors go on sending without it.

:platform: Home Assistant
:feature: Heating Control
"""

from typing import Any, Final

DOMAIN: Final = "heating_control"

# Feature option (in the Ramses Extras config entry options).
OPT_CARD: Final = "ramses_rf_ui_card"

# The feature creates no entities, cards or websocket commands itself.
FEATURE_DEFINITION: dict[str, Any] = {
    "feature_id": DOMAIN,
    "sensor_configs": {},
    "switch_configs": {},
    "number_configs": {},
    "boolean_configs": {},
    "device_entity_mapping": {},
    "websocket_commands": {},
    "card_configs": [],
    "required_entities": {},
    "entity_mappings": {},
}
