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
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.helpers.importlib import async_import_module

from ....const import ALWAYS_ON_FEATURES, AVAILABLE_FEATURES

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
