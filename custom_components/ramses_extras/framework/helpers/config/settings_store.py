# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""All settings of Ramses Extras at once, to show and to save.

The features describe their settings themselves (see ``settings.py``). What is
changed is validated first and saved in one go: which features are on, their
options, and device-scoped options or device/feature-matrix state.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

import probatio
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from ....config_flow import async_save_features
from ....const import (
    ALWAYS_ON_FEATURES,
    AVAILABLE_FEATURES,
    DOMAIN,
    FEATURE_PARTS,
)
from ..config_entry_reload import async_request_config_entry_reload
from ..device.filter import DeviceFilter
from .migration import get_per_device_settings
from .model import (
    CONFIG_FEATURES_KEY,
    CONFIG_ROOT_KEY,
    legacy_device_key,
    normalize_device_id,
)
from .settings import (
    Contribution,
    Section,
    Setting,
    async_contributions,
    device_setting_id,
    grouped_steps,
)

_LOGGER = logging.getLogger(__name__)


class SettingsRefusedError(Exception):
    """What was sent is not saved.

    :ivar errors: Why, by the key of a setting or the id of a feature.
    """

    def __init__(self, errors: dict[str, str]) -> None:
        """Keep the reasons."""
        super().__init__(", ".join(f"{key}: {why}" for key, why in errors.items()))
        self.errors = errors


def _described(
    contributions: Mapping[str, Contribution],
) -> list[tuple[str, Section]]:
    """Return the sections that describe settings, with their feature."""
    return [
        (feature_id, section)
        for feature_id, contribution in contributions.items()
        for section in contribution.sections
        if section.settings or section.device_settings
    ]


def _enabled(entry: ConfigEntry) -> Mapping[str, Any]:
    """Return which features are on."""
    return entry.data.get("enabled_features") or {}


def _extract_device_id(device: Any) -> str | None:
    """Return the normalized id of a device object or id string."""
    if isinstance(device, str):
        return str(normalize_device_id(device))
    for attr in ("id", "device_id", "_id", "name"):
        value = getattr(device, attr, None)
        if value is not None:
            return str(normalize_device_id(str(value)))
    return None


def _device_name(device: Any, device_id: str) -> str:
    """Return a label for a device, or its id when that is all there is."""
    if isinstance(device, str):
        return device_id
    for attr in ("label", "name"):
        value = getattr(device, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return device_id


def _matrix(entry: ConfigEntry) -> dict[str, dict[str, bool]]:
    """Return the device/feature matrix, preferring the options copy."""
    raw = entry.options.get("device_feature_matrix") or entry.data.get(
        "device_feature_matrix"
    )
    if not isinstance(raw, Mapping):
        return {}
    matrix: dict[str, dict[str, bool]] = {}
    for device_id, features in raw.items():
        if not isinstance(features, Mapping):
            continue
        matrix[normalize_device_id(str(device_id))] = {
            str(feature_id): bool(enabled) for feature_id, enabled in features.items()
        }
    return matrix


def _merged(entry: ConfigEntry) -> dict[str, Any]:
    """Return data and options as the migration helpers expect them."""
    merged = dict(entry.data or {})
    merged.update(entry.options or {})
    return merged


def _section_devices(
    hass: HomeAssistant,
    entry: ConfigEntry,
    feature_id: str,
    section: Section,
) -> list[dict[str, Any]]:
    """Return the compatible devices and their values for a section."""
    feature = AVAILABLE_FEATURES.get(feature_id, {})
    devices = hass.data.get(DOMAIN, {}).get("devices") or []
    if not isinstance(devices, list):
        devices = list(devices)
    compatible = DeviceFilter.filter_devices_for_feature(feature, devices)
    matrix = _matrix(entry)
    merged = _merged(entry)

    described: list[dict[str, Any]] = []
    seen: set[str] = set()
    for device in compatible:
        device_id = _extract_device_id(device)
        if not device_id or device_id in seen:
            continue
        seen.add(device_id)
        stored = get_per_device_settings(merged, feature_id, device_id)
        values = {
            setting.key: setting.value(hass, stored)
            for setting in section.device_settings
            if setting.key != "enabled"
        }
        enabled = matrix.get(device_id, {}).get(feature_id, False)
        described.append(
            {
                "id": device_id,
                "name": _device_name(device, device_id),
                "enabled": enabled,
                "settings": {"enabled": enabled, **values},
            }
        )
    return described


def _describe_sections(
    hass: HomeAssistant,
    entry: ConfigEntry,
    contributions: Mapping[str, Contribution],
) -> dict[str, Any]:
    """Return the described sections, including device-scoped settings."""
    sections: dict[str, Any] = {}
    for feature_id, section in _described(contributions):
        described = section.describe(hass, entry.options)
        if section.device_settings:
            devices = _section_devices(hass, entry, feature_id, section)
            if devices:
                described["device_settings"] = [
                    setting.describe(hass, entry.options)
                    for setting in section.device_settings
                ]
                described["devices"] = devices
            elif not section.settings:
                continue
        sections[section.step_id] = described
    return sections


async def async_describe(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Return the settings as they are now.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param entry: The config entry of Ramses Extras.
    :type entry: ConfigEntry
    :returns: ``groups``, the steps to pick from; ``features``, those to turn
        on and off; and ``sections``, what is described of the steps, also of
        the features that are off. A step that is not in there is one of the
        options flow only.
    :rtype: dict[str, Any]
    """
    enabled = _enabled(entry)
    contributions = await async_contributions(hass)
    return {
        "groups": [
            {"id": group.id, "name": group.name, "steps": steps}
            for group, steps in grouped_steps(enabled, contributions)
        ],
        "features": [
            {
                "id": feature_id,
                "name": feature["name"],
                "description": feature["description"],
                "on": bool(enabled.get(feature_id)),
                "parts": list(FEATURE_PARTS.get(feature_id, ())),
                "warning": feature.get("warning"),
            }
            for feature_id, feature in AVAILABLE_FEATURES.items()
            if feature_id not in ALWAYS_ON_FEATURES
        ],
        "sections": _describe_sections(hass, entry, contributions),
    }


def _apply_device_options(
    options: dict[str, Any],
    writes: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> None:
    """Apply validated device settings to a copy of the entry options."""
    for feature_id, devices in writes.items():
        for device_id, values in devices.items():
            if not values:
                continue
            device_key = legacy_device_key(device_id)

            legacy_section = options.get(feature_id)
            legacy_section = (
                dict(legacy_section) if isinstance(legacy_section, Mapping) else {}
            )
            legacy_device = legacy_section.get(device_key)
            legacy_device = (
                dict(legacy_device) if isinstance(legacy_device, Mapping) else {}
            )
            legacy_device.update(values)
            legacy_section[device_key] = legacy_device
            options[feature_id] = legacy_section

            root = options.get(CONFIG_ROOT_KEY)
            root = dict(root) if isinstance(root, Mapping) else {}
            features = root.get(CONFIG_FEATURES_KEY)
            features = dict(features) if isinstance(features, Mapping) else {}
            canonical = features.get(feature_id)
            canonical = dict(canonical) if isinstance(canonical, Mapping) else {}
            canonical_device = canonical.get(device_key)
            canonical_device = (
                dict(canonical_device) if isinstance(canonical_device, Mapping) else {}
            )
            canonical_device.update(values)
            canonical[device_key] = canonical_device
            features[feature_id] = canonical
            root[CONFIG_FEATURES_KEY] = features
            options[CONFIG_ROOT_KEY] = root


def _apply_matrix(
    data: dict[str, Any],
    options: dict[str, Any],
    writes: Mapping[tuple[str, str], bool],
) -> bool:
    """Apply validated matrix changes; return whether the matrix changed."""
    if not writes:
        return False
    before = _matrix_from(options) or _matrix_from(data)
    matrix = deepcopy(before)
    for (feature_id, device_id), enabled in writes.items():
        features = matrix.setdefault(device_id, {})
        if enabled:
            features[feature_id] = True
        else:
            features.pop(feature_id, None)
        if not features:
            matrix.pop(device_id, None)
    if matrix == before:
        return False
    data["device_feature_matrix"] = deepcopy(matrix)
    options["device_feature_matrix"] = deepcopy(matrix)
    return True


async def _remove_disabled_matrix_entities(
    hass: HomeAssistant,
    removals: Mapping[str, list[str]],
) -> None:
    """Remove entities of feature/device combinations that were turned off.

    Platform setup creates entities after the reload. Removed combinations need
    the opposite explicit cleanup, as the matrix confirmation step of the
    options flow does; otherwise their registry entities stay behind as
    unavailable.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param removals: Device ids by feature id.
    :type removals: Mapping[str, list[str]]
    """
    if not removals:
        return
    from ..entity.simple_entity_manager import SimpleEntityManager

    manager = SimpleEntityManager(hass)
    for feature_id, device_ids in removals.items():
        try:
            await manager.remove_entities_for_feature(feature_id, device_ids)
        except Exception as err:  # cleanup must not undo the validated save
            _LOGGER.warning(
                "Failed to remove %s entities for %s: %s",
                feature_id,
                ", ".join(device_ids),
                err,
            )


def _matrix_from(config: Mapping[str, Any]) -> dict[str, dict[str, bool]]:
    """Return a normalized matrix from one config mapping."""
    raw = config.get("device_feature_matrix")
    if not isinstance(raw, Mapping):
        return {}
    return {
        normalize_device_id(str(device_id)): {
            str(feature_id): bool(enabled) for feature_id, enabled in features.items()
        }
        for device_id, features in raw.items()
        if isinstance(features, Mapping)
    }


async def async_save(
    hass: HomeAssistant,
    entry: ConfigEntry,
    features: Mapping[str, bool],
    options: Mapping[str, Any],
    understood: Mapping[str, bool],
    device_options: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
) -> None:
    """Save what is changed: all of it, or nothing.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param entry: The config entry of Ramses Extras.
    :type entry: ConfigEntry
    :param features: The features to turn on or off; the others stay.
    :type features: Mapping[str, bool]
    :param options: The settings to change, by key.
    :type options: Mapping[str, Any]
    :param understood: The features whose warning was read.
    :type understood: Mapping[str, bool]
    :param device_options: Device settings, by feature, device and key.
    :type device_options: Mapping[str, Mapping[str, Mapping[str, Any]]] | None
    :raises SettingsRefusedError: When something is not allowed.
    """
    before = _enabled(entry)
    described = _described(await async_contributions(hass))
    sections = [section for _, section in described]
    known = {setting.key: setting for s in sections for setting in s.settings}
    errors: dict[str, str] = {}

    for feature_id, on in features.items():
        feature = AVAILABLE_FEATURES.get(feature_id)
        if feature is None or feature_id in ALWAYS_ON_FEATURES:
            errors[feature_id] = "There is no such feature to turn on or off."
        elif feature.get("warning") and on and not before.get(feature_id):
            if not understood.get(feature_id):
                errors[feature_id] = "Read the warning first."
    enabled = {
        feature_id: feature_id in ALWAYS_ON_FEATURES
        or features.get(feature_id, bool(before.get(feature_id)))
        for feature_id in AVAILABLE_FEATURES
    }

    changed: dict[str, Any] = {}
    for key, value in options.items():
        if key not in known:
            errors[key] = "There is no such setting."
            continue
        try:
            changed[key] = known[key].accept(value)
        except probatio.Invalid as err:
            errors[key] = _why(known[key], err)

    device_sections = {
        feature_id: section
        for feature_id, section in described
        if section.device_settings
    }
    device_changes: dict[str, dict[str, dict[str, Any]]] = {}
    matrix_changes: dict[tuple[str, str], bool] = {}
    for feature_id, devices in (device_options or {}).items():
        section = device_sections.get(feature_id)
        for device_id, values in devices.items():
            normalized = normalize_device_id(str(device_id))
            if section is None or not isinstance(values, Mapping):
                errors[device_setting_id(feature_id, normalized, "enabled")] = (
                    "There is no such device setting."
                )
                continue
            compatible = {
                device["id"]
                for device in _section_devices(hass, entry, feature_id, section)
            }
            known_device = {setting.key: setting for setting in section.device_settings}
            for key, value in values.items():
                error_id = device_setting_id(feature_id, normalized, str(key))
                if normalized not in compatible:
                    errors[error_id] = "There is no such device for this feature."
                    continue
                if key not in known_device:
                    errors[error_id] = "There is no such device setting."
                    continue
                setting = known_device[key]
                try:
                    accepted = setting.accept(value)
                except probatio.Invalid as err:
                    errors[error_id] = _why(setting, err)
                    continue
                if key == "enabled":
                    matrix_changes[(feature_id, normalized)] = bool(accepted)
                else:
                    device_changes.setdefault(feature_id, {}).setdefault(
                        normalized, {}
                    )[key] = accepted

    if errors:
        raise SettingsRefusedError(errors)

    for section in sections:
        changed.update(section.follow(changed))

    new_data = dict(entry.data)
    new_options = dict(entry.options)
    new_options.update(changed)
    _apply_device_options(new_options, device_changes)
    matrix_before = _matrix_from(new_options) or _matrix_from(new_data)
    matrix_changed = _apply_matrix(new_data, new_options, matrix_changes)
    matrix_after = _matrix_from(new_options)
    removals: dict[str, list[str]] = {}
    for (feature_id, device_id), on in matrix_changes.items():
        was_on = matrix_before.get(device_id, {}).get(feature_id) is True
        is_on = matrix_after.get(device_id, {}).get(feature_id) is True
        if not on and was_on and not is_on:
            removals.setdefault(feature_id, []).append(device_id)
    if any(enabled[id_] != bool(before.get(id_)) for id_ in enabled):
        await async_save_features(
            hass,
            entry,
            enabled,
            changed,
            base_data=new_data,
            base_options=new_options,
        )
    elif changed or device_changes or matrix_changed:
        update: dict[str, Any] = {"options": new_options}
        if matrix_changed:
            update["data"] = new_data
        hass.config_entries.async_update_entry(entry, **update)
        if device_changes and not matrix_changed:
            async_request_config_entry_reload(hass, entry)

    await _remove_disabled_matrix_entities(hass, removals)


def _why(setting: Setting, err: probatio.Invalid) -> str:
    """Return why a value is not allowed, in the unit it is shown in."""
    if setting.kind not in (int, float):
        return str(err)
    low, high = (f"{n / setting.factor:g}" for n in (setting.minimum, setting.maximum))
    return f"Between {low} and {high}{setting.unit and ' ' + setting.unit}."
