# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Settings, described once for all the places they are shown in.

A feature registers a ``Contribution`` as ``settings_contribution`` in its
``FEATURE_DEFINITION``: its sections, and the group each of them is in. Those of
Ramses Extras itself are of the ``default`` feature, registered in the same way.

A ``Section`` can describe its settings: what is allowed, the defaults, and what
they are for. Its step of the options flow makes its form from that, and so does
the settings page of the RAMSES RF UI. One that does not is a form of the options
flow, also on that page.

Everything is stored in the options of the config entry, by either way.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, Final

import probatio
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.helpers.importlib import async_import_module

from ....const import ALWAYS_ON_FEATURES, AVAILABLE_FEATURES
from .model import CONFIG_FEATURES_KEY, CONFIG_ROOT_KEY, legacy_device_key

type Value = bool | int | float | str
type Options = Mapping[str, Any]

_FEATURES: Final = f"{__name__.partition('.framework.')[0]}.features"


def device_setting_id(feature_id: str, device_id: str, key: str) -> str:
    """Return the id of a device setting in the page and in errors."""
    return f"device:{feature_id}:{device_id}:{key}"


@dataclass(frozen=True, kw_only=True)
class Setting:
    """One option: what it can be, and the words for it.

    What it is follows from its default: a switch, a number or a text, or one
    of its ``choices``. A default that is a callable gives a text.
    """

    key: str
    name: str
    # A callable when it depends on Home Assistant, or on another option.
    default: Value | Callable[[HomeAssistant, Options], str]
    help: str = ""
    choices: Mapping[str, str] = field(default_factory=dict)
    # What a text that is empty stands for.
    empty: str = ""
    # Of a number, as it is stored.
    minimum: float = 0
    maximum: float = 0
    # Shown as so many of this unit: 1500 is 1.5 s with a factor of 1000.
    # The step is in the unit that is shown, not necessarily as it is stored.
    unit: str = ""
    factor: int = 1
    step: float | None = None

    def default_of(self, hass: HomeAssistant, options: Options) -> Value:
        """Return what it is while nothing is stored."""
        if callable(self.default):
            return self.default(hass, options)
        return self.default

    @property
    def kind(self) -> type[Value]:
        """Return the type of what is stored."""
        return str if callable(self.default) else type(self.default)

    def value(self, hass: HomeAssistant, options: Options) -> Value:
        """Return what is stored, or the default when that is of no use."""
        stored: Any = options.get(self.key)
        if isinstance(stored, str):
            stored = stored.strip()
        # Not isinstance: a switch is no number. An empty text is as none.
        if self.kind is float and type(stored) is int:
            stored = float(stored)
        if type(stored) is not self.kind or stored == "":
            return self.default_of(hass, options)
        if self.choices and stored not in self.choices:
            return self.default_of(hass, options)
        value: Value = stored
        return value

    def accept(self, value: Any) -> Value:
        """Return a value to store.

        :raises probatio.Invalid: When it is not allowed.
        """
        accepted: Value = probatio.Schema(self.validator())(value)
        return accepted.strip() if isinstance(accepted, str) else accepted

    def validator(self) -> Any:
        """Return what checks a value: also what a form shows for it."""
        if self.choices:
            return selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(value=value, label=label)
                        for value, label in self.choices.items()
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            )
        if self.kind is int:
            return probatio.All(int, probatio.Range(min=self.minimum, max=self.maximum))
        if self.kind is float:
            return probatio.All(
                probatio.Coerce(float),
                probatio.Range(min=self.minimum, max=self.maximum),
            )
        return self.kind

    def describe(self, hass: HomeAssistant, options: Options) -> dict[str, Any]:
        """Return all of it, for the page."""
        about: dict[str, Any] = {
            "key": self.key,
            "name": self.name,
            "help": self.help,
            "default": self.default_of(hass, options),
            "value": self.value(hass, options),
        }
        if self.choices:
            return {**about, "choices": list(self.choices.items())}
        if self.kind is bool:
            return about
        if self.kind in (int, float):
            number = {
                **about,
                "minimum": self.minimum,
                "maximum": self.maximum,
                "unit": self.unit,
                "factor": self.factor,
            }
            if self.kind is float:
                number["integer"] = False
            if self.step is not None:
                number["step"] = self.step
            return number
        return {**about, "empty": self.empty}


@dataclass(frozen=True, kw_only=True)
class Group:
    """Settings of a section that are used less: on the page below the others."""

    name: str
    # What they are set to, in short: a key between braces is its value.
    summary: str
    keys: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Section:
    """The settings of a feature, or of Ramses Extras itself."""

    # The step of the options flow with the same settings.
    step_id: str
    # The id of the group it is in, of any feature, and its place there.
    group: str
    order: int
    # None: they are only in the options flow.
    settings: tuple[Setting, ...] = ()
    # Settings that every compatible device has its own value of. The key
    # "enabled" is the device/feature matrix; the others are config-entry
    # options below the feature/device they belong to.
    device_settings: tuple[Setting, ...] = ()
    # The page has these below the settings that are in none, and closed.
    groups: tuple[Group, ...] = ()
    # Other options that follow from what is changed.
    follow: Callable[[Options], Options] = lambda changed: {}

    def fields(self, hass: HomeAssistant, options: Options) -> dict[Any, Any]:
        """Return the fields of the form, with what is stored."""
        return {
            probatio.Optional(
                setting.key, default=setting.value(hass, options)
            ): setting.validator()
            for setting in self.settings
        }

    def describe(self, hass: HomeAssistant, options: Options) -> dict[str, Any]:
        """Return all of it, for the page."""
        return {
            "settings": [s.describe(hass, options) for s in self.settings],
            "groups": [asdict(group) for group in self.groups],
        }


@dataclass(frozen=True, kw_only=True)
class SectionGroup:
    """What sections are shown together, of one feature or of more."""

    id: str
    name: str
    order: int


@dataclass(frozen=True, kw_only=True)
class Contribution:
    """What a feature has in the settings."""

    sections: tuple[Section, ...]
    # The groups that are its own; its sections can also be in those of others.
    groups: tuple[SectionGroup, ...] = ()


# ---------------------------------------------------------------------------
# Fallback options-flow forms of device settings
#
# The per-device steps of the options flow predate the described settings.
# They are still the fallback write path, so their forms are built from the
# same ``device_settings`` here: what they validate, their defaults and what
# is stored can then not drift from what the settings page of the panel does.
# ---------------------------------------------------------------------------


def form_field(setting: Setting) -> Any:
    """Return what a form of the options flow shows for one setting.

    A number is a number box of its range and unit, which validates it too;
    the rest is what the described validation uses.

    :param setting: The described setting.
    :type setting: Setting
    :returns: The validator of its field in the form.
    :rtype: Any
    """
    if setting.kind in (int, float) and not setting.choices:
        config = selector.NumberSelectorConfig(
            min=setting.minimum,
            max=setting.maximum,
            mode=selector.NumberSelectorMode.BOX,
        )
        if setting.step is not None:
            config["step"] = setting.step
        if setting.unit:
            config["unit_of_measurement"] = setting.unit
        return selector.NumberSelector(config)
    return setting.validator()


def device_form_fields(
    section: Section, values: Options, enabled: bool
) -> dict[Any, Any]:
    """Return the fields of a fallback per-device form of the section.

    The matrix toggle "enabled" is first; the others are the device settings
    in the order they are described, with the values of the device.

    :param section: The section its device settings are of.
    :type section: Section
    :param values: What to fill in, by key: see ``device_form_defaults``.
    :type values: Options
    :param enabled: Whether the device is on for the feature.
    :type enabled: bool
    :returns: The schema fields of the form.
    :rtype: dict[Any, Any]
    """
    fields: dict[Any, Any] = {probatio.Required("enabled", default=enabled): bool}
    for setting in section.device_settings:
        if setting.key == "enabled":
            continue
        fields[probatio.Required(setting.key, default=values.get(setting.key))] = (
            form_field(setting)
        )
    return fields


def device_form_defaults(
    section: Section,
    stored: Options,
    fallback: Options | None = None,
) -> dict[str, Value]:
    """Return what to fill in for one device, of the described kind.

    A stored value wins, then one of the optional fallback mapping (what a
    deprecated location still has), then what the setting is by default.

    :param section: The section its device settings are of.
    :type section: Section
    :param stored: What is stored for the device, by key.
    :type stored: Options
    :param fallback: What a deprecated location has, by key.
    :type fallback: Options | None
    :returns: The values of the form, by key.
    :rtype: dict[str, Value]
    """
    values: dict[str, Value] = {}
    for setting in section.device_settings:
        if setting.key == "enabled" or callable(setting.default):
            continue
        if setting.key in stored:
            raw = stored[setting.key]
        elif fallback is not None and setting.key in fallback:
            raw = fallback[setting.key]
        else:
            raw = setting.default
        try:
            values[setting.key] = setting.kind(raw)
        except TypeError, ValueError:
            values[setting.key] = setting.default
    return values


def device_form_values(section: Section, user_input: Options) -> dict[str, Value]:
    """Return what a fallback per-device form sent, to store for the device.

    ``enabled`` is the matrix, not a stored option, so it is not in here.
    Numbers of an integer setting are integers again: a number box gives a
    float.

    :param section: The section its device settings are of.
    :type section: Section
    :param user_input: What the form sent, already validated by its schema.
    :type user_input: Options
    :returns: The settings to store, by key.
    :rtype: dict[str, Value]
    """
    values: dict[str, Value] = {}
    for setting in section.device_settings:
        if setting.key == "enabled" or setting.key not in user_input:
            continue
        raw = user_input[setting.key]
        if raw is None:
            continue
        values[setting.key] = setting.kind(raw)
    return values


def write_device_settings(
    options: dict[str, Any], feature_id: str, device_id: str, values: Options
) -> None:
    """Write device settings to both stores of one options mapping.

    The legacy flat feature section and the canonical nested one both have
    them, so the readers of either stay in step while the migration of the
    stores is transitional.

    :param options: The config-entry options to change, changed in place.
    :type options: dict[str, Any]
    :param feature_id: The feature the settings are of.
    :type feature_id: str
    :param device_id: The device the settings are of.
    :type device_id: str
    :param values: What to store, by key.
    :type values: Options
    """
    device_key = legacy_device_key(device_id)

    legacy_section = options.get(feature_id)
    legacy_section = dict(legacy_section) if isinstance(legacy_section, Mapping) else {}
    legacy_device = legacy_section.get(device_key)
    legacy_device = dict(legacy_device) if isinstance(legacy_device, Mapping) else {}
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


def persist_device_settings(
    hass: HomeAssistant,
    entry: ConfigEntry,
    feature_id: str,
    device_id: str,
    values: Options,
) -> None:
    """Store device settings of a fallback form in the config entry.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :param entry: The config entry of Ramses Extras.
    :type entry: ConfigEntry
    :param feature_id: The feature the settings are of.
    :type feature_id: str
    :param device_id: The device the settings are of.
    :type device_id: str
    :param values: What to store, by key: see ``device_form_values``.
    :type values: Options
    """
    options = dict(entry.options)
    write_device_settings(options, feature_id, device_id, values)
    hass.config_entries.async_update_entry(entry, options=options)


async def async_contributions(hass: HomeAssistant) -> dict[str, Contribution]:
    """Return what the features have in the settings, also those that are off."""
    contributions = {}
    for feature_id in AVAILABLE_FEATURES:
        const = await async_import_module(hass, f"{_FEATURES}.{feature_id}.const")
        if found := const.FEATURE_DEFINITION.get("settings_contribution"):
            contributions[feature_id] = found
    return contributions


def grouped_steps(
    enabled: Mapping[str, Any], contributions: Mapping[str, Contribution]
) -> list[tuple[SectionGroup, list[str]]]:
    """Return the steps of the options flow that can be picked, by group.

    :param enabled: Which features are on.
    :type enabled: Mapping[str, Any]
    :param contributions: What the features have in the settings.
    :type contributions: Mapping[str, Contribution]
    :returns: The groups that are not empty, each with the ids of its steps, all
        in the order to show them.
    :rtype: list[tuple[SectionGroup, list[str]]]
    """
    sections = sorted(
        (
            section
            for feature_id, contribution in contributions.items()
            if enabled.get(feature_id) or feature_id in ALWAYS_ON_FEATURES
            for section in contribution.sections
        ),
        key=lambda section: section.order,
    )
    # Also of a feature that is off: others can be in its group.
    groups = sorted(
        (group for c in contributions.values() for group in c.groups),
        key=lambda group: group.order,
    )
    by_group = (
        (group, [s.step_id for s in sections if s.group == group.id])
        for group in groups
    )
    return [(group, steps) for group, steps in by_group if steps]
