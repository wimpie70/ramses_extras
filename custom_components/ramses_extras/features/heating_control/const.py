# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Constants for the Heating Control feature.

The switch of the heating. Its options (``FEATURE_PARTS``) turn on or off its
page in the RAMSES RF UI, the dashboard card and the dashboard, each by
itself. All of it is in the ``ramses_rf_ui`` feature, which is always on
and looks whether this one is. The faked sensors go on sending without it.

:platform: Home Assistant
:feature: Heating Control
"""

from typing import Any, Final

DOMAIN: Final = "heating_control"

# The feature creates no entities, cards or websocket commands itself.
FEATURE_DEFINITION: dict[str, Any] = {
    "feature_id": DOMAIN,
    "sensor_configs": {},
    "switch_configs": {},
    "number_configs": {},
    "boolean_configs": {},
    "device_entity_mapping": {},
    "panel_settings": {
        "icon": (
            "M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .5 1.5 1 2 2 2 "
            "0-3-.5-5 1-8z"
        ),
        "needs_change": True,
        "bare": True,
    },
    "panel_example": {
        "module": "panel-example.js",
        "order": 10,
    },
    "websocket_commands": {},
    "card_configs": [],
    "required_entities": {},
    "entity_mappings": {},
}
