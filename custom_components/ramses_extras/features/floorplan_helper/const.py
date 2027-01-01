# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Constants for the Floorplan Helper feature.

This feature produces a managed bundle for the community `ha-floorplan`
card (https://github.com/ExperienceLovelace/ha-floorplan): a generated
elements SVG, a shared stylesheet, and rules YAML that map RAMSES
entities onto SVG elements. The entity/element/icon mapping is stored
in the integration's config entry options so edits happen inside
ramses_extras and the bundle is regenerated — floorplan YAML is never
hand-maintained.

The feature is global — it reads ramses_cc/ramses_extras entities and
creates no entities of its own besides optional derived binary sensors.

:platform: Home Assistant
:feature: Floorplan Helper
"""

import json
from typing import Any

from ...framework.helpers.config.settings import Contribution, Section

DOMAIN = "floorplan_helper"

# Feature identification
FEATURE_ID = "floorplan_helper"

FEATURE_NAME = "Floorplan Helper"
FEATURE_DESCRIPTION = (
    "Generate a managed ha-floorplan bundle (icons, CSS, rules YAML) "
    "from the discovered RAMSES system"
)

# ---------------------------------------------------------------------------
# Deployed/generated paths (relative to <config>/www/ramses_extras/floorplan)
# ---------------------------------------------------------------------------

# Shipped static assets live under the feature www dir and are deployed by
# the standard card pipeline to /local/ramses_extras/features/floorplan_helper/
FLOORPLAN_STATIC_BASE = "/local/ramses_extras/features/floorplan_helper"
FLOORPLAN_GENERATED_BASE = "/local/ramses_extras/floorplan/generated"
FLOORPLAN_GENERATED_DIR_NAME = "floorplan/generated"

GENERATED_ELEMENTS_SVG = "ramses-elements.svg"
GENERATED_CARD_YAML = "ramses-floorplan-card.yaml"
CARD_YAML_STEM = GENERATED_CARD_YAML.removesuffix(".yaml")
GENERATED_BACKUP_JSON = "ramses-floorplan-backup.json"

# Plan-backup envelope: a single portable file for migration — the
# plan + every option-level extra (zones, captions, icons…) we can't
# put into the editor's own layout. `floorplan_store_project` (the
# actions card dropzone) detects this format and restores both sides.
BACKUP_FORMAT = "ramses_extras.floorplan-backup"
BACKUP_VERSION = 1
STYLESHEET_FILENAME = "ramses-floorplan.css"

# Floorplan Studio plugin provider — a plain Lovelace module resource that
# registers this integration's device source/actions on the editor's public
# plugin API. Auto-registered via FEATURE_DEFINITION.frontend_resources.
STUDIO_PROVIDER_RESOURCE = f"{FLOORPLAN_STATIC_BASE}/ramses-studio-provider.js"

# Markers wrapping generated rules inside the card YAML.  Users keep their
# own rules outside these markers; only the marked block is regenerated.
RULES_BEGIN_MARKER = "# >>> ramses_extras managed rules >>>"
RULES_END_MARKER = "# <<< ramses_extras managed rules <<<"

# ---------------------------------------------------------------------------
# Options section keys (stored under options.ramses_extras.features.floorplan_helper)
# ---------------------------------------------------------------------------

OPTION_SVG_MODE = "svg_mode"
OPTION_CUSTOM_SVG_PATH = "custom_svg_path"
OPTION_ICON_OVERRIDES = "icon_overrides"
# Marker state-caption overrides — maps device id / device class /
# primary entity_id → list of entity ids (each optionally carrying a
# ``|suffix``, e.g. ``sensor.x|°``). Wins over the domain's
# caption_groups; an empty list disables the caption.
OPTION_CAPTION_OVERRIDES = "caption_overrides"
# KEY={disc:color,glyph:color,ring:color,opacity:f} — badge part colours
# per device id / device class / primary entity (caption precedence);
# CSS colours incl. alpha: "#22c55e", "#22c55e80", "rgba(…)", "none"
OPTION_MARKER_STYLE_OVERRIDES = "marker_style_overrides"
# Per-device-class caption selection — maps device class → list of
# caption-group keys (first pattern of the domain's caption_groups,
# e.g. "indoor_temp"). Selected via the config flow multi-selects;
# wins over the domain default but loses to marker.ramsesCaption /
# caption_overrides. Empty list = no caption for the class.
OPTION_CAPTION_FIELDS = "caption_fields"
OPTION_ELEMENT_BINDINGS = "element_bindings"
OPTION_AREA_OVERRIDES = "area_overrides"
OPTION_EXTRA_RULES = "extra_rules"
OPTION_LAST_SNAPSHOT = "last_snapshot"
# Which rooms a device serves (e.g. rooms a WTW ventilates).  Selecting
# the device's marker in studio highlights these rooms; double-click
# opens the device card.  Maps ramses device id → {"areas": [area_id],
# "color": "#hex"}.
OPTION_DEVICE_ZONES = "device_zones"
# Optional dashboard/view path for a zoned device's double-tap — when set,
# the rule navigates there instead of firing the ll-custom popup event
# (which needs the ramses-floorplan-actions card on the same view).
OPTION_DEVICE_VIEW_URL = "device_view_url"
# Backdrop rect injected into merged custom SVGs — the source drawings
# are authored on a transparent page, so without it translucent room
# fills render over the HA theme (dark navy instead of pastel). Empty
# string disables the rect.
OPTION_BACKGROUND = "background"
OPTION_TOOLBAR_ENABLED = "toolbar_enabled"
OPTION_EDITOR_URL = "editor_url"
OPTION_PLANNER_URL = "planner_url"

# Which plan editor owns the SSOT — ``auto`` resolves at call time
# (an editor already holding a plan beats a merely-installed one; the
# actions card's yaml ``editor:`` overrides per card). Keys live in
# ``editors/`` — ``studio`` is the floorplan-studio card, ``hfs`` the
# ha-floorplan-studio integration.
OPTION_EDITOR = "editor"

# Auto-seeded zones (e.g. evohome heat zones discovered from the TCS
# schema) get a deterministic colour from this palette — picked in seed
# order, so zones stay visually distinct without user config.
ZONE_SEED_PALETTE = (
    "#f59e0b",  # amber — warm, heat-adjacent
    "#0ea5e9",  # sky
    "#a855f7",  # purple
    "#14b8a6",  # teal
    "#ef4444",  # red
    "#84cc16",  # lime
    "#ec4899",  # pink
    "#6366f1",  # indigo
)

SVG_MODE_GENERATED = "generated"
SVG_MODE_CUSTOM = "custom"

# floorplan-studio view path (or a vendored/iframe-panel editor URL).
# Internal paths (leading '/') emit a `navigate` tap_action; anything
# else emits `url` (new tab).
DEFAULT_EDITOR_URL = "/floorplan-studio"
# Legacy planner tool URL — no longer surfaced in the UI; kept so stored
# options and the floorplan_set_svg service field stay compatible.
DEFAULT_PLANNER_URL = "https://sleien.github.io/HA-floorplanner-gui/"

# Element ids of the in-SVG toolbar glyphs. Users paste the toolbar <g>
# snippet into custom SVGs; generated SVGs include it automatically.
# ``floorplan.import`` / ``floorplan.planner`` are legacy ids — no rules
# are emitted for them anymore (studio is the editor and project JSON is
# the import format) but older pasted toolbars may still carry them.
TOOLBAR_ELEMENT_EXPORT = "floorplan.export"
TOOLBAR_ELEMENT_IMPORT = "floorplan.import"
TOOLBAR_ELEMENT_UPLOAD = "floorplan.upload"
TOOLBAR_ELEMENT_EDITOR = "floorplan.editor"
TOOLBAR_ELEMENT_PLANNER = "floorplan.planner"

# Dir under <config>/www/ramses_extras/ where user SVGs are uploaded.
FLOORPLAN_UPLOAD_DIR_NAME = "floorplan"

# HA services that bridge marker gestures to frontend events. They are
# deliberately `call-service`-shaped — that is a studio action kind, so
# the full zone/popup semantics persist in the studio project and
# survive studio's own ha-floorplan export. The frontend module
# subscribes to the events and applies classes/dialogs on every card.
ZONE_TOGGLE_SERVICE = "ramses_extras.floorplan_zone_toggle"
DEVICE_VIEW_SERVICE = "ramses_extras.floorplan_device_view"
EVENT_ZONE_TOGGLE = "ramses_extras_floorplan_zone_toggle"
EVENT_DEVICE_VIEW = "ramses_extras_floorplan_device_view"

# Key stamped on every generated rule. ha-floorplan ignores unknown
# rule keys; the importer uses it to skip our own rules so re-importing
# a generated card yaml is idempotent (stale rules never accumulate in
# ``extra_rules``).
GENERATED_RULE_TAG = "rx_gen"

# Serialized-rule substrings that mark a stored extra_rule as a stale
# generated artifact (written before GENERATED_RULE_TAG existed). These
# are filtered at emit time so outdated class expressions can't shadow
# freshly generated rules.
GENERATED_RULE_TOKENS = (
    '"rx-',
    "ramses_fp_action",
    "ramses_zone_sync",
    "ramses_device_id",
    "ramses_entity",
    "ramses_card",
    '"floorplan.toolbar"',
    '"floorplan.export"',
    '"floorplan.import"',
    '"floorplan.upload"',
    '"floorplan.editor"',
    '"floorplan.planner"',
)


def split_top_level_commas(value: str) -> list[str]:
    """Split on commas at parenthesis depth 0 — ``rgba(0,0,0,0.4)``
    stays one item. Shared by the marker-style parsers."""
    parts: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(value):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(value[start:i])
            start = i + 1
    parts.append(value[start:])
    return parts


def is_generated_rule(rule: Any) -> bool:
    """True for rules emitted by the generator — tagged (``rx_gen``) or
    matching the legacy generated signature (untagged rules imported
    before tagging existed)."""
    if not isinstance(rule, dict):
        return False
    if rule.get(GENERATED_RULE_TAG):
        return True
    try:
        blob = json.dumps(rule)
    except TypeError, ValueError:
        return False
    return any(token in blob for token in GENERATED_RULE_TOKENS)


DEFAULT_FLOORPLAN_OPTIONS: dict[str, Any] = {
    OPTION_SVG_MODE: SVG_MODE_GENERATED,
    OPTION_CUSTOM_SVG_PATH: "",
    OPTION_ICON_OVERRIDES: {},
    OPTION_CAPTION_OVERRIDES: {},
    OPTION_CAPTION_FIELDS: {},
    OPTION_MARKER_STYLE_OVERRIDES: {},
    OPTION_ELEMENT_BINDINGS: {},
    OPTION_AREA_OVERRIDES: {},
    OPTION_EXTRA_RULES: [],
    OPTION_DEVICE_ZONES: {},
    OPTION_DEVICE_VIEW_URL: "",
    OPTION_BACKGROUND: "#ffffff",
    OPTION_TOOLBAR_ENABLED: True,
    OPTION_EDITOR_URL: DEFAULT_EDITOR_URL,
    OPTION_EDITOR: "auto",
}

# ---------------------------------------------------------------------------
# Icons — shipped in www/floorplan_helper/icons/<name>.svg
# ---------------------------------------------------------------------------

# Canonical icon keys shipped with the feature. Values are the SVG filenames
# (without extension) under www/floorplan_helper/icons/.
FLOORPLAN_ICONS: tuple[str, ...] = (
    "fan",
    "radiator",
    "valve",
    "water-boiler",
    "thermostat",
    "thermometer",
    "remote",
    "gateway",
    "fire",
    "window-open",
    "battery",
    "co2",
    "gauge",
    "pipe-valve",
    "tablet",
    "help",
)

# Default icon per ramses device class (device._SLUG). Per-entity and
# per-class overrides in options take precedence.
FLOORPLAN_DEVICE_ICON_MAP: dict[str, str] = {
    "FAN": "fan",
    "HVAC": "fan",
    "TRV": "radiator",
    "CTL": "thermostat",
    "OTB": "water-boiler",
    "DHW": "water-boiler",
    "REM": "remote",
    "RND": "remote",
    "DIS": "tablet",
    "HGI": "gateway",
    "BDR": "pipe-valve",
    "UFC": "pipe-valve",
    "CO2": "co2",
    "THM": "thermometer",
    "SEN": "thermometer",
    "SWI": "remote",
}

DEFAULT_ICON = "help"

# Our icon keys → mdi names for floorplan-studio markers (studio's icon
# style renders mdi names; our keys mostly match 1:1).
FLOORPLAN_ICON_MDI: dict[str, str] = {
    "fan": "fan",
    "radiator": "radiator",
    "valve": "valve",
    "water-boiler": "water-boiler",
    "thermostat": "thermostat",
    "thermometer": "thermometer",
    "remote": "remote",
    "gateway": "router-wireless",
    "fire": "fire",
    "window-open": "window-open-variant",
    "battery": "battery",
    "co2": "molecule-co2",
    "gauge": "gauge",
    "pipe-valve": "pipe-valve",
    "tablet": "tablet",
    "help": "help-circle",
}

# Entity-role classification used by the generator to decide which entities
# get rules on an element. Ordered — first match wins for "primary".
ENTITY_ROLE_PATTERNS: dict[str, tuple[str, ...]] = {
    "status": ("_status",),
    "heat_demand": ("heat_demand",),
    "window_open": ("window_open",),
    "battery": ("battery",),
    "fan_rate": ("fan_rate", "fan_speed", "fan_mode"),
    "co2": ("co2_level", "co2_control"),
    "temperature": ("temperature", "indoor_temp", "outdoor_temp", "_temp"),
    "humidity": ("humidity",),
    "setpoint": ("setpoint",),
}

# CSS classes emitted by ramses-floorplan.css that rules reference.
CSS_CLASSES: dict[str, str] = {
    "online": "rx-online",
    "offline": "rx-offline",
    "heat_demand": "rx-heat-demand",
    "window_open": "rx-window-open",
    "fan_spin": "rx-spin",
    "valve_open": "rx-valve-open",
}

# The feature creates no per-device entities of its own besides the derived
# binary sensors declared in platforms/ — and those are registry-driven
# (one binary_sensor per discovered sensor.*_heat_demand), not config-driven.
FLOORPLAN_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}
FLOORPLAN_SWITCH_CONFIGS: dict[str, dict[str, Any]] = {}
FLOORPLAN_NUMBER_CONFIGS: dict[str, dict[str, Any]] = {}
FLOORPLAN_BINARY_SENSOR_CONFIGS: dict[str, dict[str, Any]] = {}

# WebSocket commands
FLOORPLAN_WEBSOCKET_COMMANDS: dict[str, str] = {
    "get_bundle": "ramses_extras/floorplan_helper/get_bundle",
    "get_config": "ramses_extras/floorplan_helper/get_config",
    "get_project": "ramses_extras/floorplan_helper/get_project",
    "get_topology": "ramses_extras/floorplan_helper/get_topology",
    "list_icons": "ramses_extras/floorplan_helper/list_icons",
}

# Entities this feature creates outside the per-device config schema —
# declared so the startup entity janitor doesn't remove them as "extra":
# the global export button and the registry-derived heat-demand sensors.
FLOORPLAN_STANDALONE_ENTITIES: dict[str, list[str]] = {
    "button": ["floorplan_helper*"],
    "binary_sensor": ["*_heat_demand"],
}

# Global feature — works across all device types.
FLOORPLAN_DEVICE_ENTITY_MAPPING: dict[str, dict[str, list[str]]] = {}

FEATURE_DEFINITION: dict[str, Any] = {
    "feature_id": FEATURE_ID,
    "sensor_configs": FLOORPLAN_SENSOR_CONFIGS,
    "switch_configs": FLOORPLAN_SWITCH_CONFIGS,
    "number_configs": FLOORPLAN_NUMBER_CONFIGS,
    "boolean_configs": FLOORPLAN_BINARY_SENSOR_CONFIGS,
    "device_entity_mapping": FLOORPLAN_DEVICE_ENTITY_MAPPING,
    "settings_contribution": Contribution(
        sections=(
            Section(step_id="feature_floorplan_helper", group="other", order=10),
        ),
    ),
    "panel_settings": {
        "icon": ("M4 4h16v16H4zM12 4v9M12 13H4M16 13v7"),
    },
    "panel_example": {
        "module": "panel-example.js",
        "order": 80,
    },
    "websocket_commands": FLOORPLAN_WEBSOCKET_COMMANDS,
    "standalone_entities": FLOORPLAN_STANDALONE_ENTITIES,
    "frontend_resources": [STUDIO_PROVIDER_RESOURCE],
    "card_configs": [],
    "required_entities": {},
    "entity_mappings": {},
}


def load_feature() -> None:
    """Load floorplan_helper feature into the registry."""
    from custom_components.ramses_extras.extras_registry import extras_registry

    extras_registry.register_device_mappings(FLOORPLAN_DEVICE_ENTITY_MAPPING)

    extras_registry.register_websocket_commands(
        FEATURE_ID, FLOORPLAN_WEBSOCKET_COMMANDS
    )

    extras_registry.register_feature(FEATURE_ID)


__all__ = [
    "CSS_CLASSES",
    "DEFAULT_EDITOR_URL",
    "DEFAULT_FLOORPLAN_OPTIONS",
    "DEFAULT_ICON",
    "DEFAULT_PLANNER_URL",
    "DOMAIN",
    "ENTITY_ROLE_PATTERNS",
    "FEATURE_DEFINITION",
    "FEATURE_ID",
    "FLOORPLAN_BINARY_SENSOR_CONFIGS",
    "FLOORPLAN_DEVICE_ENTITY_MAPPING",
    "FLOORPLAN_DEVICE_ICON_MAP",
    "FLOORPLAN_GENERATED_BASE",
    "FLOORPLAN_GENERATED_DIR_NAME",
    "FLOORPLAN_ICONS",
    "FLOORPLAN_ICON_MDI",
    "FLOORPLAN_NUMBER_CONFIGS",
    "FLOORPLAN_SENSOR_CONFIGS",
    "FLOORPLAN_STANDALONE_ENTITIES",
    "FLOORPLAN_STATIC_BASE",
    "FLOORPLAN_SWITCH_CONFIGS",
    "DEVICE_VIEW_SERVICE",
    "EVENT_DEVICE_VIEW",
    "EVENT_ZONE_TOGGLE",
    "FLOORPLAN_UPLOAD_DIR_NAME",
    "ZONE_SEED_PALETTE",
    "ZONE_TOGGLE_SERVICE",
    "FLOORPLAN_WEBSOCKET_COMMANDS",
    "BACKUP_FORMAT",
    "BACKUP_VERSION",
    "CARD_YAML_STEM",
    "GENERATED_BACKUP_JSON",
    "GENERATED_CARD_YAML",
    "GENERATED_ELEMENTS_SVG",
    "STUDIO_PROVIDER_RESOURCE",
    "GENERATED_RULE_TAG",
    "GENERATED_RULE_TOKENS",
    "OPTION_AREA_OVERRIDES",
    "OPTION_BACKGROUND",
    "OPTION_CAPTION_OVERRIDES",
    "OPTION_CAPTION_FIELDS",
    "OPTION_MARKER_STYLE_OVERRIDES",
    "OPTION_CUSTOM_SVG_PATH",
    "OPTION_DEVICE_VIEW_URL",
    "OPTION_DEVICE_ZONES",
    "OPTION_EDITOR_URL",
    "OPTION_EDITOR",
    "OPTION_ELEMENT_BINDINGS",
    "OPTION_EXTRA_RULES",
    "OPTION_ICON_OVERRIDES",
    "OPTION_LAST_SNAPSHOT",
    "OPTION_PLANNER_URL",
    "OPTION_SVG_MODE",
    "OPTION_TOOLBAR_ENABLED",
    "RULES_BEGIN_MARKER",
    "RULES_END_MARKER",
    "STYLESHEET_FILENAME",
    "SVG_MODE_CUSTOM",
    "SVG_MODE_GENERATED",
    "TOOLBAR_ELEMENT_EDITOR",
    "TOOLBAR_ELEMENT_EXPORT",
    "TOOLBAR_ELEMENT_IMPORT",
    "TOOLBAR_ELEMENT_PLANNER",
    "TOOLBAR_ELEMENT_UPLOAD",
    "is_generated_rule",
    "load_feature",
    "split_top_level_commas",
]
