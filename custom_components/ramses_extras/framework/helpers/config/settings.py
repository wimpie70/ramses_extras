# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Settings, described once for all the places they are shown in.

A feature with a ``settings.py`` that has a ``SECTION`` describes its settings
there: what is allowed, the defaults, and the sentences to show them in. Its
step of the options flow makes its form from it, and so does the settings page
of the RAMSES RF UI. A feature without one is set in the options flow, also on
that page.

Everything is stored in the options of the config entry, by either way.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

import probatio
from homeassistant.core import HomeAssistant
from homeassistant.helpers import selector
from homeassistant.helpers.importlib import async_import_module

from ....const import AVAILABLE_FEATURES, FEATURE_ID_HEATING_CONTROL

type Value = bool | int | str
type Options = Mapping[str, Any]

# The features with options and no devices to pick for them.
_WITH_OPTIONS: Final = ("ramses_debugger", FEATURE_ID_HEATING_CONTROL)

_FEATURES: Final = f"{__name__.partition('.framework.')[0]}.features"


@dataclass(frozen=True, kw_only=True)
class Setting:
    """One option: what it can be, and the words for it.

    What it is follows from its default: a switch, a number or a text, or one
    of its ``choices``. A default that is a callable gives a text.
    """

    key: str
    # In the list of what is changed, where the sentence is not there.
    name: str
    # A callable when it depends on Home Assistant, or on another option.
    default: Value | Callable[[HomeAssistant, Options], str]
    help: str = ""
    # In the sentence: a switch that is on and off, and the choices.
    words: tuple[str, str] = ("on", "off")
    choices: Mapping[str, str] = field(default_factory=dict)
    # In the sentence: a text that is empty.
    empty: str = ""
    # Of a number, as it is stored.
    minimum: int = 0
    maximum: int = 0
    # Those to pick from without typing one.
    common: tuple[int, ...] = ()
    # Shown as so many of this unit: 1500 is 1.5 s with a factor of 1000.
    unit: str = ""
    factor: int = 1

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
            return {**about, "words": self.words}
        if self.kind is int:
            return {
                **about,
                "minimum": self.minimum,
                "maximum": self.maximum,
                "common": self.common,
                "unit": self.unit,
                "factor": self.factor,
            }
        return {**about, "empty": self.empty}


@dataclass(frozen=True, kw_only=True)
class Section:
    """The settings of a feature, or of Ramses Extras itself."""

    # The step of the options flow with the same settings.
    step_id: str
    settings: tuple[Setting, ...]
    # With the key of a setting between braces where its value goes.
    sentences: tuple[str, ...]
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
            "sentences": self.sentences,
            "settings": [s.describe(hass, options) for s in self.settings],
        }


def menu_steps(enabled: Mapping[str, Any]) -> list[str]:
    """Return the steps of the options flow that can be picked, in order.

    :param enabled: Which features are on.
    :type enabled: Mapping[str, Any]
    :returns: The ids of the steps: the general ones, then of the features
        that are on and have something to set.
    :rtype: list[str]
    """
    return [
        "features",
        "advanced_settings",
        *(
            f"feature_{feature_id}"
            for feature_id, feature in AVAILABLE_FEATURES.items()
            if enabled.get(feature_id)
            and (feature_id in _WITH_OPTIONS or feature.get("has_device_config"))
        ),
    ]


async def async_section(hass: HomeAssistant, feature_id: str) -> Section | None:
    """Return how a feature describes its settings, or None when it does not."""
    name = f"{_FEATURES}.{feature_id}.settings"
    try:
        module = await async_import_module(hass, name)
    except ModuleNotFoundError as err:
        # Not when something else is missing: that is an error in the feature.
        if err.name != name:
            raise
        return None
    section: Section = module.SECTION
    return section
