# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Core constants for Ramses Extras integration."""

from pathlib import Path
from typing import Any, Callable

DOMAIN = "ramses_extras"

# Top-level hass.data key marking a config-entry reload in progress.
# It cannot live in hass.data[DOMAIN]: unload pops that whole dict
# before the unload callbacks run, so nothing there survives a reload.
RELOAD_PENDING_KEY = "ramses_extras_reload_pending"

# Top-level hass.data key marking that another reload was requested while one
# was in progress. Like RELOAD_PENDING_KEY, it survives unloading hass.data[DOMAIN].
RELOAD_QUEUED_KEY = "ramses_extras_reload_queued"

# Get the integration directory
INTEGRATION_DIR = Path(__file__).parent

# GitHub and documentation URLs
GITHUB_URL = "https://github.com/wimpie70/ramses_extras"
GITHUB_WIKI_URL = f"{GITHUB_URL}/wiki"

# Configuration constants
CONF_NAME = "name"
CONF_ENABLED_FEATURES = "enabled_features"
CONF_ENABLED_WEB_SOCKETS = "enabled_web_sockets"
CONF_MESSAGE_EVENTS = "message_events"

# UI/Frontend constants
CARD_FOLDER = "www"

# Feature identifiers
FEATURE_ID_DEFAULT = "default"
FEATURE_ID_RAMSES_RF_UI = "ramses_rf_ui"
FEATURE_ID_HEATING_CONTROL = "heating_control"
FEATURE_ID_HVAC_FAN_CARD = "hvac_fan_card"
FEATURE_ID_HUMIDITY_CONTROL = "humidity_control"
FEATURE_ID_hello_world = "hello_world"

# Part of Ramses Extras itself: always on, and not in the list of features.
ALWAYS_ON_FEATURES = (FEATURE_ID_DEFAULT, FEATURE_ID_RAMSES_RF_UI)

# What a feature shows, each with a switch of its own: an option of the
# config entry, on until it is turned off, with its name for the summary of
# the changes. They are in the settings of the feature, and below it in the
# list of features.
OPT_HEATING_PAGE = "heating_control_page"
OPT_HEATING_CARD = "ramses_rf_ui_card"
OPT_HEATING_DASHBOARD = "heating_control_dashboard"
OPT_HEATING_SCHEDULES = "heating_control_schedules"
FEATURE_PARTS: dict[str, dict[str, str]] = {
    FEATURE_ID_HEATING_CONTROL: {
        OPT_HEATING_PAGE: "page in the RAMSES RF UI",
        OPT_HEATING_CARD: "card for Home Assistant dashboards",
        OPT_HEATING_DASHBOARD: "dashboard in Home Assistant",
        OPT_HEATING_SCHEDULES: "schedules and setpoints",
    },
}

# Event system constants
EVENT_DEVICE_READY_FOR_ENTITIES = "ramses_device_ready_for_entities"
EVENT_DEVICES_UPDATED = "ramses_extras_devices_updated"

# Platform registry for dynamic feature platform discovery
PLATFORM_REGISTRY: dict[str, dict[str, Callable]] = {}


def register_feature_platform(
    platform: str, feature_name: str, setup_func: Callable
) -> None:
    """Register a feature platform setup function."""
    if platform not in PLATFORM_REGISTRY:
        PLATFORM_REGISTRY[platform] = {}
    PLATFORM_REGISTRY[platform][feature_name] = setup_func


def get_feature_platform_setups(platform: str) -> list[Callable]:
    """Get all registered setup functions for a platform."""
    return list(PLATFORM_REGISTRY.get(platform, {}).values())


# Available features registry - simplified for new architecture
AVAILABLE_FEATURES: dict[str, dict[str, Any]] = {
    "default": {
        "name": "Default",
        "description": "Base humidity sensor available for fan devices",
        "feature_module": "features.default",
        "handler": "handle_hvac_ventilator",
        "default_enabled": True,
        "allowed_device_slugs": ["FAN"],
        # Every fan has its entities, so there is nothing to pick.
        "has_device_config": False,
    },
    "ramses_rf_ui": {
        "name": "RAMSES RF UI",
        "description": "The page with all components, in the sidebar",
        "feature_module": "features.ramses_rf_ui",
        "handler": None,
        "default_enabled": True,
        "allowed_device_slugs": ["*"],
        "has_device_config": False,
    },
    "humidity_control": {
        "name": "Humidity Control",
        "description": "Automatic humidity control and dehumidification management",
        "feature_module": "features.humidity_control",
        "handler": "handle_hvac_ventilator",
        "default_enabled": True,
        "allowed_device_slugs": ["FAN"],
        "has_device_config": True,
    },
    "temp_control": {
        "name": "Temperature Control",
        "description": (
            "Comfort temperature based bypass control (cooling + heat retention)"
        ),
        "feature_module": "features.temp_control",
        "handler": "handle_hvac_ventilator",
        "default_enabled": False,
        "allowed_device_slugs": ["FAN"],
        "has_device_config": True,
    },
    "hvac_fan_card": {
        "name": "HVAC Fan Card",
        "description": "Advanced fan card for control and configuration",
        "feature_module": "features.hvac_fan_card",
        "handler": "handle_hvac_ventilator",
        "default_enabled": False,
        "allowed_device_slugs": ["FAN"],
        # A dashboard card only: it is on for every fan once the feature is.
        "has_device_config": False,
    },
    "hello_world": {
        "name": "Hello World Switch Card",
        "description": (
            "Template feature demonstrating complete Ramses Extras architecture"
        ),
        "feature_module": "features.hello_world",
        "handler": "handle_hvac_ventilator",
        "default_enabled": False,
        "allowed_device_slugs": ["*"],
        "has_device_config": True,
    },
    "sensor_control": {
        "name": "FAN Configuration",
        "description": (
            "Configure FAN sensors: indoor/outdoor temp & humidity,"
            " CO2, and absolute humidity inputs"
        ),
        "feature_module": "features.sensor_control",
        "handler": "handle_hvac_ventilator",
        "default_enabled": False,
        "allowed_device_slugs": ["FAN"],
        "has_device_config": True,
    },
    "co2_control": {
        "name": "CO2 Control",
        "description": "CO2-based ventilation control with multi-zone monitoring",
        "feature_module": "features.co2_control",
        "handler": "handle_hvac_ventilator",
        "default_enabled": False,
        "allowed_device_slugs": ["FAN"],
        "has_device_config": True,
    },
    "ramses_debugger": {
        "name": "Ramses Debugger",
        "description": "Traffic analyser + log explorer cards for debugging",
        "feature_module": "features.ramses_debugger",
        "handler": "handle_hvac_ventilator",
        "default_enabled": False,
        "allowed_device_slugs": ["*"],
        "has_device_config": False,
    },
    "device_status_card": {
        "name": "Ramses Device Status Card",
        "description": (
            "Fleet overview: all devices with status and communication quality"
        ),
        "feature_module": "features.device_status_card",
        "handler": None,
        "default_enabled": False,
        "allowed_device_slugs": ["*"],
        "has_device_config": False,
    },
    "device_simulator": {
        "name": "Device Simulator",
        "description": "Simulate RAMSES devices at the MQTT/serial endpoint "
        "for developer testing",
        "feature_module": "features.device_simulator",
        "handler": None,
        "default_enabled": False,
        "allowed_device_slugs": ["*"],
        "has_device_config": False,
        "platforms": ["sensor"],
        # To be read before it can be turned on
        "warning": (
            "⚠️ **Warning: Advanced Feature**\n\n"
            "The **Device Simulator** is an advanced feature designed for developers "
            "and testing purposes. It simulates RAMSES devices at the MQTT/serial "
            "endpoint and can interact with your actual RF network.\n\n"
            "**Important:**\n"
            "The Device Simulator should **not** be used on your normal HA install, "
            "but you should create a **dedicated sim environment** for it. "
            "The simulator will simulate devices and communicate with Ramses RF "
            "(_rf and _cc) on a very low level.\n\n"
            "**Additional considerations:**\n"
            "• This feature is for advanced users and developers only\n"
            "• You will not need it for normal use\n"
            "• Improper use may affect your RF network or connected devices\n"
            "• Simulated devices may conflict with real devices if misconfigured\n"
            "• Understanding of RAMSES protocol is required\n\n"
            "Please confirm you understand these risks before enabling this feature."
        ),
    },
    "heating_control": {
        "name": "Heating Configuration",
        "description": "Heating and its dashboard card",
        "feature_module": "features.heating_control",
        "handler": None,
        "default_enabled": False,
        "allowed_device_slugs": ["*"],
        "has_device_config": False,
    },
    "floorplan_helper": {
        "name": "Floorplan Helper",
        "description": (
            "Generate a managed ha-floorplan bundle (icons, CSS, rules YAML) "
            "from the discovered RAMSES system"
        ),
        "feature_module": "features.floorplan_helper",
        "handler": None,
        "default_enabled": False,
        "allowed_device_slugs": ["*"],
        "has_device_config": True,
    },
}
