"""Standalone EntityRegistry - no package dependencies with auto-import."""

import importlib
import logging
import re
import threading
import time
from typing import Any

_LOGGER = logging.getLogger(__name__)

_SETTINGS_ID = re.compile(r"^[a-z0-9_]+$")


class RamsesEntityRegistry:
    """Standalone entity registry for Ramses Extras features."""

    def __init__(self) -> None:
        self._sensor_configs: dict[str, dict[str, Any]] = {}
        self._switch_configs: dict[str, dict[str, Any]] = {}
        self._number_configs: dict[str, dict[str, Any]] = {}
        self._select_configs: dict[str, dict[str, Any]] = {}
        self._boolean_configs: dict[str, dict[str, Any]] = {}
        self._device_mappings: dict[str, dict[str, Any]] = {}
        self._card_configs: dict[str, dict[str, dict[str, Any]]] = {}
        self._websocket_commands: dict[str, dict[str, str]] = {}
        self._panel_contributions: dict[str, dict[str, str]] = {}
        self._ventilation_controls: dict[str, dict[str, Any]] = {}
        self._ventilation_area_providers: dict[str, dict[str, Any]] = {}
        self._ventilation_cards: dict[str, dict[str, str]] = {}
        self._heating_contributions: dict[str, dict[str, Any]] = {}
        self._systems_tree_providers: dict[str, dict[str, Any]] = {}
        self._panel_assets: dict[str, list[dict[str, str]]] = {}
        self._panel_settings: dict[str, dict[str, Any]] = {}
        self._panel_examples: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._loaded_features: set[str] = set()

    def register_sensor_configs(self, configs: dict[str, dict[str, Any]]) -> None:
        """Register sensor configurations."""
        with self._lock:
            self._sensor_configs.update(configs)

    def register_switch_configs(self, configs: dict[str, dict[str, Any]]) -> None:
        """Register switch configurations."""
        with self._lock:
            self._switch_configs.update(configs)

    def register_number_configs(self, configs: dict[str, dict[str, Any]]) -> None:
        """Register number configurations."""
        with self._lock:
            self._number_configs.update(configs)

    def register_select_configs(self, configs: dict[str, dict[str, Any]]) -> None:
        """Register select configurations."""
        with self._lock:
            self._select_configs.update(configs)

    def register_boolean_configs(self, configs: dict[str, dict[str, Any]]) -> None:
        """Register boolean configurations."""
        with self._lock:
            self._boolean_configs.update(configs)

    def register_device_mappings(self, mappings: dict[str, dict[str, Any]]) -> None:
        """Register device mappings, merging entity lists for each device type."""
        with self._lock:
            for device_type, entity_mapping in mappings.items():
                if device_type not in self._device_mappings:
                    # New device type, just add it
                    self._device_mappings[device_type] = entity_mapping.copy()
                else:
                    # Device type exists, merge the entity lists
                    existing_mapping = self._device_mappings[device_type]
                    for entity_type, entities in entity_mapping.items():
                        if entity_type not in existing_mapping:
                            existing_mapping[entity_type] = entities.copy()
                        else:
                            # Merge entity lists, avoiding duplicates
                            existing_entities = existing_mapping[entity_type]
                            for entity in entities:
                                if entity not in existing_entities:
                                    existing_entities.append(entity)

    def register_card_config(
        self, feature_name: str, card_config: dict[str, Any]
    ) -> None:
        """Register card configuration for a feature.

        Supports multiple cards per feature keyed by card_id.
        """
        with self._lock:
            if feature_name not in self._card_configs:
                self._card_configs[feature_name] = {}
            card_id = card_config.get("card_id")
            if not card_id:
                _LOGGER.warning(
                    "Card config for feature '%s' missing card_id, skipping",
                    feature_name,
                )
                return
            self._card_configs[feature_name][card_id] = card_config
            _LOGGER.debug(
                "Registered card '%s' for feature '%s'", card_id, feature_name
            )

    def register_feature(self, feature_name: str) -> None:
        """Mark a feature as registered."""
        with self._lock:
            self._loaded_features.add(feature_name)

    def register_websocket_commands(
        self, feature_name: str, commands: dict[str, str]
    ) -> None:
        """Register WebSocket command metadata for a feature."""
        with self._lock:
            self._websocket_commands[feature_name] = dict(commands)

    @staticmethod
    def _systems_tree_declaration(
        feature_name: str, feature_definition: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Validate and normalize a systems-tree provider declaration."""
        provider = feature_definition.get("systems_tree_provider")
        if callable(provider):
            disabled = feature_definition.get("systems_tree_disabled", {})
            return {
                "feature_id": feature_name,
                "provider": provider,
                "disabled": dict(disabled) if isinstance(disabled, dict) else {},
            }
        if provider is not None:
            _LOGGER.warning(
                "Feature '%s' has an invalid systems tree provider", feature_name
            )
        return None

    @staticmethod
    def _valid_panel_assets(
        feature_name: str, panel_assets: Any
    ) -> list[dict[str, str]]:
        """Validate and normalize feature-owned panel asset declarations."""
        if not isinstance(panel_assets, list):
            if panel_assets:
                _LOGGER.warning(
                    "Feature '%s' has an invalid panel assets declaration",
                    feature_name,
                )
            return []
        valid_assets = []
        for asset in panel_assets:
            module = asset.get("module") if isinstance(asset, dict) else None
            option = asset.get("option") if isinstance(asset, dict) else None
            if (
                isinstance(module, str)
                and module.endswith(".js")
                and "/" not in module
                and ".." not in module
                and isinstance(option, str)
            ):
                valid_assets.append({"module": module, "option": option})
            else:
                _LOGGER.warning(
                    "Feature '%s' has an invalid panel asset declaration",
                    feature_name,
                )
        return valid_assets

    @staticmethod
    def _valid_panel_settings_section(section: Any) -> dict[str, str] | None:
        """Validate and normalize one panel-local settings section."""
        if not isinstance(section, dict):
            return None
        step = section.get("step_id")
        label = section.get("label")
        group = section.get("group")
        icon = section.get("icon")
        after = section.get("after")
        if (
            not isinstance(step, str)
            or not _SETTINGS_ID.fullmatch(step)
            or not isinstance(label, str)
            or not label
            or not isinstance(group, str)
            or not _SETTINGS_ID.fullmatch(group)
            or not isinstance(icon, str)
            or not icon
        ):
            return None
        if after is not None and (
            not isinstance(after, str) or not _SETTINGS_ID.fullmatch(after)
        ):
            return None
        valid = {
            "step_id": step,
            "label": label,
            "group": group,
            "icon": icon,
        }
        if after is not None:
            valid["after"] = after
        return valid

    @staticmethod
    def _valid_panel_settings(
        feature_name: str, panel_settings: Any
    ) -> dict[str, Any] | None:
        """Validate and normalize panel settings metadata."""
        if panel_settings is None:
            return None
        if not isinstance(panel_settings, dict):
            _LOGGER.warning(
                "Feature '%s' has invalid panel settings metadata", feature_name
            )
            return None
        normalized = dict(panel_settings)
        icon = normalized.get("icon")
        has_icon = isinstance(icon, str) and bool(icon)
        if not has_icon:
            normalized.pop("icon", None)

        sections = normalized.get("settings_sections", [])
        valid_sections = []
        invalid_sections = not isinstance(sections, list)
        if isinstance(sections, list):
            seen = set()
            for section in sections:
                valid = RamsesEntityRegistry._valid_panel_settings_section(section)
                if valid and valid["step_id"] not in seen:
                    valid_sections.append(valid)
                    seen.add(valid["step_id"])
                else:
                    invalid_sections = True
        if valid_sections:
            normalized["settings_sections"] = valid_sections
        else:
            normalized.pop("settings_sections", None)

        if not has_icon and not valid_sections:
            _LOGGER.warning(
                "Feature '%s' has invalid panel settings metadata", feature_name
            )
            return None
        if invalid_sections:
            _LOGGER.warning(
                "Feature '%s' has invalid panel settings sections", feature_name
            )
        return normalized

    def load_feature_definitions(
        self, feature_name: str, feature_module_path: str
    ) -> None:
        """Load entity definitions from a feature module
        (lazy loading to avoid circular imports)."""
        _LOGGER.debug(f"Loading feature '{feature_name}'...")

        start_time = time.time()

        with self._lock:
            if feature_name in self._loaded_features:
                _LOGGER.debug(f"Feature '{feature_name}' already loaded, skipping")
                return  # Already loaded

            _LOGGER.debug(f"Loading feature '{feature_name}'...")

            try:
                # Import the feature module lazily to avoid circular imports
                feature_module_path = (
                    f"custom_components.ramses_extras.features.{feature_name}.const"
                )
                feature_module = importlib.import_module(feature_module_path)

                feature_definition = getattr(
                    feature_module,
                    "FEATURE_DEFINITION",
                    None,
                )
                if not isinstance(feature_definition, dict):
                    _LOGGER.error(
                        "Feature '%s' has no valid FEATURE_DEFINITION", feature_name
                    )
                    return

                # Single authority for the platform -> *-configs mapping
                # lives in framework/helpers/entity/core.py; import lazily to
                # keep this module standalone (no package dependencies).
                from .framework.helpers.entity.core import get_config_sources

                config_sources = get_config_sources(feature_definition)
                self._sensor_configs.update(config_sources["sensor"])
                self._switch_configs.update(config_sources["switch"])
                self._number_configs.update(config_sources["number"])
                self._select_configs.update(config_sources["select"])
                self._boolean_configs.update(config_sources["binary_sensor"])

                device_mapping = feature_definition.get("device_entity_mapping")
                if isinstance(device_mapping, dict):
                    for device_type, entity_mapping in device_mapping.items():
                        if not isinstance(entity_mapping, dict):
                            continue
                        if device_type not in self._device_mappings:
                            copied_mapping = entity_mapping.copy()
                            self._device_mappings[device_type] = copied_mapping
                            continue
                        existing_mapping = self._device_mappings[device_type]
                        for entity_type, entities in entity_mapping.items():
                            if not isinstance(entities, list):
                                continue
                            if entity_type not in existing_mapping:
                                existing_mapping[entity_type] = list(entities)
                                continue
                            existing_entities = existing_mapping[entity_type]
                            if not isinstance(existing_entities, list):
                                existing_mapping[entity_type] = list(entities)
                                continue
                            for entity in entities:
                                if entity not in existing_entities:
                                    existing_entities.append(entity)

                # Handle card configs (list of per-card dicts)
                card_configs = feature_definition.get("card_configs", [])

                cards_to_register: list[dict[str, Any]] = []
                if isinstance(card_configs, list):
                    cards_to_register.extend(card_configs)

                # Register all cards by card_id
                for card in cards_to_register:
                    if isinstance(card, dict) and card.get("card_id"):
                        if feature_name not in self._card_configs:
                            self._card_configs[feature_name] = {}
                        card_id = card["card_id"]
                        self._card_configs[feature_name][card_id] = card
                        _LOGGER.debug(
                            "Loaded card '%s' for feature '%s' from FEATURE_DEFINITION",
                            card_id,
                            feature_name,
                        )

                panel_contribution = feature_definition.get("panel_contribution")
                if panel_contribution is True:
                    panel_contribution = {}
                if isinstance(panel_contribution, dict):
                    module = panel_contribution.get("module", "panel-contribution.js")
                    if (
                        isinstance(module, str)
                        and module.endswith(".js")
                        and "/" not in module
                        and ".." not in module
                    ):
                        self._panel_contributions[feature_name] = {
                            "feature_id": feature_name,
                            "module": module,
                        }
                    else:
                        _LOGGER.warning(
                            "Feature '%s' has an invalid panel contribution module",
                            feature_name,
                        )

                heating_contribution = feature_definition.get("heating_contribution")
                if isinstance(heating_contribution, dict):
                    contribution_id = heating_contribution.get("id")
                    module = heating_contribution.get("module")
                    order = heating_contribution.get("order", 100)
                    if (
                        isinstance(contribution_id, str)
                        and contribution_id.isidentifier()
                        and isinstance(module, str)
                        and module.endswith(".js")
                        and "/" not in module
                        and ".." not in module
                        and isinstance(order, int)
                        and not isinstance(order, bool)
                    ):
                        self._heating_contributions[feature_name] = {
                            "feature_id": feature_name,
                            "id": contribution_id,
                            "module": module,
                            "order": order,
                        }
                    else:
                        _LOGGER.warning(
                            "Feature '%s' has an invalid heating contribution",
                            feature_name,
                        )

                ventilation_control = feature_definition.get("ventilation_control")
                if isinstance(ventilation_control, dict):
                    if (
                        isinstance(ventilation_control.get("label"), str)
                        and isinstance(ventilation_control.get("switch_template"), str)
                        and isinstance(ventilation_control.get("active_template"), str)
                    ):
                        self._ventilation_controls[feature_name] = {
                            **ventilation_control,
                            "feature_id": feature_name,
                        }
                    else:
                        _LOGGER.warning(
                            "Feature '%s' has an invalid ventilation control "
                            "definition",
                            feature_name,
                        )

                ventilation_areas = feature_definition.get("ventilation_areas")
                if isinstance(ventilation_areas, dict):
                    provider = ventilation_areas.get("provider")
                    command = ventilation_areas.get("set_enabled_command")
                    if callable(provider) and (
                        command is None or isinstance(command, str)
                    ):
                        self._ventilation_area_providers[feature_name] = {
                            **ventilation_areas,
                            "feature_id": feature_name,
                        }
                    else:
                        _LOGGER.warning(
                            "Feature '%s' has an invalid ventilation areas definition",
                            feature_name,
                        )

                ventilation_card = feature_definition.get("ventilation_card")
                if isinstance(ventilation_card, dict):
                    element = ventilation_card.get("element")
                    module = ventilation_card.get("module")
                    if (
                        isinstance(element, str)
                        and isinstance(module, str)
                        and module.endswith(".js")
                        and "/" not in module
                        and ".." not in module
                    ):
                        self._ventilation_cards[feature_name] = {
                            "feature_id": feature_name,
                            "element": element,
                            "module": module,
                        }
                    else:
                        _LOGGER.warning(
                            "Feature '%s' has an invalid ventilation card definition",
                            feature_name,
                        )

                systems_tree = self._systems_tree_declaration(
                    feature_name, feature_definition
                )
                if systems_tree is not None:
                    self._systems_tree_providers[feature_name] = systems_tree

                valid_assets = self._valid_panel_assets(
                    feature_name, feature_definition.get("panel_assets", [])
                )
                if valid_assets:
                    self._panel_assets[feature_name] = valid_assets

                panel_settings = self._valid_panel_settings(
                    feature_name, feature_definition.get("panel_settings")
                )
                if panel_settings is not None:
                    self._panel_settings[feature_name] = {
                        **panel_settings,
                        "feature_id": feature_name,
                    }

                websocket_commands = feature_definition.get(
                    "websocket_commands",
                    {},
                )
                if isinstance(websocket_commands, dict):
                    self._websocket_commands[feature_name] = dict(websocket_commands)
                    _LOGGER.info(
                        "Loaded %d WebSocket commands for '%s': %s",
                        len(websocket_commands),
                        feature_name,
                        list(websocket_commands.keys()),
                    )

                self._loaded_features.add(feature_name)
                total_time = time.time() - start_time
                _LOGGER.debug(
                    "Successfully loaded feature '%s' in %.2fs",
                    feature_name,
                    total_time,
                )
                return

            except ImportError as e:
                _LOGGER.warning(f"ImportError loading feature '{feature_name}': {e}")
            except Exception as e:
                _LOGGER.error(f"Error loading feature '{feature_name}': {e}")
                _LOGGER.exception(f"Full exception details for '{feature_name}':")
            finally:
                total_time = time.time() - start_time
                if total_time > 5.0:
                    _LOGGER.warning(
                        f"Feature '{feature_name}' took {total_time:.2f}s to load!"
                    )

    def load_all_features(self, enabled_features: list[str]) -> None:
        """Load definitions from all enabled features (lazy loading).

        This method avoids circular imports by using lazy loading.
        """
        overall_start_time = time.time()
        _LOGGER.debug(f"Starting to load all features: {enabled_features}")

        # FIXED: Remove the lock from load_all_features to avoid nested lock deadlock
        # The load_feature_definitions method already handles its own locking

        # Always load default feature definitions first
        if "default" not in self._loaded_features:
            _LOGGER.debug("Loading default feature first...")
            self.load_feature_definitions(
                "default", "custom_components.ramses_extras.features.default"
            )
        else:
            _LOGGER.debug("Default feature already loaded")

        # Load each enabled feature
        _LOGGER.debug(f"Loading {len(enabled_features)} enabled features...")
        for i, feature_name in enumerate(enabled_features):
            _LOGGER.debug(
                f"Processing feature {i + 1}/{len(enabled_features)}: '{feature_name}'"
            )

            if feature_name not in self._loaded_features:
                _LOGGER.debug(f"Loading feature: '{feature_name}'")
                feature_start_time = time.time()

                feature_module_path = (
                    f"custom_components.ramses_extras.features.{feature_name}"
                )
                self.load_feature_definitions(feature_name, feature_module_path)

                feature_time = time.time() - feature_start_time
                if feature_time > 2.0:
                    _LOGGER.warning(
                        f"Feature '{feature_name}' took {feature_time:.2f}s to load!"
                    )
            else:
                _LOGGER.debug(f"Feature '{feature_name}' already loaded, skipping")

        total_time = time.time() - overall_start_time
        _LOGGER.debug(f"Completed loading all features in {total_time:.2f}s")
        _LOGGER.debug(f"Loaded features: {list(self._loaded_features)}")

    def clear(self) -> None:
        """Clear all loaded definitions and reset state."""
        with self._lock:
            _LOGGER.debug("Clearing EntityRegistry state...")
            self._sensor_configs.clear()
            self._switch_configs.clear()
            self._number_configs.clear()
            self._select_configs.clear()
            self._boolean_configs.clear()
            self._device_mappings.clear()
            self._card_configs.clear()
            self._websocket_commands.clear()
            self._panel_contributions.clear()
            self._ventilation_controls.clear()
            self._ventilation_area_providers.clear()
            self._ventilation_cards.clear()
            self._heating_contributions.clear()
            self._systems_tree_providers.clear()
            self._panel_assets.clear()
            self._panel_settings.clear()
            self._panel_examples.clear()
            self._loaded_features.clear()
            _LOGGER.debug("EntityRegistry state cleared")

    def get_all_sensor_configs(self) -> dict[str, dict[str, Any]]:
        """Get all sensor configurations."""
        with self._lock:
            return self._sensor_configs.copy()

    def get_all_switch_configs(self) -> dict[str, dict[str, Any]]:
        """Get all switch configurations."""
        with self._lock:
            return self._switch_configs.copy()

    def get_all_number_configs(self) -> dict[str, dict[str, Any]]:
        """Get all number configurations."""
        with self._lock:
            return self._number_configs.copy()

    def get_all_select_configs(self) -> dict[str, dict[str, Any]]:
        """Get all select configurations."""
        with self._lock:
            return self._select_configs.copy()

    def get_all_boolean_configs(self) -> dict[str, dict[str, Any]]:
        """Get all boolean configurations."""
        with self._lock:
            return self._boolean_configs.copy()

    def get_all_device_mappings(self) -> dict[str, dict[str, Any]]:
        """Get all device to entity mappings."""
        with self._lock:
            return self._device_mappings.copy()

    def get_loaded_features(self) -> list[str]:
        """Get list of loaded features."""
        with self._lock:
            return list(self._loaded_features)

    def get_card_config(
        self, feature_name: str, card_id: str | None = None
    ) -> dict[str, Any] | None:
        """Get card configuration for a specific feature.

        :param feature_name: The feature ID
        :param card_id: Optional specific card ID. If None, returns the first
                    registered card for backward compatibility.
        :return: Card config dict, or None if not found
        """
        with self._lock:
            feature_cards = self._card_configs.get(feature_name, {})
            if not feature_cards:
                return None
            if card_id:
                return feature_cards.get(card_id)
            # Backward compatibility: return first card if no card_id specified
            return next(iter(feature_cards.values()), None)

    def get_card_configs(self, feature_name: str) -> dict[str, dict[str, Any]]:
        """Get all card configurations for a specific feature.

        :return: Dict mapping card_id -> card_config for the feature.
                 Empty dict if feature has no cards.
        """
        with self._lock:
            return self._card_configs.get(feature_name, {}).copy()

    def get_all_card_configs(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Get all card configurations.

        :return: Dict mapping feature_name -> {card_id -> card_config}
        """
        with self._lock:
            return {name: cards.copy() for name, cards in self._card_configs.items()}

    def get_websocket_commands_for_feature(self, feature_name: str) -> dict[str, str]:
        """Get WebSocket command metadata for a feature."""
        with self._lock:
            return self._websocket_commands.get(feature_name, {}).copy()

    def get_all_websocket_commands(self) -> dict[str, dict[str, str]]:
        """Get WebSocket command metadata for all features."""
        with self._lock:
            return {
                name: commands.copy()
                for name, commands in self._websocket_commands.items()
            }

    def get_features_with_websocket_commands(self) -> list[str]:
        """List features that expose WebSocket commands."""
        with self._lock:
            return [
                feature_name
                for feature_name, commands in self._websocket_commands.items()
                if commands
            ]

    def get_panel_contributions(self) -> list[dict[str, str]]:
        """Return the panel contribution manifests of loaded features."""
        with self._lock:
            return [
                contribution.copy()
                for _, contribution in sorted(self._panel_contributions.items())
            ]

    def get_ventilation_controls(self) -> list[dict[str, Any]]:
        """Return the ventilation control definitions of loaded features."""
        with self._lock:
            return [
                control.copy()
                for _, control in sorted(self._ventilation_controls.items())
            ]

    def get_ventilation_area_providers(self) -> list[dict[str, Any]]:
        """Return feature providers of ventilation area information."""
        with self._lock:
            return [
                provider.copy()
                for _, provider in sorted(self._ventilation_area_providers.items())
            ]

    def get_heating_contributions(self) -> list[dict[str, Any]]:
        """Return the heating contributions of the enabled features.

        Ordered by ``order``, then by feature id.
        """
        with self._lock:
            found = [item.copy() for item in self._heating_contributions.values()]
        return sorted(found, key=lambda item: (item["order"], item["feature_id"]))

    def get_ventilation_cards(self) -> list[dict[str, str]]:
        """Return the detailed ventilation card declarations of features."""
        with self._lock:
            return [card.copy() for _, card in sorted(self._ventilation_cards.items())]

    def get_systems_tree_providers(self) -> list[dict[str, Any]]:
        """Return feature providers of systems-tree contributions."""
        with self._lock:
            return [
                provider.copy()
                for _, provider in sorted(self._systems_tree_providers.items())
            ]

    def get_panel_assets(self) -> list[dict[str, str]]:
        """Return feature-owned panel asset declarations."""
        with self._lock:
            return [
                {**asset, "feature_id": feature_id}
                for feature_id, assets in sorted(self._panel_assets.items())
                for asset in assets
            ]

    @staticmethod
    def _valid_panel_example(
        feature_name: str,
        example: dict[str, Any],
        definition: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Validate and normalize feature-owned panel example metadata."""
        module = example.get("module", "panel-example.js")
        order = example.get("order", 100)
        requires_fan = example.get("requires_fan", False)
        in_settings = example.get("turn_on_in_settings", False)
        card_only = example.get("card_only", False)
        if not (
            isinstance(module, str)
            and module.endswith(".js")
            and "/" not in module
            and ".." not in module
            and isinstance(order, int)
            and not isinstance(order, bool)
            and isinstance(requires_fan, bool)
            and isinstance(in_settings, bool)
            and isinstance(card_only, bool)
        ):
            _LOGGER.warning(
                "Feature '%s' has invalid panel example metadata", feature_name
            )
            return None
        normalized = {
            **example,
            "feature_id": feature_name,
            "module": module,
            "order": order,
            "requires_fan": requires_fan,
            "turn_on_in_settings": in_settings,
            "card_only": card_only,
        }
        control = definition.get("ventilation_control")
        if isinstance(control, dict):
            normalized["ventilation_control"] = control.copy()
        return normalized

    def load_panel_settings_metadata(self, feature_names: list[str]) -> None:
        """Load feature-owned panel presentation metadata without enablement.

        Entity and service definitions stay limited to enabled features. Panel
        settings and overview example manifests are presentation-only, so they
        may be read for every available feature: the overview needs their
        icons and examples before those features are on.
        """
        for feature_name in feature_names:
            try:
                module = importlib.import_module(
                    f"custom_components.ramses_extras.features.{feature_name}.const"
                )
            except ImportError:
                continue
            definition = getattr(module, "FEATURE_DEFINITION", None)
            if not isinstance(definition, dict):
                continue
            settings = self._valid_panel_settings(
                feature_name, definition.get("panel_settings")
            )
            example = definition.get("panel_example")
            systems_tree = self._systems_tree_declaration(feature_name, definition)
            valid_assets = self._valid_panel_assets(
                feature_name, definition.get("panel_assets", [])
            )
            with self._lock:
                if systems_tree is not None:
                    self._systems_tree_providers.setdefault(feature_name, systems_tree)
                if valid_assets:
                    self._panel_assets.setdefault(feature_name, valid_assets)
                if settings is not None:
                    self._panel_settings.setdefault(
                        feature_name,
                        {**settings, "feature_id": feature_name},
                    )
                if isinstance(example, dict):
                    valid = self._valid_panel_example(feature_name, example, definition)
                    if valid is not None:
                        self._panel_examples.setdefault(feature_name, valid)

    def get_panel_settings(self) -> list[dict[str, Any]]:
        """Return the panel settings metadata of loaded features."""
        with self._lock:
            return [
                settings.copy() for _, settings in sorted(self._panel_settings.items())
            ]

    def get_panel_examples(self) -> list[dict[str, Any]]:
        """Return the panel example manifests of all available features."""
        with self._lock:
            examples = [example.copy() for example in self._panel_examples.values()]
        return sorted(
            examples,
            key=lambda example: (
                example.get("order", 100),
                example["feature_id"],
            ),
        )

    def clear_all(self) -> None:
        """Clear all configurations (useful for testing)."""
        with self._lock:
            self._sensor_configs.clear()
            self._switch_configs.clear()
            self._number_configs.clear()
            self._select_configs.clear()
            self._boolean_configs.clear()
            self._device_mappings.clear()
            self._card_configs.clear()
            self._panel_contributions.clear()
            self._ventilation_controls.clear()
            self._ventilation_area_providers.clear()
            self._ventilation_cards.clear()
            self._heating_contributions.clear()
            self._systems_tree_providers.clear()
            self._panel_assets.clear()
            self._panel_settings.clear()
            self._panel_examples.clear()
            self._loaded_features.clear()


# Global registry instance
extras_registry = RamsesEntityRegistry()
