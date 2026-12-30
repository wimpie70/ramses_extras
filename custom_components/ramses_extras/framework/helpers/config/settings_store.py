# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""All settings of Ramses Extras at once, to show and to save.

The features describe their settings themselves (see ``settings.py``). They are
all in the options of one config entry, so what is changed is saved in one go:
which features are on, and their options.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from ....config_flow import async_save_features
from ....const import ALWAYS_ON_FEATURES, AVAILABLE_FEATURES, FEATURE_PARTS
from .settings import Contribution, Section, Setting, async_contributions, grouped_steps


class SettingsRefusedError(Exception):
    """What was sent is not saved.

    :ivar errors: Why, by the key of a setting or the id of a feature.
    """

    def __init__(self, errors: dict[str, str]) -> None:
        """Keep the reasons."""
        super().__init__(", ".join(f"{key}: {why}" for key, why in errors.items()))
        self.errors = errors


def _described(contributions: Mapping[str, Contribution]) -> list[Section]:
    """Return the sections that describe their settings."""
    return [s for c in contributions.values() for s in c.sections if s.settings]


def _enabled(entry: ConfigEntry) -> Mapping[str, Any]:
    """Return which features are on."""
    return entry.data.get("enabled_features") or {}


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
            {"name": group.name, "steps": steps}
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
        "sections": {
            section.step_id: section.describe(hass, entry.options)
            for section in _described(contributions)
        },
    }


async def async_save(
    hass: HomeAssistant,
    entry: ConfigEntry,
    features: Mapping[str, bool],
    options: Mapping[str, Any],
    understood: Mapping[str, bool],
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
    :raises SettingsRefusedError: When something is not allowed.
    """
    before = _enabled(entry)
    sections = _described(await async_contributions(hass))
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
    if errors:
        raise SettingsRefusedError(errors)

    for section in sections:
        changed.update(section.follow(changed))

    if any(enabled[id_] != bool(before.get(id_)) for id_ in enabled):
        await async_save_features(hass, entry, enabled, changed)
    elif changed:
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, **changed}
        )


def _why(setting: Setting, err: probatio.Invalid) -> str:
    """Return why a value is not allowed, in the unit it is shown in."""
    if setting.kind is not int:
        return str(err)
    low, high = (f"{n / setting.factor:g}" for n in (setting.minimum, setting.maximum))
    return f"Between {low} and {high}{setting.unit and ' ' + setting.unit}."
