from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from ....const import (
    ALWAYS_ON_FEATURES,
    AVAILABLE_FEATURES,
    FEATURE_ID_HEATING_CONTROL,
    FEATURE_ID_RAMSES_RF_UI,
    OPT_HEATING_CARD,
    OPT_HEATING_DASHBOARD,
)
from .model import (
    CONFIG_DEBUG_LEVELS_KEY,
    CONFIG_DEVICE_FEATURE_MATRIX_KEY,
    CONFIG_DEVICES_KEY,
    CONFIG_ENABLED_FEATURES_KEY,
    CONFIG_FANS_KEY,
    CONFIG_FEATURES_KEY,
    CONFIG_FRAMEWORK_KEY,
    CONFIG_RAMSES_DEBUGGER_KEY,
    CONFIG_ROOT_KEY,
    DEBUG_LEVELS_FRAMEWORK_OPTION_MAP,
    RAMSES_DEBUGGER_FRAMEWORK_OPTION_MAP,
    REMOTE_BINDING_BINDINGS_KEY,
    REMOTE_BINDING_REM_ID_KEY,
    REMOTE_BINDING_REMOTE_ID_KEY,
    SENSOR_CONTROL_SECTION_KEYS,
    get_feature_section,
    make_empty_config_model,
    normalize_device_id,
    set_feature_section,
)

# Feature IDs used by this module
FEATURE_SENSOR_CONTROL = "sensor_control"
FEATURE_ZONES = "zones"
FEATURE_REMOTE_BINDING = "remote_binding"


def _filter_enabled_features(raw: dict[str, Any]) -> dict[str, Any]:
    return {k: deepcopy(v) for k, v in raw.items() if k in AVAILABLE_FEATURES}


def _stored_features(
    data: Mapping[str, Any], options: Mapping[str, Any]
) -> dict[str, Any]:
    """Return the features as the config entry has them now."""
    stored = (
        data.get(CONFIG_ENABLED_FEATURES_KEY)
        or (options.get(CONFIG_ROOT_KEY) or {}).get(CONFIG_ENABLED_FEATURES_KEY)
        or options.get(CONFIG_ENABLED_FEATURES_KEY)
        or {}
    )
    if isinstance(stored, list):
        return dict.fromkeys(stored, True)
    return dict(stored) if isinstance(stored, Mapping) else {}


def migrate_heating_options(
    data: Mapping[str, Any], options: Mapping[str, Any]
) -> dict[str, Any] | None:
    """Return the options after the update to Heating Control, None to keep them.

    One switch used to be for the card and the dashboard together. Now the
    dashboard has its own, on by default: who had turned off that one switch
    keeps both off. Only while the features do not have the heating yet, so
    once: after that, the card off by itself is what the user chose.

    Only for the first version with Heating Control: take it out in the next.

    :param data: The data of the Ramses Extras config entry.
    :type data: Mapping[str, Any]
    :param options: Its options.
    :type options: Mapping[str, Any]
    :returns: The options for the entry, None when nothing changes.
    :rtype: dict[str, Any] | None
    """
    if (
        FEATURE_ID_HEATING_CONTROL in _stored_features(data, options)
        or options.get(OPT_HEATING_CARD, True)
        or OPT_HEATING_DASHBOARD in options
    ):
        return None
    return {**options, OPT_HEATING_DASHBOARD: False}


def migrate_enabled_features(
    data: Mapping[str, Any], options: Mapping[str, Any]
) -> dict[str, bool] | None:
    """Return the features as they are stored from now on, or None if they are.

    The RAMSES RF UI used to be a feature that was off at first. Now it is
    always on, and the heating in it is a feature of its own. Who had turned
    on the RAMSES RF UI keeps the heating, for the others it is off.

    :param data: The data of the Ramses Extras config entry.
    :type data: Mapping[str, Any]
    :param options: Its options, that count when the data has no features.
    :type options: Mapping[str, Any]
    :returns: The features for the data of the entry, None when nothing changes.
    :rtype: dict[str, bool] | None
    """
    stored = _stored_features(data, options)
    features = {
        FEATURE_ID_HEATING_CONTROL: bool(stored.get(FEATURE_ID_RAMSES_RF_UI)),
        **stored,
        **dict.fromkeys(ALWAYS_ON_FEATURES, True),
    }
    return None if features == stored else features


def migrate_to_canonical_config(raw_config: dict[str, Any]) -> dict[str, Any]:
    canonical = make_empty_config_model()

    root = canonical.get(CONFIG_ROOT_KEY)
    if isinstance(root, dict):
        framework_section: dict[str, Any] = {}
        debug_levels: dict[str, Any] = {}
        for option_key, yaml_key in DEBUG_LEVELS_FRAMEWORK_OPTION_MAP.items():
            value = raw_config.get(option_key)
            if isinstance(value, str) and value.strip():
                debug_levels[yaml_key] = value.strip()

        if debug_levels:
            framework_section[CONFIG_DEBUG_LEVELS_KEY] = debug_levels

        debugger_options: dict[str, Any] = {}
        for option_key, yaml_key in RAMSES_DEBUGGER_FRAMEWORK_OPTION_MAP.items():
            value = raw_config.get(option_key)
            if isinstance(value, str) and value.strip():
                debugger_options[yaml_key] = value.strip()
            elif isinstance(value, int):
                debugger_options[yaml_key] = int(value)

        if debugger_options:
            framework_section[CONFIG_RAMSES_DEBUGGER_KEY] = debugger_options

        if framework_section:
            root[CONFIG_FRAMEWORK_KEY] = framework_section

        enabled_features = raw_config.get(CONFIG_ENABLED_FEATURES_KEY)
        if isinstance(enabled_features, dict):
            root[CONFIG_ENABLED_FEATURES_KEY] = _filter_enabled_features(
                enabled_features
            )

        device_feature_matrix = raw_config.get(CONFIG_DEVICE_FEATURE_MATRIX_KEY)
        if isinstance(device_feature_matrix, dict):
            root[CONFIG_DEVICE_FEATURE_MATRIX_KEY] = deepcopy(device_feature_matrix)

    for feature_id, section in raw_config.items():
        if feature_id == "ramses_extras":
            continue
        if feature_id in (
            CONFIG_ENABLED_FEATURES_KEY,
            CONFIG_DEVICE_FEATURE_MATRIX_KEY,
        ):
            continue
        if not isinstance(section, dict):
            continue

        migrated_section = migrate_feature_section(feature_id, section)
        set_feature_section(canonical, feature_id, migrated_section)

    root_section = raw_config.get("ramses_extras")
    if isinstance(root_section, dict):
        if isinstance(root, dict):
            framework = root_section.get(CONFIG_FRAMEWORK_KEY)
            if isinstance(framework, dict):
                root_framework = root.get(CONFIG_FRAMEWORK_KEY)
                if not isinstance(root_framework, dict):
                    root_framework = {}
                    root[CONFIG_FRAMEWORK_KEY] = root_framework

                for k, v in framework.items():
                    if isinstance(k, str):
                        root_framework[k] = deepcopy(v)

            enabled_features = root_section.get(CONFIG_ENABLED_FEATURES_KEY)
            if isinstance(enabled_features, dict):
                root[CONFIG_ENABLED_FEATURES_KEY] = _filter_enabled_features(
                    enabled_features
                )

            device_feature_matrix = root_section.get(CONFIG_DEVICE_FEATURE_MATRIX_KEY)
            if isinstance(device_feature_matrix, dict):
                root[CONFIG_DEVICE_FEATURE_MATRIX_KEY] = deepcopy(device_feature_matrix)

        features = root_section.get("features")
        if isinstance(features, dict):
            for feature_id, section in features.items():
                if feature_id == CONFIG_FANS_KEY:
                    continue
                if isinstance(root, dict) and feature_id in (
                    CONFIG_ENABLED_FEATURES_KEY,
                    CONFIG_DEVICE_FEATURE_MATRIX_KEY,
                ):
                    if feature_id == CONFIG_ENABLED_FEATURES_KEY and isinstance(
                        section, dict
                    ):
                        root[CONFIG_ENABLED_FEATURES_KEY] = deepcopy(section)
                    if feature_id == CONFIG_DEVICE_FEATURE_MATRIX_KEY and isinstance(
                        section, dict
                    ):
                        root[CONFIG_DEVICE_FEATURE_MATRIX_KEY] = deepcopy(section)
                    continue
                if not isinstance(section, dict):
                    continue
                migrated_section = migrate_feature_section(feature_id, section)
                existing_section = get_feature_section(canonical, feature_id)
                if feature_id == "humidity_control" and existing_section:
                    merged_section = deepcopy(migrated_section)
                    for device_key, device_section in existing_section.items():
                        if isinstance(device_section, dict) and isinstance(
                            merged_section.get(device_key), dict
                        ):
                            merged_device_section = deepcopy(merged_section[device_key])
                            merged_device_section.update(deepcopy(device_section))
                            merged_section[device_key] = merged_device_section
                        else:
                            merged_section[device_key] = deepcopy(device_section)

                    set_feature_section(canonical, feature_id, merged_section)
                else:
                    set_feature_section(canonical, feature_id, migrated_section)

    return canonical


def migrate_feature_section(feature_id: str, section: dict[str, Any]) -> dict[str, Any]:
    if feature_id == FEATURE_SENSOR_CONTROL:
        return migrate_sensor_control_section(section)
    if feature_id == FEATURE_REMOTE_BINDING:
        return migrate_remote_binding_section(section)
    if feature_id == FEATURE_ZONES:
        return migrate_zones_section(section)
    return deepcopy(section)


def migrate_sensor_control_section(section: dict[str, Any]) -> dict[str, Any]:
    devices = section.get(CONFIG_DEVICES_KEY)
    if isinstance(devices, dict):
        migrated_devices: dict[str, Any] = {}
        for device_id, device_section in devices.items():
            if not isinstance(device_section, dict):
                continue
            migrated_devices[normalize_device_id(device_id)] = deepcopy(device_section)
        return {CONFIG_DEVICES_KEY: migrated_devices}

    legacy_devices: dict[str, dict[str, Any]] = {}
    for config_key in SENSOR_CONTROL_SECTION_KEYS:
        config_group = section.get(config_key)
        if not isinstance(config_group, dict):
            continue
        for device_id, value in config_group.items():
            normalized_device_id = normalize_device_id(device_id)
            device_section = legacy_devices.setdefault(normalized_device_id, {})
            device_section[config_key] = deepcopy(value)

    return {CONFIG_DEVICES_KEY: legacy_devices}


def migrate_remote_binding_section(section: dict[str, Any]) -> dict[str, Any]:
    migrated_fans: dict[str, dict[str, Any]] = {}
    fan_groups = section.get(CONFIG_FANS_KEY)
    if not isinstance(fan_groups, dict):
        fan_groups = section.get("fans")

    if isinstance(fan_groups, dict):
        for fan_id, fan_section in fan_groups.items():
            if not isinstance(fan_section, dict):
                continue
            migrated_fans[normalize_device_id(fan_id)] = (
                _migrate_remote_binding_fan_section(fan_section)
            )
        return {CONFIG_FANS_KEY: migrated_fans}

    bindings = section.get(REMOTE_BINDING_BINDINGS_KEY)
    if not isinstance(bindings, list):
        return {CONFIG_FANS_KEY: migrated_fans}

    for binding in bindings:
        if not isinstance(binding, dict):
            continue
        fan_id = binding.get("fan_id")
        rem_id = binding.get(REMOTE_BINDING_REM_ID_KEY) or binding.get(
            REMOTE_BINDING_REMOTE_ID_KEY
        )
        if not isinstance(fan_id, str) or not isinstance(rem_id, str):
            continue

        normalized_fan_id = normalize_device_id(fan_id)
        fan_section = migrated_fans.setdefault(normalized_fan_id, {"REMs": []})
        rem_section = deepcopy(binding)
        rem_section.pop("fan_id", None)
        rem_section.pop(REMOTE_BINDING_REMOTE_ID_KEY, None)
        rem_section[REMOTE_BINDING_REM_ID_KEY] = normalize_device_id(rem_id)
        fan_section.setdefault("REMs", []).append(rem_section)

    return {CONFIG_FANS_KEY: migrated_fans}


def _migrate_remote_binding_fan_section(fan_section: dict[str, Any]) -> dict[str, Any]:
    rems = fan_section.get("REMs")
    if not isinstance(rems, list):
        rems = fan_section.get("rems")

    migrated_rems: list[dict[str, Any]] = []
    if isinstance(rems, list):
        for rem in rems:
            if not isinstance(rem, dict):
                continue
            rem_section = deepcopy(rem)
            remote_id = rem_section.pop(REMOTE_BINDING_REMOTE_ID_KEY, None)
            if REMOTE_BINDING_REM_ID_KEY not in rem_section and isinstance(
                remote_id, str
            ):
                rem_section[REMOTE_BINDING_REM_ID_KEY] = normalize_device_id(remote_id)
            rem_id = rem_section.get(REMOTE_BINDING_REM_ID_KEY)
            if isinstance(rem_id, str):
                rem_section[REMOTE_BINDING_REM_ID_KEY] = normalize_device_id(rem_id)
            migrated_rems.append(rem_section)

    migrated_section = deepcopy(fan_section)
    migrated_section.pop("rems", None)
    migrated_section["REMs"] = migrated_rems
    return migrated_section


def migrate_zones_section(section: dict[str, Any]) -> dict[str, Any]:
    fan_groups = section.get(CONFIG_FANS_KEY)
    if not isinstance(fan_groups, dict):
        fan_groups = section.get("fans")

    if not isinstance(fan_groups, dict):
        legacy_zones = section.get("zones")
        if not isinstance(legacy_zones, list):
            return {CONFIG_FANS_KEY: {}}

        migrated_fans: dict[str, Any] = {}
        fallback_fan_id = section.get("fan_id")
        for zone in legacy_zones:
            if not isinstance(zone, dict):
                continue
            fan_id = zone.get("fan_id") or fallback_fan_id
            if not isinstance(fan_id, str) or not fan_id.strip():
                continue
            normalized_fan_id = normalize_device_id(fan_id)
            migrated_fans.setdefault(normalized_fan_id, []).append(deepcopy(zone))

        return {CONFIG_FANS_KEY: migrated_fans}

    migrated_fans = {}
    for fan_id, zones in fan_groups.items():
        if not isinstance(zones, list):
            continue
        migrated_fans[normalize_device_id(fan_id)] = deepcopy(zones)

    return {CONFIG_FANS_KEY: migrated_fans}


# Indoor spike detection config historically lived in sensor_control under
# ``sources.indoor_humidity.spike_*``.  It is detection tuning for the
# humidity_control decision logic, so it now lives in the humidity_control
# feature section (per device, alongside the overrun settings).  The move is
# one-way: the old location is emptied by the startup migration, and the
# sensor_control resolver keeps reading it as a deprecated fallback during
# the transition (issue 365).
INDOOR_SPIKE_KEYS = (
    "spike_enabled",
    "spike_rise_percent",
    "spike_window_minutes",
    "spike_ignore_outdoor",
)


def migrate_indoor_spike_to_humidity_control(
    options: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Move indoor spike config from sensor_control to humidity_control.

    Scans both sensor_control stores (the legacy loose section and the
    canonical ``ramses_extras.features`` section) for ``spike_*`` keys in
    ``sources.indoor_humidity``, moves them into the humidity_control
    sections (both stores, same dual-write pattern the config flow uses),
    and removes them from the old location.  Existing keys in the new
    location win — the move never overwrites explicit new-style config.

    :param options: Config entry options (not mutated)
    :return: Tuple of (new options, whether anything changed)
    """
    new_options = deepcopy(options)
    changed = False
    moved: dict[str, dict[str, Any]] = {}

    def _extract(indoor_humidity: Any, device_key: str) -> None:
        nonlocal changed
        if not isinstance(indoor_humidity, dict):
            return
        collected = {
            key: indoor_humidity.pop(key)
            for key in INDOOR_SPIKE_KEYS
            if key in indoor_humidity
        }
        if collected:
            moved.setdefault(normalize_device_id(device_key), {}).update(collected)
            changed = True

    # Legacy loose store: options["sensor_control"]["sources"][device_key]
    # ["indoor_humidity"] — grouped by section key rather than by device.
    legacy_sc = new_options.get(FEATURE_SENSOR_CONTROL)
    if isinstance(legacy_sc, dict):
        sources = legacy_sc.get("sources")
        if isinstance(sources, dict):
            for device_key, source_cfg in sources.items():
                if isinstance(source_cfg, dict):
                    _extract(source_cfg.get("indoor_humidity"), str(device_key))

    # Canonical store: ramses_extras.features.sensor_control.devices[device]
    # .sources.indoor_humidity
    root = new_options.get(CONFIG_ROOT_KEY)
    root = root if isinstance(root, dict) else {}
    features = root.get(CONFIG_FEATURES_KEY)
    features = features if isinstance(features, dict) else {}
    canonical_sc = features.get(FEATURE_SENSOR_CONTROL)
    if isinstance(canonical_sc, dict):
        devices = canonical_sc.get(CONFIG_DEVICES_KEY)
        if isinstance(devices, dict):
            for device_key, device_cfg in devices.items():
                if not isinstance(device_cfg, dict):
                    continue
                dev_sources = device_cfg.get("sources")
                if isinstance(dev_sources, dict):
                    _extract(dev_sources.get("indoor_humidity"), str(device_key))

    if not moved:
        return new_options, changed

    # Write into both humidity_control stores without overwriting keys that
    # are already set there explicitly.
    def _write_humidity_section(section: Any) -> None:
        if not isinstance(section, dict):
            return
        for device_id, spike in moved.items():
            device_key = device_id.replace(":", "_")
            device_cfg = section.setdefault(device_key, {})
            if not isinstance(device_cfg, dict):
                continue
            for key, value in spike.items():
                device_cfg.setdefault(key, deepcopy(value))

    legacy_hum = new_options.get("humidity_control")
    if isinstance(legacy_hum, dict):
        _write_humidity_section(legacy_hum)
    else:
        new_options["humidity_control"] = {}
        _write_humidity_section(new_options["humidity_control"])

    # Write the (possibly newly created) root back — it may not have
    # existed in the input options at all.
    new_options[CONFIG_ROOT_KEY] = root
    canonical_features = root.setdefault(CONFIG_FEATURES_KEY, {})
    if isinstance(canonical_features, dict):
        canonical_hum = canonical_features.setdefault("humidity_control", {})
        _write_humidity_section(canonical_hum)

    return new_options, changed


# Settings keys that move from the global feature section into per-device
# subsections (issue: per-fan co2/temp configuration).  Anything else at the
# section top level that matches a device-key shape is left alone.
CO2_CONTROL_SETTING_KEYS = (
    "high_threshold",
    "default_threshold",
    "activation_hysteresis",
    "deactivation_hysteresis",
    "priority_over_humidity",
)

TEMP_CONTROL_SETTING_KEYS = (
    "comfort_delta_activate",
    "comfort_delta_deactivate",
    "cooling_delta_activate",
    "cooling_delta_deactivate",
    "min_outdoor_temp",
    "min_bypass_mode_interval_seconds",
    "default_desired_speed",
    "dewpoint_guard_enabled",
    "dewpoint_margin_c",
    "supply_cooler_delta_activate",
    "supply_cooler_delta_deactivate",
    "min_supply_temp",
)


def _matrix_fan_device_keys(options: dict[str, Any]) -> list[str]:
    """Collect fan device keys (underscored) known to the config entry.

    Fans are ventilation units — ramses device type ``32``.  The
    device-feature matrix is the only device knowledge available in
    options at migration time; devices already present as per-device
    subsections are included as well by the caller.
    """
    matrix = options.get("device_feature_matrix")
    if not isinstance(matrix, dict):
        return []
    return sorted(
        str(dev).replace(":", "_")
        for dev in matrix
        if str(dev).startswith(("32:", "32_"))
    )


def migrate_feature_settings_to_per_device(
    options: dict[str, Any],
    feature_id: str,
    setting_keys: tuple[str, ...],
) -> tuple[dict[str, Any], bool]:
    """Move global feature settings into per-device subsections.

    For every known fan (device-feature matrix entries of type ``32`` plus
    devices already having a per-device subsection), copies the global
    settings values into ``section[device_key]`` unless that device already
    has the key set explicitly.  Global keys are removed afterwards.

    Both stores (legacy loose section and canonical
    ``ramses_extras.features`` section) are migrated; per-device values are
    written to both stores regardless of which store the globals were in.

    :param options: Config entry options (not mutated)
    :param feature_id: Feature identifier (e.g. ``"co2_control"``)
    :param setting_keys: Setting keys to move
    :return: Tuple of (new options, whether anything changed)
    """
    new_options = deepcopy(options)
    changed = False

    root = new_options.get(CONFIG_ROOT_KEY)
    root = root if isinstance(root, dict) else {}
    features = root.get(CONFIG_FEATURES_KEY)
    features = features if isinstance(features, dict) else {}

    legacy_section = new_options.get(feature_id)
    legacy_section = legacy_section if isinstance(legacy_section, dict) else {}
    canonical_section = features.get(feature_id)
    canonical_section = canonical_section if isinstance(canonical_section, dict) else {}

    def _global_settings(section: dict[str, Any]) -> dict[str, Any]:
        return {k: section[k] for k in setting_keys if k in section}

    # Merge globals from both stores — canonical wins on conflict (it is
    # the newer write target).
    globals_merged = _global_settings(legacy_section)
    globals_merged.update(_global_settings(canonical_section))
    if not globals_merged:
        return new_options, False

    # Target devices: matrix fans plus devices already having a subsection.
    device_keys = set(_matrix_fan_device_keys(new_options))
    for section in (legacy_section, canonical_section):
        for key, value in section.items():
            if isinstance(value, dict) and key not in setting_keys:
                device_keys.add(str(key).replace(":", "_"))

    if not device_keys:
        return new_options, False

    def _apply(section: dict[str, Any]) -> None:
        nonlocal changed
        for device_key in sorted(device_keys):
            device_cfg = section.setdefault(device_key, {})
            if not isinstance(device_cfg, dict):
                continue
            for key, value in globals_merged.items():
                if key not in device_cfg:
                    device_cfg[key] = deepcopy(value)
                    changed = True
        for key in setting_keys:
            if key in section:
                section.pop(key)
                changed = True

    if legacy_section:
        _apply(legacy_section)
    else:
        new_options[feature_id] = {}
        _apply(new_options[feature_id])

    if canonical_section:
        _apply(canonical_section)
    else:
        canonical_features = root.setdefault(CONFIG_FEATURES_KEY, {})
        if isinstance(canonical_features, dict):
            canonical_features[feature_id] = {}
            _apply(canonical_features[feature_id])
            new_options[CONFIG_ROOT_KEY] = root

    return new_options, changed


def migrate_co2_temp_settings_to_per_device(
    options: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Migrate global co2_control/temp_control settings to per-fan sections.

    :param options: Config entry options (not mutated)
    :return: Tuple of (new options, whether anything changed)
    """
    new_options, changed_co2 = migrate_feature_settings_to_per_device(
        options, "co2_control", CO2_CONTROL_SETTING_KEYS
    )
    new_options, changed_temp = migrate_feature_settings_to_per_device(
        new_options, "temp_control", TEMP_CONTROL_SETTING_KEYS
    )
    return new_options, changed_co2 or changed_temp


def get_per_device_settings(
    merged_config: dict[str, Any], feature_id: str, device_id: str
) -> dict[str, Any]:
    """Resolve per-device feature settings with fallback layering.

    Layers (later overrides earlier): feature defaults are the caller's
    concern; here we return per-device subsection values merged over any
    leftover global section keys (pre-migration yaml/configs).  Most callers
    should apply their own defaults on top of an empty result.

    :param merged_config: Merged config entry data+options
    :param feature_id: Feature identifier
    :param device_id: Device identifier (colon or underscore format)
    :return: Settings dict for the device (may be empty)
    """
    section: Any = get_migrated_feature_section(merged_config, feature_id)
    if not isinstance(section, dict):
        return {}
    device_key = str(device_id).replace(":", "_")
    device_cfg = section.get(device_key)
    if isinstance(device_cfg, dict):
        return dict(device_cfg)
    # Fallback: global keys remaining at section top level (pre-migration
    # or yaml-sourced configs).
    return {k: v for k, v in section.items() if not isinstance(v, dict)}


def get_migrated_feature_section(
    raw_config: dict[str, Any], feature_id: str
) -> dict[str, Any]:
    canonical = migrate_to_canonical_config(raw_config)
    return get_feature_section(canonical, feature_id)


__all__ = [
    "INDOOR_SPIKE_KEYS",
    "get_migrated_feature_section",
    "migrate_indoor_spike_to_humidity_control",
    "migrate_feature_section",
    "migrate_remote_binding_section",
    "migrate_sensor_control_section",
    "migrate_to_canonical_config",
    "migrate_zones_section",
]
