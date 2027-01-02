# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""WebSocket commands for the RAMSES RF UI feature.

- ``ramses_extras/ramses_rf_ui/systems/tree``: the ramses_cc heating
  systems as a controller/zone/device tree (see ``system_tree.py``).
- ``ramses_extras/ramses_rf_ui/discovery/devices``: the devices known to
  the ramses_cc passive device scan, with their status.
- ``ramses_extras/ramses_rf_ui/health/weak_signal``: suppress or dismiss a
  device's weak-signal warning (see ``health.py``).
- ``ramses_extras/ramses_rf_ui/health/keep``: stop reporting a silent
  device for some days (see ``health.py``).
- ``ramses_extras/ramses_rf_ui/zones/assign``: put a device in a zone, or
  move it to another, as a given device type (``zone_assign.py``).
- ``ramses_extras/ramses_rf_ui/zones/delete``: delete a zone; its devices
  go to ``orphans_heat``.
- ``ramses_extras/ramses_rf_ui/zones/remove``: take a device out of its
  zone.
- ``ramses_extras/ramses_rf_ui/zones/add``: add an empty zone to a
  controller, for a zone that was not detected.
- ``ramses_extras/ramses_rf_ui/zones/device_order``: the display order
  of the devices of a zone (see ``layout.py``); the schema is not changed.
- ``ramses_extras/ramses_rf_ui/zones/order``: the display order of the
  zones of a controller (see ``layout.py``); the schema is not changed.
- ``ramses_extras/ramses_rf_ui/gateways/packets``: a subscription that
  tells which gateways just received a packet.
- ``ramses_extras/ramses_rf_ui/systems/changes``: a subscription that
  tells when the schema or the options of the ramses_cc config entry
  change, once the reload that causes has settled, and when ramses_cc
  says that its discovery or gateways changed.
- ``ramses_extras/ramses_rf_ui/faked/add``: add a faked room or hot water
  sensor (see ``faking.py``).
- ``ramses_extras/ramses_rf_ui/faked/bind``: bind it to a controller in
  binding mode, and put it in its zone or under the hot water.
- ``ramses_extras/ramses_rf_ui/faked/source``: the Home Assistant sensor
  it takes its temperature from.
- ``ramses_extras/ramses_rf_ui/faked/restore``: put one back that is no
  longer in the schema, for example because that was cleared.
- ``ramses_extras/ramses_rf_ui/faked/forget``: do not offer that.
- ``ramses_extras/ramses_rf_ui/faked/power_cycled``: the controller of a
  missing one was power cycled, so do not ask for it any more.
- ``ramses_extras/ramses_rf_ui/settings``: the settings of Ramses Extras, as
  the features describe them (see ``framework/helpers/config``).
- ``ramses_extras/ramses_rf_ui/settings/save``: save what is changed in them.

All read the coordinator of the loaded ramses_cc config entry.  Actions
on devices (accept, discard, enable, ...) are not duplicated: the panel
calls the ramses_cc services, so the same validation applies.

:platform: Home Assistant
:feature: RAMSES RF UI WebSocket Commands
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

import probatio
from homeassistant.components import websocket_api
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.const import CONF_SCAN_INTERVAL, STATE_UNAVAILABLE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from ramses_rf.const import SZ_ACTUATORS, SZ_SENSOR, SZ_ZONES
from ramses_rf.schemas import SCH_GLOBAL_SCHEMAS

from ...const import (
    ALWAYS_ON_FEATURES,
    AVAILABLE_FEATURES,
)
from ...const import DOMAIN as EXTRAS_DOMAIN
from ...extras_registry import extras_registry
from ...feature_utils import get_enabled_features_dict
from ...framework.helpers import ramses_cc_api
from ...framework.helpers.config.settings_store import (
    SettingsRefusedError,
    async_describe,
    async_save,
)
from ...framework.helpers.fan_speed_arbiter import FanSpeedArbiter
from .accept_gate import (
    ACCEPTED,
    CONTROLLER_PREFIXES,
    accepted_in_schema,
    accepted_roles,
    adoptable_owners,
    foreign_gateways,
    has_other_gateway,
    main_controller,
    owner_choices,
    root_owner,
    schema_controllers,
)
from .cc import (
    ORDER_SCHEMA,
    STRIP_TRAITS,
    CcApiError,
    CcCoordinator,
    devices_left,
    loaded_coordinator,
    scan_entries,
    scan_manager,
)
from .const import LOST, SZ_DEVICE_COMMENTS
from .faking import (
    DHW_INDEX,
    KINDS,
    TYPE_PREFIXES,
    FakedSensorFeed,
    add_sensor,
    async_bind,
    get_feed,
    new_device_id,
    place_sensor,
    restore_sensor,
    sensor_kind,
)
from .health import (
    CONF_SCHEMA,
    WEAK_SIGNAL_ACTIONS,
    UnknownDeviceError,
    active_weak_signals,
    async_keep_device,
    async_resolve_weak_signal,
    can_keep,
)
from .layout import get_layout, sort_devices, sort_zones
from .system_tree import (
    build_system_tree,
    is_faked,
    packet_counts,
    placements,
    scan_zone_hints,
)
from .zone_assign import (
    ZONE_CLASSES,
    ZONE_DEVICE_TYPES,
    ZoneAssignError,
    add_zone,
    assign_to_zone,
    delete_zone,
    is_ventilation,
    remove_from_zone,
    rename_zone,
    set_device_name,
    set_device_owner,
    set_main_tcs,
    zone_index,
)

if TYPE_CHECKING:
    from homeassistant.components.websocket_api import ActiveConnection

_LOGGER = logging.getLogger(__name__)

WS_SYSTEMS_TREE: Final = "ramses_extras/ramses_rf_ui/systems/tree"
WS_DISCOVERY_DEVICES: Final = "ramses_extras/ramses_rf_ui/discovery/devices"
WS_WEAK_SIGNAL: Final = "ramses_extras/ramses_rf_ui/health/weak_signal"
WS_KEEP_DEVICE: Final = "ramses_extras/ramses_rf_ui/health/keep"
WS_ZONE_ASSIGN: Final = "ramses_extras/ramses_rf_ui/zones/assign"
WS_ZONE_REMOVE: Final = "ramses_extras/ramses_rf_ui/zones/remove"
WS_ZONE_DELETE: Final = "ramses_extras/ramses_rf_ui/zones/delete"
WS_ZONE_USE_NAME: Final = "ramses_extras/ramses_rf_ui/zones/use_name"
WS_ZONE_RENAME: Final = "ramses_extras/ramses_rf_ui/zones/rename"
WS_DEVICE_NAME: Final = "ramses_extras/ramses_rf_ui/devices/name"
WS_SET_MAIN_TCS: Final = "ramses_extras/ramses_rf_ui/systems/main"
WS_DEVICE_OWNER: Final = "ramses_extras/ramses_rf_ui/devices/owner"
WS_ZONE_ORDER: Final = "ramses_extras/ramses_rf_ui/zones/order"
WS_DEVICE_ORDER: Final = "ramses_extras/ramses_rf_ui/zones/device_order"
WS_ZONE_ADD: Final = "ramses_extras/ramses_rf_ui/zones/add"
WS_GATEWAY_PACKETS: Final = "ramses_extras/ramses_rf_ui/gateways/packets"
WS_SYSTEMS_CHANGES: Final = "ramses_extras/ramses_rf_ui/systems/changes"
WS_FAKED_ADD: Final = "ramses_extras/ramses_rf_ui/faked/add"
WS_FAKED_BIND: Final = "ramses_extras/ramses_rf_ui/faked/bind"
WS_FAKED_SOURCE: Final = "ramses_extras/ramses_rf_ui/faked/source"
WS_FAKED_RESTORE: Final = "ramses_extras/ramses_rf_ui/faked/restore"
WS_FAKED_FORGET: Final = "ramses_extras/ramses_rf_ui/faked/forget"
WS_FAKED_POWER_CYCLED: Final = "ramses_extras/ramses_rf_ui/faked/power_cycled"
WS_SETTINGS: Final = "ramses_extras/ramses_rf_ui/settings"
WS_SETTINGS_SAVE: Final = "ramses_extras/ramses_rf_ui/settings/save"

# How often to look whether a gateway received packets, while a page asks.
PACKET_CHECK: Final = timedelta(seconds=1)
# How often the settling of ramses_cc is checked after its entry changed.
CHANGE_CHECK: Final = timedelta(seconds=1)
# A change is told about after at most this long, however ramses_cc is.
CHANGE_TIMEOUT: Final = 90.0
# What is taken from the change event of ramses_cc: the schema and options
# are already seen to change in the config entry.
CC_EVENT_CATEGORIES: Final = frozenset({"discovery", "gateway"})

# All of the tree that is for every user of the card and the dashboard. The
# gateways, and what only the panel uses, are for administrators.
DASHBOARD_PARTS: Final = ("systems", "ventilation", "other_devices", "schedules")

ERR_NOT_LOADED: Final = "not_loaded"
ERR_NOT_FOUND: Final = "not_found"
ERR_INVALID_SCHEMA: Final = "invalid_schema"
ERR_CC_TOO_OLD: Final = "ramses_cc_too_old"
ERR_BIND_FAILED: Final = "bind_failed"
ERR_INVALID_SOURCE: Final = "invalid_source"


def _send_edit_error(
    connection: ActiveConnection,
    msg: dict[str, Any],
    err: ZoneAssignError,
    missing: str = "unknown_controller",
) -> None:
    """Send the error of a schema edit that was refused.

    The ``missing`` code (an unknown controller or device) goes out as
    ``not_found``; any other code is passed on as it is.
    """
    code = ERR_NOT_FOUND if err.code == missing else err.code
    connection.send_error(msg["id"], code, str(err))


def _coordinator_for(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> CcCoordinator | None:
    """Return the ramses_cc coordinator, else send ``not_loaded``.

    Also not loaded when the feature is off (it has no saved layout
    then), so a disabled feature does not answer, or write the schema.
    """
    if get_layout(hass) is None:
        connection.send_error(
            msg["id"],
            ERR_NOT_LOADED,
            "The RAMSES RF UI feature is not enabled",
        )
        return None
    if (coordinator := loaded_coordinator(hass)) is not None:
        return coordinator
    connection.send_error(
        msg["id"],
        ERR_NOT_LOADED,
        "RAMSES RF is not loaded",
    )
    return None


def _settings_facts(options: Mapping[str, Any]) -> dict[str, Any]:
    """Return what the list of the settings says of the ramses_cc options.

    Only these values, with the defaults of ramses_cc: the options also
    hold the port, which can have a password in it.

    :param options: The options of the ramses_cc config entry.
    :type options: Mapping[str, Any]
    :returns: The scan interval in seconds, whether the packet log is on
        and for how many days it is kept.
    :rtype: dict[str, Any]
    """
    log = options.get("packet_log") or {}
    return {
        "scan_interval": options.get(CONF_SCAN_INTERVAL, 60),
        "packet_log": bool(log.get("enabled", True)),
        "packet_log_days": log.get("packet_log_retention_days", 7),
    }


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): WS_DISCOVERY_DEVICES})
@callback
def ws_discovery_devices(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return all devices known to the ramses_cc passive device scan.

    Each device is the same dict the ramses_cc
    ``get_discovered_devices`` service fires in its event: the scan
    engine's data merged with the ramses_cc metadata (status, enabled,
    health flags).  The zone ids ramses_cc keeps review notes under are
    left out: they are not devices (see ``zone_name_mismatches``).

    ``scan_enabled`` is False when the passive device scan is off in
    the ramses_cc advanced features; ``devices`` is then empty.
    ``settings`` is always there (see ``_settings_facts``).

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    settings = _settings_facts(coordinator.entry.options)
    manager = scan_manager(coordinator)
    if manager is None:
        connection.send_result(
            msg["id"],
            {"scan_enabled": False, "devices": [], "settings": settings},
        )
        return

    schema = ramses_cc_api.get_schema(coordinator)
    pool = _list_or_empty(_safe(lambda: ramses_cc_api.get_pool_status(coordinator)))
    running = [
        _str_or_none(_safe(lambda: ramses_cc_api.get_active_hgi_id(coordinator)))
    ]
    running += packet_counts(pool)
    feed = get_feed(hass)
    devices = sorted(
        _with_restorable(
            _with_schema(_scan_devices(coordinator), schema),
            feed.restorable(schema) if feed else [],
        ),
        key=lambda device: str(device["device_id"]),
    )
    connection.send_result(
        msg["id"],
        {
            "scan_enabled": True,
            "devices": devices,
            "accepted": accepted_roles(schema, devices),
            "controllers": schema_controllers(schema),
            "main_controller": main_controller(
                schema,
                _str_or_none(_safe(lambda: ramses_cc_api.get_main_tcs_id(coordinator))),
            ),
            "owner": owner_choices(schema)[0],
            "owners": owner_choices(schema),
            "root_owner": root_owner(schema),
            "foreign_gateways": foreign_gateways(schema),
            "other_gateway": has_other_gateway(schema, running),
            "adoptable_owners": adoptable_owners(schema),
            "settings": settings,
            "can_keep": can_keep(coordinator),
        },
    )


# Not admin-only: dashboards (the home card) are for every user, and
# this returns only the structure of the systems, no settings.
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_SYSTEMS_TREE,
        probatio.Optional("include_runtime", default=False): bool,
    }
)
@callback
def ws_systems_tree(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the heating systems as a controller/zone/device tree.

    See ``system_tree.build_system_tree`` for the shape.  Live values
    are not included: the panel reads them from the entity states.
    The zones and their devices are in the display order saved from the
    panel, and the device types a zone can hold are added for the type
    picker.  With
    ``include_runtime`` the zones and devices ramses_rf has learned, but
    the schema lacks, are added with ``learned`` set.  Who is not an
    administrator only gets the ``DASHBOARD_PARTS``.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    schema = ramses_cc_api.get_schema(coordinator)
    feed = get_feed(hass)
    restorable = feed.restorable(schema) if feed else []
    tree = build_system_tree(
        schema if isinstance(schema, dict) else {},
        devices_left(coordinator, schema),
        ramses_cc_api.get_entities(coordinator),
        active_weak_signals(coordinator),
        active_hgi=_str_or_none(
            _safe(lambda: ramses_cc_api.get_active_hgi_id(coordinator))
        ),
        pool_status=_list_or_empty(
            _safe(lambda: ramses_cc_api.get_pool_status(coordinator))
        ),
        zone_hints=scan_zone_hints(_scan_devices(coordinator)),
        include_runtime=bool(msg.get("include_runtime")),
        runtime_zones=ramses_cc_api.get_zones(coordinator),
        feeds=feed.status(schema) if feed else None,
        were_faked={sensor["id"]: sensor["zone"] for sensor in restorable},
    )
    mismatches = zone_name_mismatches(coordinator)
    for system in tree["systems"]:
        for zone in system["zones"]:
            zone["name_mismatch"] = mismatches.get(zone["id"])
    if (layout := get_layout(hass)) is not None:
        # Drop any stale M mark the schema and the controller now agree
        # on, then persist (the handler is synchronous).
        cleared = layout.autoclear_manual_devices(
            schema, scan_zones=_scan_zone_evidence(coordinator)
        )
        if cleared:
            hass.async_create_task(layout.async_persist())
        for system in tree["systems"]:
            for zone in system["zones"]:
                zone["devices"] = sort_devices(
                    zone["devices"], layout.device_order.get(zone["id"], [])
                )
            system["zones"] = sort_zones(
                system["zones"], layout.zone_order.get(system["id"], [])
            )
        layout.mark_tree(tree, schema)
    enabled = _enabled_features(hass)
    tree["features"] = [
        {
            "id": feature_id,
            "name": feature["name"],
            "description": feature["description"],
            "enabled": bool(enabled.get(feature_id)),
        }
        for feature_id, feature in AVAILABLE_FEATURES.items()
        if feature_id not in ALWAYS_ON_FEATURES
    ]
    _enrich_ventilation(hass, tree, enabled)
    for declaration in extras_registry.get_systems_tree_providers():
        feature_id = declaration.get("feature_id")
        if not feature_id:
            continue
        if not enabled.get(feature_id):
            disabled = declaration.get("disabled")
            if isinstance(disabled, Mapping):
                tree.update(disabled)
            continue
        contribution = _safe(partial(declaration["provider"], hass))
        if isinstance(contribution, Mapping):
            tree.update(contribution)
    panel_contributions = []
    for contribution in extras_registry.get_panel_contributions():
        feature_id = contribution.get("feature_id")
        if feature_id and enabled.get(feature_id):
            panel_contributions.append(contribution)
    tree["panel_contributions"] = panel_contributions
    tree["panel_settings"] = extras_registry.get_panel_settings()
    tree["panel_examples"] = extras_registry.get_panel_examples()
    tree["zone_classes"] = [
        {"class": key, "name": name} for key, name in ZONE_CLASSES.items()
    ]
    tree["zone_device_types"] = [
        {"type": dev_type, "role": role, "name": name}
        for dev_type, (role, name) in ZONE_DEVICE_TYPES.items()
    ]
    tree["faked_restorable"] = restorable
    tree["faked_types"] = [
        {"type": dev_type, "kind": kind, "prefix": prefix, "name": name}
        for kind, faked in KINDS.items()
        for dev_type, (prefix, name) in faked.types.items()
    ]
    if not connection.user.is_admin:
        # `schedules` is of the heating feature: not there before it is loaded.
        tree = {part: tree.get(part) for part in DASHBOARD_PARTS}
    connection.send_result(msg["id"], tree)


_SHARED_FAN_ENTITY_TEMPLATES: Final[tuple[str, ...]] = (
    "sensor.indoor_absolute_humidity_{slug}",
    "sensor.outdoor_absolute_humidity_{slug}",
    "sensor.fan_control_mode_{slug}",
    "binary_sensor.transport_state_{slug}",
)


def _control_templates(control: Mapping[str, Any]) -> list[str]:
    """Return every entity template a ventilation control contributes."""
    templates = [
        control.get("switch_template"),
        control.get("active_template"),
    ]
    for key in ("knob_templates", "trigger_templates"):
        value = control.get(key, [])
        if isinstance(value, list):
            templates.extend(value)
    return [template for template in templates if isinstance(template, str)]


def _fan_control_row(control: Mapping[str, Any], slug: str) -> dict[str, Any]:
    """Resolve a feature-owned ventilation control declaration for one fan."""

    def resolve(template: Any) -> str | None:
        return template.format(slug=slug) if isinstance(template, str) else None

    def resolve_list(key: str) -> list[str]:
        templates = control.get(key, [])
        if not isinstance(templates, list):
            return []
        return [
            template.format(slug=slug)
            for template in templates
            if isinstance(template, str)
        ]

    return {
        "feature_id": control["feature_id"],
        "label": control["label"],
        "boost_label": control.get("boost_label", control["label"]),
        "switch_prefix": resolve(control.get("switch_template")),
        "active_prefix": resolve(control.get("active_template")),
        "trigger_prefixes": resolve_list("trigger_templates"),
        "knob_prefixes": resolve_list("knob_templates"),
        "knob_kind": control.get("knob_kind"),
        "knob_title": control.get("knob_title"),
    }


def _enabled_features(hass: HomeAssistant) -> Mapping[str, Any]:
    """Return which features of Ramses Extras are on."""
    enabled = _safe(lambda: get_enabled_features_dict(hass))
    return enabled if isinstance(enabled, Mapping) else {}


def _enrich_ventilation(
    hass: HomeAssistant, tree: dict[str, Any], enabled: Mapping[str, Any]
) -> None:
    """Attach Ramses Extras feature state and areas to ventilation nodes."""
    hass_data = getattr(hass, "data", None)
    domain_data = (
        hass_data.get(EXTRAS_DOMAIN, {}) if isinstance(hass_data, Mapping) else {}
    )
    card = next(
        (
            card
            for card in extras_registry.get_ventilation_cards()
            if enabled.get(card["feature_id"])
        ),
        None,
    )
    if card is not None:
        tree["ventilation_card"] = card.copy()

    ventilation = tree.get("ventilation")
    if not isinstance(ventilation, list) or not ventilation:
        return

    states = getattr(hass, "states", None)
    get_state = getattr(states, "get", None)
    arbiter = (
        domain_data.get("fan_speed_arbiter")
        if isinstance(domain_data, Mapping)
        else None
    )
    area_providers = [
        provider
        for provider in extras_registry.get_ventilation_area_providers()
        if enabled.get(provider["feature_id"])
    ]

    controls = [
        control
        for control in extras_registry.get_ventilation_controls()
        if isinstance(control.get("feature_id"), str)
        and enabled.get(control["feature_id"])
    ]
    for fan in ventilation:
        fan_id = str(fan["id"])
        slug = fan_id.replace(":", "_").lower()
        fan["control_rows"] = [_fan_control_row(control, slug) for control in controls]
        if callable(get_state):
            templates = list(_SHARED_FAN_ENTITY_TEMPLATES)
            for control in controls:
                templates.extend(_control_templates(control))
            extra_ids = [
                eid
                for tpl in templates
                if get_state(eid := tpl.format(slug=slug)) is not None
            ]
            if extra_ids:
                fan["entities"] = sorted({*fan["entities"], *extra_ids})

        if area_providers:
            fan["area_controls"] = [
                {
                    key: provider[key]
                    for key in ("feature_id", "label", "set_enabled_command")
                    if isinstance(provider.get(key), str)
                }
                for provider in area_providers
            ]
            fan["areas"] = [
                {**area, "feature_id": provider["feature_id"]}
                for provider in area_providers
                for areas in [_safe(partial(provider["provider"], hass, fan_id))]
                if isinstance(areas, list)
                for area in areas
                if isinstance(area, Mapping)
            ]

        if isinstance(arbiter, FanSpeedArbiter):
            fan["control"] = arbiter.get_device_debug_state(fan_id)


@websocket_api.websocket_command({probatio.Required("type"): WS_GATEWAY_PACKETS})
@websocket_api.require_admin
@callback
def ws_gateway_packets(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell, until unsubscribed, which gateways just received packets.

    Compares the packet counters of ramses_cc once a second.  It has no
    signal per gateway: a packet heard by two is passed on only once.
    The coordinator is looked up each time, so this goes on by itself
    after ramses_cc reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; events with ``gateways`` are sent on the connection.
    :rtype: None
    """

    def read() -> dict[str, int]:
        coordinator = loaded_coordinator(hass)
        if coordinator is None:
            return {}
        return packet_counts(
            _list_or_empty(_safe(lambda: ramses_cc_api.get_pool_status(coordinator)))
        )

    last = read()

    @callback
    def check(_now: datetime) -> None:
        nonlocal last
        counts = read()
        # Not one seen for the first time, nor a counter that restarted at 0.
        received = [
            gwy_id
            for gwy_id, count in counts.items()
            if count and count != last.get(gwy_id, count)
        ]
        last = counts
        if received:
            connection.send_message(
                websocket_api.event_message(msg["id"], {"gateways": received})
            )

    connection.subscriptions[msg["id"]] = async_track_time_interval(
        hass, check, PACKET_CHECK
    )
    connection.send_result(msg["id"])


def _entry_change_categories(
    before: tuple[Mapping[str, Any], Mapping[str, Any]],
    now: tuple[Mapping[str, Any], Mapping[str, Any]],
) -> set[str]:
    """Return what the change of an entry touched: schema, options or both.

    The serial port and the like are in the data; for what the panel
    shows that is one kind with the options.  The schema is apart: it is
    most of what the systems tree is.
    """
    categories = set()
    if before[1].get("schema") != now[1].get("schema"):
        categories.add("schema")
    rest_before = {key: value for key, value in before[1].items() if key != "schema"}
    rest_now = {key: value for key, value in now[1].items() if key != "schema"}
    if rest_before != rest_now or before[0] != now[0]:
        categories.add("options")
    return categories


@websocket_api.websocket_command({probatio.Required("type"): WS_SYSTEMS_CHANGES})
@websocket_api.require_admin
@callback
def ws_systems_changes(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tell, until unsubscribed, what changed in ramses_cc.

    The schema and the options of the entry decide what the panel shows,
    but the panel cannot see them change: without this it finds them only
    on its refresh timer.  The change is not told about before ramses_cc
    is back from the reload it causes (what is read during it is still
    the old one), unless that takes longer than ``CHANGE_TIMEOUT``.

    What does not show in the entry, discovery and gateways, is taken from
    the change event entity of a ramses_cc that has one.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; events with ``changed`` are sent on the connection.
    :rtype: None
    """

    def snapshot() -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        return {
            entry.entry_id: (dict(entry.data), dict(entry.options))
            for entry in hass.config_entries.async_entries("ramses_cc")
        }

    known = snapshot()
    pending: set[str] = set()
    waiting_since: float | None = None

    @callback
    def add(categories: set[str]) -> None:
        nonlocal waiting_since
        if not categories:
            return
        if not pending:
            waiting_since = time.monotonic()
        pending.update(categories)

    @callback
    def entry_changed(change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain != "ramses_cc" or change is not ConfigEntryChange.UPDATED:
            return
        before = known.get(entry.entry_id)
        now = (dict(entry.data), dict(entry.options))
        known[entry.entry_id] = now
        if before is not None:
            add(_entry_change_categories(before, now))

    @callback
    def cc_changed(event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        # Only a new event counts: not the entity going away, or coming
        # back with its last event after a reload.
        if old is None or new is None or old.state == new.state:
            return
        if STATE_UNAVAILABLE in (old.state, new.state):
            return
        add(set(new.attributes.get("categories") or ()) & CC_EVENT_CATEGORIES)

    @callback
    def check(_now: datetime) -> None:
        nonlocal waiting_since
        if not pending:
            return
        entries = hass.config_entries.async_entries("ramses_cc")
        settled = (
            bool(entries)
            and all(entry.state is ConfigEntryState.LOADED for entry in entries)
            and ramses_cc_api.get_ready_coordinator(hass) is not None
        )
        overtime = time.monotonic() - (waiting_since or 0) >= CHANGE_TIMEOUT
        if not (settled or overtime):
            return
        connection.send_message(
            websocket_api.event_message(msg["id"], {"changed": sorted(pending)})
        )
        pending.clear()
        waiting_since = None

    stop_listening = async_dispatcher_connect(
        hass, SIGNAL_CONFIG_ENTRY_CHANGED, entry_changed
    )
    stop_timer = async_track_time_interval(hass, check, CHANGE_CHECK)
    stop_following = None
    if entity_id := ramses_cc_api.get_change_event_entity_id(hass):
        stop_following = async_track_state_change_event(hass, entity_id, cc_changed)

    def stop() -> None:
        stop_listening()
        stop_timer()
        if stop_following:
            stop_following()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])


def _safe(read: Callable[[], Any]) -> Any:
    """Return ``read()``, or None if ramses_cc does not have it."""
    try:
        return read()
    except Exception:  # noqa: BLE001 - optional information only
        return None


def _str_or_none(value: Any) -> str | None:
    """Return a value if it is a non-empty string, else None."""
    return value if isinstance(value, str) and value else None


def _list_or_empty(value: Any) -> list[Any]:
    """Return a value if it is a list, else an empty list."""
    return value if isinstance(value, list) else []


def _is_child_id(device_id: Any) -> bool:
    """Return whether an id is a zone or circuit id, not a device.

    ramses_cc keeps review notes (zone name mismatches) under ids such
    as ``01:072034_06``.  They are not devices and never send packets;
    a real device id has no underscore (as ramses_cc's own rule).
    """
    return "_" in str(device_id)


def _scan_devices(coordinator: CcCoordinator) -> list[dict[str, Any]]:
    """Return the passive device scan entries of real devices.

    ramses_cc keeps no record of a device that was in the schema before
    it was heard, such as a faked sensor, and then gives it the status of
    a new one.  It is not: as ramses_cc's own review does, one of ours in
    the schema counts as accepted.  ``recorded`` is False for a device
    without a record: ramses_cc cannot disable it.
    """
    manager = scan_manager(coordinator)
    recorded = manager.metadata if manager else {}
    schema = ramses_cc_api.get_schema(coordinator)
    devices = []
    for entry in scan_entries(coordinator):
        dev_id = str(entry.get("device_id"))
        if _is_child_id(dev_id):
            continue
        entry = {**entry, "recorded": dev_id in recorded}
        if not entry["recorded"] and accepted_in_schema(schema, dev_id):
            entry.update(status=ACCEPTED, enabled=True)
        devices.append(entry)
    return devices


def _scan_zone_evidence(coordinator: CcCoordinator) -> dict[str, str]:
    """Return the scan engine's zone evidence by device id.

    The ``scan_zone_index`` and ``scan_bound_to`` of the scan-entry
    metadata are pure RF evidence — never rewritten by schema placement,
    sticky across restarts (ramses_cc issue 1496).  Older ramses_cc serializes no such
    key; the entry is then simply absent here and the caller's fallbacks
    decide.

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: CcCoordinator
    :returns: The zone id by device id, or only the zone index for a
        device not seen bound to a controller.
    :rtype: dict[str, str]
    """
    found: dict[str, str] = {}
    for entry in _scan_devices(coordinator):
        idx = zone_index(entry.get("scan_zone_index"))
        if not (entry.get("device_id") and idx):
            continue
        controller = str(entry.get("scan_bound_to") or "")
        known = controller.startswith(CONTROLLER_PREFIXES)
        found[str(entry["device_id"])] = f"{controller}_{idx}" if known else idx
    return found


def zone_name_mismatches(
    coordinator: CcCoordinator,
) -> dict[str, dict[str, str]]:
    """Return the zones whose schema name is not the controller's.

    ramses_cc notes ``schema=<name>, controller=<name>`` on the entry of
    the zone id (``<controller>_<index>``).

    :param coordinator: The ramses_cc coordinator.
    :type coordinator: CcCoordinator
    :returns: ``{"schema": ..., "controller": ...}`` by zone id.
    :rtype: dict[str, dict[str, str]]
    """
    found: dict[str, dict[str, str]] = {}
    for entry in scan_entries(coordinator):
        zone_id, note = entry.get("device_id"), entry.get("name_mismatch")
        if not (_is_child_id(zone_id) and isinstance(note, str) and note):
            continue
        schema_part, _, controller = note.partition(", controller=")
        found[str(zone_id)] = {
            "schema": schema_part.removeprefix("schema="),
            "controller": controller,
        }
    return found


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_WEAK_SIGNAL,
        probatio.Required("device_id"): str,
        probatio.Required("action"): probatio.In(WEAK_SIGNAL_ACTIONS),
    }
)
@websocket_api.async_response
async def ws_weak_signal(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Suppress or dismiss the weak-signal warning of a device.

    The same choices as ramses_cc Settings -> Review device health.
    The result says whether future warnings are suppressed
    (``suppressed``), or the warning was only dismissed.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    try:
        suppressed = await async_resolve_weak_signal(
            coordinator, msg["device_id"], msg["action"], connection.context(msg)
        )
    except UnknownDeviceError:
        connection.send_error(
            msg["id"], ERR_NOT_FOUND, f"Unknown device {msg['device_id']}"
        )
        return
    except CcApiError as err:
        connection.send_error(msg["id"], ERR_CC_TOO_OLD, str(err))
        return
    connection.send_result(msg["id"], {"suppressed": suppressed})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_KEEP_DEVICE,
        probatio.Required("device_id"): str,
    }
)
@websocket_api.async_response
async def ws_keep_device(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Keep a silent device: stop reporting it for some days.

    The same choice as ramses_cc Settings -> Review device health.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    try:
        await async_keep_device(coordinator, msg["device_id"], connection.context(msg))
    except UnknownDeviceError:
        connection.send_error(
            msg["id"],
            ERR_NOT_FOUND,
            f"Device {msg['device_id']} is not in the scan or the schema",
        )
        return
    except CcApiError as err:
        connection.send_error(msg["id"], ERR_CC_TOO_OLD, str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_ZONE_ASSIGN,
        probatio.Required("device_id"): str,
        probatio.Required("device_type"): probatio.In(list(ZONE_DEVICE_TYPES)),
        probatio.Required("controller_id"): str,
        probatio.Required("zone_idx"): str,
    }
)
@websocket_api.async_response
async def ws_zone_assign(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Put a device in a zone of a controller, as a given device type.

    Writes the ramses_cc system schema (the device's ``_class`` and the
    zone's sensor or actuators); ramses_cc then reloads to apply it.
    A device already in a zone is moved.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return

    entry = coordinator.entry
    schema = entry.options.get(CONF_SCHEMA) or {}
    if not isinstance(schema.get(msg["controller_id"]), dict):
        connection.send_error(
            msg["id"],
            ERR_NOT_FOUND,
            f"Unknown controller {msg['controller_id']}",
        )
        return
    try:
        new_schema = assign_to_zone(
            schema,
            msg["device_id"],
            msg["device_type"],
            msg["controller_id"],
            msg["zone_idx"],
        )
    except ZoneAssignError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    if new_schema == schema:
        # Already so: no write, so no reload and no mark.
        connection.send_result(msg["id"], {"schema": schema})
        return
    _LOGGER.info(
        "RAMSES RF UI: %s (%s) put in zone %s of %s",
        msg["device_id"],
        msg["device_type"],
        msg["zone_idx"],
        msg["controller_id"],
    )
    await _save_schema(
        hass, connection, msg, entry, new_schema, devices=[msg["device_id"]]
    )


async def _save_schema(
    hass: HomeAssistant,
    connection: ActiveConnection,
    msg: dict[str, Any],
    entry: ConfigEntry,
    new_schema: dict[str, Any],
    *,
    devices: Iterable[str] = (),
    result: dict[str, Any] | None = None,
) -> bool:
    """Validate and save a ramses_cc schema; ramses_cc then reloads.

    The devices changed are marked as changed by hand (``M`` in the
    panel).  What is in ``result`` goes out with the new schema.  Returns
    whether it was saved.
    """
    old_schema = entry.options.get(CONF_SCHEMA) or {}
    if write := ramses_cc_api.api_function("async_write_schema"):
        try:
            new_schema = await write(
                entry.runtime_data,
                new_schema,
                reload=True,
                context=connection.context(msg),
            )
        except ServiceValidationError as err:
            connection.send_error(msg["id"], ERR_INVALID_SCHEMA, str(err))
            return False
    else:
        if (problem := _schema_problem(new_schema)) is not None:
            connection.send_error(msg["id"], ERR_INVALID_SCHEMA, problem)
            return False
        new_schema = _ordered(new_schema)
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_SCHEMA: new_schema}
        )
    if (layout := get_layout(hass)) is not None:
        await layout.async_mark_manual(
            devices, old_schema=old_schema, new_schema=new_schema
        )
    connection.send_result(msg["id"], {"schema": new_schema, **(result or {})})
    return True


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_ZONE_ADD,
        probatio.Required("controller_id"): str,
        probatio.Required("zone_idx"): str,
        probatio.Optional("zone_class"): probatio.In(list(ZONE_CLASSES)),
        probatio.Optional("zone_name"): str,
    }
)
@websocket_api.async_response
async def ws_zone_add(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add an empty zone to a controller, as the schema editor would.

    For a zone ramses_rf did not detect.  Writes the ramses_cc system
    schema; ramses_cc then reloads to apply it.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    try:
        new_schema = add_zone(
            entry.options.get(CONF_SCHEMA) or {},
            msg["controller_id"],
            msg["zone_idx"],
            msg.get("zone_class"),
            msg.get("zone_name"),
        )
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err)
        return
    _LOGGER.info(
        "RAMSES RF UI: zone %s added to %s",
        msg["zone_idx"],
        msg["controller_id"],
    )
    await _save_schema(hass, connection, msg, entry, new_schema)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_ZONE_DELETE,
        probatio.Required("controller_id"): str,
        probatio.Required("zone_idx"): str,
    }
)
@websocket_api.async_response
async def ws_zone_delete(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete a zone; its devices go to ``orphans_heat``.

    Writes the ramses_cc system schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    old_schema = entry.options.get(CONF_SCHEMA) or {}
    try:
        ctl, idx = msg["controller_id"], msg["zone_idx"]
        new_schema = delete_zone(old_schema, ctl, idx)
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err)
        return
    # The devices of the zone, now orphans, are marked as moved by hand.
    gone = old_schema[ctl][SZ_ZONES][zone_index(idx)]
    moved = [gone.get(SZ_SENSOR), *(gone.get(SZ_ACTUATORS) or [])]
    moved = [d for d in moved if isinstance(d, str)]
    _LOGGER.info(
        "RAMSES RF UI: zone %s deleted from %s",
        msg["zone_idx"],
        msg["controller_id"],
    )
    await _save_schema(
        hass,
        connection,
        msg,
        entry,
        new_schema,
        devices=moved,
    )


_Entry = dict[str, Any]


def _with_schema(devices: list[_Entry], schema: Any) -> list[_Entry]:
    """Add what the schema has on each scan entry.

    The scan data only has what was seen in the packets: not the
    The scan data only has what was seen in the packets: not the
    ``_owner`` of the schema entry, that it is faked there, nor the
    controller and zone or the fan the device was put under.
    """
    schema = schema if isinstance(schema, dict) else {}
    placed = placements(schema)
    out = []
    for device in devices:
        dev_id = str(device.get("device_id"))
        entry = schema.get(dev_id)
        traits = entry if isinstance(entry, dict) else {}
        owner = traits.get("_owner")
        parent_id, index = placed.get(dev_id, (None, None))
        out.append(
            {
                **device,
                "in_schema": isinstance(entry, dict),
                "faked": bool(device.get("faked")) or is_faked(entry),
                "schema_owner": owner if isinstance(owner, str) else None,
                "schema_bound_to": parent_id,
                "schema_zone_index": index,
                "ventilation": is_ventilation(
                    schema, dev_id, device.get("likely_type")
                ),
            }
        )
    return out


def _with_restorable(
    devices: list[_Entry], restorable: list[dict[str, Any]]
) -> list[_Entry]:
    """Mark the devices that were faked sensors, and add the lost ones.

    ``restorable`` is whether one was seen since it was gone: before that
    there is nothing to restore it for.
    """
    left = {sensor["id"]: sensor for sensor in restorable}
    out = []
    for device in devices:
        if was := left.pop(device["device_id"], None):
            device = {**device, "was_faked": was["zone"], "restorable": was["seen"]}
            if was["lost"]:
                device.update(status=LOST, enabled=True)
        out.append(device)
    return out + [
        {
            "device_id": was["id"],
            "name": was["name"],
            "likely_type": was["type"],
            "status": LOST,
            "enabled": True,
            "recorded": False,
            "in_schema": False,
            "faked": False,
            "was_faked": was["zone"],
            "restorable": False,
            "last_seen": was["since"],
        }
        for was in left.values()
        if was["lost"]
    ]


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_DEVICE_OWNER,
        probatio.Required("device_id"): str,
        probatio.Required("owner"): str,
        probatio.Optional("set_root", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_device_owner(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set the ``_owner`` of a device in the schema.

    Used right after a device is accepted, and to change an owner
    later.  Another owner's name than the schema's tags a device as
    foreign (a neighbour's), as ramses_cc's review does; a gateway's new
    owner is also given to the devices of its previous owner.  Writes
    the ramses_cc system schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    dev = msg["device_id"]
    old_schema = entry.options.get(CONF_SCHEMA) or {}
    try:
        new_schema = set_device_owner(
            old_schema,
            dev,
            msg["owner"],
            bool(msg.get("set_root")),
        )
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err, "unknown_device")
        return
    if new_schema == old_schema:
        # Already so: no write, so no reload.
        connection.send_result(msg["id"], {"schema": new_schema})
        return
    _LOGGER.info("RAMSES RF UI: owner of %s is %r", dev, msg["owner"])
    # Only the device edited is marked: devices that followed a gateway's
    # new owner were not changed by hand, and no other schema key is.
    await _save_schema(hass, connection, msg, entry, new_schema, devices=[dev])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_SET_MAIN_TCS,
        probatio.Required("controller_id"): str,
    }
)
@websocket_api.async_response
async def ws_set_main_tcs(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Make a controller the main one (``main_tcs`` in the schema).

    ramses_cc puts the devices it accepts under the main controller.
    Writes the ramses_cc system schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    ctl = msg["controller_id"]
    try:
        new_schema = set_main_tcs(entry.options.get(CONF_SCHEMA) or {}, ctl)
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err)
        return
    _LOGGER.info("RAMSES RF UI: main controller is now %s", ctl)
    await _save_schema(hass, connection, msg, entry, new_schema)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_ZONE_USE_NAME,
        probatio.Required("controller_id"): str,
        probatio.Required("zone_idx"): str,
    }
)
@websocket_api.async_response
async def ws_zone_use_name(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Put the controller's name of a zone in the schema ``_name``.

    For a zone whose schema name differs from the name the controller
    reports.  The name is the one ramses_cc noted, not one from the
    caller.  Writes the ramses_cc system schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    ctl, idx = msg["controller_id"], zone_index(msg["zone_idx"])
    mismatch = zone_name_mismatches(coordinator).get(f"{ctl}_{idx}")
    if mismatch is None:
        connection.send_error(
            msg["id"], ERR_NOT_FOUND, f"Zone {msg['zone_idx']} has no mismatch"
        )
        return
    try:
        new_schema = rename_zone(
            entry.options.get(CONF_SCHEMA) or {},
            ctl,
            idx,
            mismatch["controller"],
        )
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err)
        return
    _LOGGER.info(
        "RAMSES RF UI: zone %s of %s named %r as the controller has it",
        idx,
        ctl,
        mismatch["controller"],
    )
    await _save_schema(hass, connection, msg, entry, new_schema)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_DEVICE_NAME,
        probatio.Required("device_id"): probatio.Match(r"^\d\d:\d{6}$"),
        probatio.Required("name"): str,
    }
)
@websocket_api.async_response
async def ws_device_name(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set the ``_name`` of a device; a blank name removes it.

    Writes the ``_name`` of the device in the ramses_cc system schema,
    which ramses_cc uses as its display name; ramses_cc then reloads.
    Better to rename the entity in Home Assistant.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    try:
        new_schema = set_device_name(
            entry.options.get(CONF_SCHEMA) or {},
            msg["device_id"],
            msg["name"],
        )
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err, "unknown_device")
        return
    old_schema = entry.options.get(CONF_SCHEMA) or {}
    if new_schema == old_schema:
        # Same name already: no write, so no reload.
        connection.send_result(msg["id"], {"schema": old_schema})
        return
    _LOGGER.info("RAMSES RF UI: device %s renamed", msg["device_id"])
    await _save_schema(
        hass, connection, msg, entry, new_schema, devices=[msg["device_id"]]
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_ZONE_RENAME,
        probatio.Required("controller_id"): str,
        probatio.Required("zone_idx"): str,
        probatio.Required("name"): str,
    }
)
@websocket_api.async_response
async def ws_zone_rename(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set the ``_name`` of a zone, empty or not.

    Writes the ramses_cc system schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    ctl, idx = msg["controller_id"], zone_index(msg["zone_idx"])
    try:
        new_schema = rename_zone(
            entry.options.get(CONF_SCHEMA) or {}, ctl, idx, msg["name"]
        )
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err)
        return
    old_schema = entry.options.get(CONF_SCHEMA) or {}
    if new_schema == old_schema:
        connection.send_result(msg["id"], {"schema": old_schema})
        return
    _LOGGER.info("RAMSES RF UI: zone %s of %s renamed", idx, ctl)
    await _save_schema(hass, connection, msg, entry, new_schema)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {probatio.Required("type"): WS_ZONE_REMOVE, probatio.Required("device_id"): str}
)
@websocket_api.async_response
async def ws_zone_remove(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Take a device out of its zone; it goes to ``orphans_heat``.

    Writes the ramses_cc system schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    try:
        new_schema = remove_from_zone(
            entry.options.get(CONF_SCHEMA) or {}, msg["device_id"]
        )
    except ZoneAssignError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    _LOGGER.info("RAMSES RF UI: %s taken out of its zone", msg["device_id"])
    await _save_schema(
        hass, connection, msg, entry, new_schema, devices=[msg["device_id"]]
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_ZONE_ORDER,
        probatio.Required("controller_id"): str,
        probatio.Required("order"): [str],
    }
)
@websocket_api.async_response
async def ws_zone_order(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save the display order of the zones of a controller.

    Only how the panel and the card show them: the zone numbers of the
    controller and the ramses_cc schema are not changed.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (layout := get_layout(hass)) is None:
        connection.send_error(
            msg["id"],
            ERR_NOT_LOADED,
            "The RAMSES RF UI is off",
        )
        return
    await layout.async_set_zone_order(msg["controller_id"], msg["order"])
    connection.send_result(msg["id"], {"order": msg["order"]})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_DEVICE_ORDER,
        probatio.Required("zone_id"): str,
        probatio.Required("order"): [str],
    }
)
@websocket_api.async_response
async def ws_device_order(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save the display order of the devices of a zone.

    Only how the panel and the card show them: the ramses_cc schema is not
    changed, so ramses_cc does not reload.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (layout := get_layout(hass)) is None:
        connection.send_error(
            msg["id"],
            ERR_NOT_LOADED,
            "The RAMSES RF UI is off",
        )
        return
    await layout.async_set_device_order(msg["zone_id"], msg["order"])
    connection.send_result(msg["id"], {"order": msg["order"]})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_FAKED_ADD,
        probatio.Required("device_type"): probatio.In(list(TYPE_PREFIXES)),
        probatio.Optional("name", default=""): str,
        probatio.Optional("source"): str,
    }
)
@websocket_api.async_response
async def ws_faked_add(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add a faked room or hot water sensor; the result has its id.

    Which of the two it is follows from its device type.
    It is in no zone until it is bound.  Writes the ramses_cc system
    schema; ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    source = msg.get("source")
    schema = ramses_cc_api.get_schema(coordinator)
    if source and _source_refused(connection, msg, coordinator, schema, source):
        return
    known = [
        str(getattr(dev, "id", "")) for dev in ramses_cc_api.get_devices(coordinator)
    ]
    known += [str(dev.get("device_id")) for dev in _scan_devices(coordinator)]
    device_type = msg["device_type"]
    dev_id = new_device_id(device_type, schema, known)
    new_schema = add_sensor(schema, dev_id, device_type, msg.get("name") or "")
    _LOGGER.info("RAMSES RF UI: faked sensor %s (%s) added", dev_id, device_type)
    saved = await _save_schema(
        hass,
        connection,
        msg,
        coordinator.entry,
        new_schema,
        result={"device_id": dev_id},
    )
    if saved and source and (feed := get_feed(hass)) is not None:
        await feed.async_set_source(dev_id, source)


def _source_refused(
    connection: ActiveConnection,
    msg: dict[str, Any],
    coordinator: CcCoordinator,
    schema: Mapping[str, Any],
    source: str,
) -> bool:
    """Send an error for a source a faked sensor cannot have.

    A faked sensor is not a source: it would repeat itself, or another
    that repeats it.
    """
    faked = {
        getattr(entity, "entity_id", None)
        for unique_id, entity in ramses_cc_api.get_entities(coordinator).items()
        if sensor_kind(schema, str(unique_id).partition("-")[0])
    }
    if source.startswith("sensor.") and source not in faked:
        return False
    connection.send_error(
        msg["id"],
        ERR_INVALID_SOURCE,
        f"{source} cannot be the source of a faked sensor.",
    )
    return True


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_FAKED_BIND,
        probatio.Required("device_id"): str,
        probatio.Required("zone_id"): str,
    }
)
@websocket_api.async_response
async def ws_faked_bind(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Bind a faked sensor, and put it where it was bound.

    A controller must be in binding mode.  Nothing is sent when the
    sensor cannot go in the zone picked; the schema only changes once a
    controller has answered.  The sensor goes where that controller says
    (``zone_id`` in the result), which can be another place than the one
    picked.  ramses_cc then reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    entry = coordinator.entry
    dev_id, zone_id = msg["device_id"], msg["zone_id"]
    schema = entry.options.get(CONF_SCHEMA) or {}
    try:
        place_sensor(schema, dev_id, zone_id)
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err)
        return
    kind = str(sensor_kind(schema, dev_id))
    try:
        bound_to = await async_bind(
            hass, coordinator, kind, dev_id, connection.context(msg)
        )
    # Whatever ramses_cc raises: the panel shows it.
    except Exception as err:  # noqa: BLE001
        text = str(err) or type(err).__name__
        _LOGGER.info("RAMSES RF UI: %s was not bound: %s", dev_id, text)
        connection.send_error(msg["id"], ERR_BIND_FAILED, text)
        return
    _LOGGER.info(
        "RAMSES RF UI: %s: %s answered, %s was picked", dev_id, bound_to, zone_id
    )
    # Not the schema from before: it can have changed while binding.
    schema = entry.options.get(CONF_SCHEMA) or {}
    try:
        new_schema = place_sensor(schema, dev_id, bound_to)
    except ZoneAssignError as err:
        ctl_id, _, index = bound_to.rpartition("_")
        place = "hot water" if index == DHW_INDEX else f"zone {index}"
        text = f"{ctl_id} answered, for its {place}, but it cannot be put there: {err}"
        _send_edit_error(connection, msg, ZoneAssignError(err.code, text))
        return
    result = {"zone_id": bound_to}
    if new_schema == schema:
        connection.send_result(msg["id"], {"schema": schema, **result})
        return
    await _save_schema(hass, connection, msg, entry, new_schema, result=result)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_FAKED_SOURCE,
        probatio.Required("device_id"): str,
        probatio.Required("source"): probatio.Any(str, None),
    }
)
@websocket_api.async_response
async def ws_faked_source(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Set where a faked sensor takes its temperature from; None for none.

    The schema is not changed, so ramses_cc does not reload.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    if (feed := _feed_for(hass, connection, msg)) is None:
        return
    dev_id, source = msg["device_id"], msg["source"]
    schema = ramses_cc_api.get_schema(coordinator)
    if source and sensor_kind(schema, dev_id) is None:
        connection.send_error(
            msg["id"], ERR_NOT_FOUND, f"{dev_id} is not a faked sensor"
        )
        return
    if source and _source_refused(connection, msg, coordinator, schema, source):
        return
    await feed.async_set_source(dev_id, source)
    connection.send_result(msg["id"], {"feed": feed.status(schema).get(dev_id)})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_FAKED_RESTORE,
        probatio.Required("device_id"): str,
        probatio.Required("zone_id"): str,
        probatio.Required("source"): probatio.Any(str, None),
    }
)
@websocket_api.async_response
async def ws_faked_restore(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Put a faked sensor back that is no longer in the schema.

    It has the same id, so a controller that has it knows it: it is not
    bound again.  Writes the ramses_cc system schema; ramses_cc then
    reloads.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    if (feed := _feed_for(hass, connection, msg)) is None:
        return
    dev_id, source = msg["device_id"], msg["source"]
    schema = ramses_cc_api.get_schema(coordinator)
    was = next((s for s in feed.restorable(schema) if s["id"] == dev_id), None)
    if was is None:
        connection.send_error(
            msg["id"], ERR_NOT_FOUND, f"There is no faked sensor {dev_id} to restore"
        )
        return
    try:
        new_schema = restore_sensor(schema, dev_id, was, msg["zone_id"])
    except ZoneAssignError as err:
        _send_edit_error(connection, msg, err)
        return
    if source and _source_refused(connection, msg, coordinator, new_schema, source):
        return
    _LOGGER.info("RAMSES RF UI: faked sensor %s restored", dev_id)
    if await _save_schema(hass, connection, msg, coordinator.entry, new_schema):
        await feed.async_set_source(dev_id, source)


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_FAKED_FORGET,
        probatio.Required("device_id"): str,
    }
)
@websocket_api.async_response
async def ws_faked_forget(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Forget a faked sensor that is removed: do not offer to restore it.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (feed := _feed_for(hass, connection, msg)) is None:
        return
    await feed.async_forget(msg["device_id"])
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_FAKED_POWER_CYCLED,
        probatio.Required("controller_id"): str,
    }
)
@websocket_api.async_response
async def ws_faked_power_cycled(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Do not ask to power cycle a controller any more: the user did.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (coordinator := _coordinator_for(hass, connection, msg)) is None:
        return
    if (feed := _feed_for(hass, connection, msg)) is None:
        return
    schema = ramses_cc_api.get_schema(coordinator)
    await feed.async_power_cycled(schema, msg["controller_id"])
    connection.send_result(msg["id"])


def _feed_for(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> FakedSensorFeed | None:
    """Return the feed of the faked sensors, or send an error."""
    if (feed := get_feed(hass)) is None:
        connection.send_error(
            msg["id"], ERR_NOT_LOADED, "Ramses Extras is still starting"
        )
    return feed


def _schema_problem(schema: dict[str, Any]) -> str | None:
    """Return why ramses_rf would refuse a schema, else None."""
    # As the ramses_cc schema editor validates: without its own keys
    # (traits, device comments).  Skipped without its helper.
    if STRIP_TRAITS is None:
        return None
    raw = {k: v for k, v in schema.items() if k != SZ_DEVICE_COMMENTS}
    try:
        SCH_GLOBAL_SCHEMAS(STRIP_TRAITS(raw))
    # Whatever goes wrong, the schema is not saved.
    except Exception as err:  # noqa: BLE001
        return f"The new schema is not valid: {getattr(err, 'msg', err)}"
    return None


def _ordered(schema: dict[str, Any]) -> dict[str, Any]:
    """Return a schema in the ramses_cc key order, when available."""
    if ORDER_SCHEMA is None:
        return schema
    return dict(ORDER_SCHEMA(schema))


def _extras_entry(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> ConfigEntry | None:
    """Return the config entry of Ramses Extras, or say that there is none."""
    entries = hass.config_entries.async_entries(EXTRAS_DOMAIN)
    if entries:
        return entries[0]
    connection.send_error(
        msg["id"], websocket_api.ERR_NOT_FOUND, "Ramses Extras is not set up."
    )
    return None


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): WS_SETTINGS})
@websocket_api.async_response
async def ws_settings(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return the settings of Ramses Extras, as their features describe them.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if entry := _extras_entry(hass, connection, msg):
        connection.send_result(msg["id"], await async_describe(hass, entry))


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_SETTINGS_SAVE,
        probatio.Optional("features", default=dict): {str: bool},
        probatio.Optional("options", default=dict): {str: object},
        probatio.Optional("device_options", default=dict): {str: {str: {str: object}}},
        probatio.Optional("understood", default=dict): {str: bool},
    }
)
@websocket_api.async_response
async def ws_settings_save(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Save what is changed in the settings of Ramses Extras.

    Sends the settings as they are then. When something is not allowed nothing
    is saved, and ``errors`` says why for each.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param connection: The websocket connection of the caller.
    :type connection: ActiveConnection
    :param msg: The websocket message: ``features`` and ``options`` to change,
        and the features whose warning was ``understood``.
    :type msg: dict[str, Any]
    :returns: Nothing; the result is sent on the connection.
    :rtype: None
    """
    if (entry := _extras_entry(hass, connection, msg)) is None:
        return
    try:
        await async_save(
            hass,
            entry,
            msg["features"],
            msg["options"],
            msg["understood"],
            msg.get("device_options", {}),
        )
    except SettingsRefusedError as err:
        connection.send_result(msg["id"], {"errors": err.errors})
        return
    connection.send_result(msg["id"], await async_describe(hass, entry))
