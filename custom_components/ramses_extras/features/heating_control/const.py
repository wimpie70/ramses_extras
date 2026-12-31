# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Constants for the Heating Control feature.

The switch of the heating. Its options (``FEATURE_PARTS``) turn on or off its
page in the RAMSES RF UI, the dashboard card, the dashboard, and the
schedules on those two, each by itself. This feature owns those visibility
and asset declarations, and the schedules (``www/heating_control``); the
always-on ``ramses_rf_ui`` shell still hosts the shared heating renderer and
registration lifecycle. The faked sensors go on sending without it.

:platform: Home Assistant
:feature: Heating Control
"""

from typing import Any, Final

from .settings import CONTRIBUTION
from .systems_tree import heating_status

DOMAIN: Final = "heating_control"

# The feature creates no entities, cards or websocket commands itself.
FEATURE_DEFINITION: dict[str, Any] = {
    "feature_id": DOMAIN,
    "sensor_configs": {},
    "switch_configs": {},
    "number_configs": {},
    "boolean_configs": {},
    "device_entity_mapping": {},
    "settings_contribution": CONTRIBUTION,
    "panel_settings": {
        "icon": (
            "M12 3c1 4 5 5.5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .5 1.5 1 2 2 2 "
            "0-3-.5-5 1-8z"
        ),
    },
    "panel_example": {
        "module": "panel-example.js",
        "order": 10,
    },
    "websocket_commands": {},
    "systems_tree_provider": heating_status,
    "systems_tree_disabled": {"heating_enabled": False, "schedules": None},
    "panel_assets": [
        {"module": "ramses-rf-ui-card.js", "option": "ramses_rf_ui_card"},
        {
            "module": "ramses-rf-ui-dashboard.js",
            "option": "heating_control_dashboard",
        },
    ],
    "card_configs": [],
    "required_entities": {},
    "entity_mappings": {},
}
