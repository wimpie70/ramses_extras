"""Core entity helper functions for Ramses Extras framework.

This module provides reusable entity utilities that are shared across
all features, including entity ID generation, state management, and
pattern matching functionality.

Note: Base entity classes are now in framework.base_classes.base_entity
to maintain proper architectural separation.
"""

import asyncio
import importlib
import logging
import re
from fnmatch import fnmatch
from typing import Any, cast

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry

from ..common import (
    RamsesValidator,
    _singularize_entity_type,
)
from .entity_id_fallbacks import (
    iter_ramses_cc_entity_id_fallbacks,
    iter_ramses_cc_unique_id_fallbacks,
)

# AVAILABLE_FEATURES import removed to avoid blocking imports
# from ....const import AVAILABLE_FEATURES

_LOGGER = logging.getLogger(__name__)


class EntityNamingError(Exception):
    """Base exception for entity naming operations."""


class InvalidEntityFormatError(EntityNamingError):
    """Raised when entity format is invalid or cannot be determined."""


class TemplateValidationError(EntityNamingError):
    """Raised when template validation fails."""


# Performance optimization caches
_DEVICE_ID_CACHE: dict[str, tuple[str | None, int]] = {}
_FORMAT_CACHE: dict[str, str] = {}


def _import_feature_const_module(feature_id: str) -> Any:
    """Import a feature's const module (blocking operation).

    :param feature_id: Feature identifier
    :return: The imported ``features.<feature_id>.const`` module
    """
    return importlib.import_module(
        f"custom_components.ramses_extras.features.{feature_id}.const"
    )


def get_feature_definition(feature_module: Any) -> dict[str, Any]:
    """Return the feature's FEATURE_DEFINITION dict, or an empty dict.

    :param feature_module: An imported feature const module
    """
    feature_def_obj = getattr(feature_module, "FEATURE_DEFINITION", None)
    return feature_def_obj if isinstance(feature_def_obj, dict) else {}


def _as_config_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _is_optional_entity(config: Any) -> bool:
    return isinstance(config, dict) and config.get("optional") is True


def get_config_sources(feature_def: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Map each entity platform to its configured entity dict.

    Single authority for the platform -> *-configs key mapping used for
    feature entity introspection.

    :param feature_def: A feature's FEATURE_DEFINITION dict
    """
    return {
        "sensor": _as_config_dict(feature_def.get("sensor_configs")),
        "switch": _as_config_dict(feature_def.get("switch_configs")),
        "number": _as_config_dict(feature_def.get("number_configs")),
        "select": _as_config_dict(feature_def.get("select_configs")),
        "binary_sensor": _as_config_dict(feature_def.get("boolean_configs")),
    }


def _derive_required_entities(
    config_sources: dict[str, dict[str, Any]],
) -> dict[str, list[str]]:
    """Derive required entity names per platform from non-optional configs."""
    derived: dict[str, list[str]] = {}
    for platform, configs in config_sources.items():
        entity_names = [
            entity_name
            for entity_name, config in configs.items()
            if not _is_optional_entity(config)
        ]
        if entity_names:
            derived[platform] = entity_names
    return derived


def _required_entities_from_def(feature_def: dict[str, Any]) -> dict[str, list[str]]:
    """Resolve required entities declared in, or derived from, a feature def."""
    required_entities = feature_def.get("required_entities")
    if isinstance(required_entities, dict) and required_entities:
        return required_entities
    return _derive_required_entities(get_config_sources(feature_def))


async def get_required_entities(feature_id: str) -> dict[str, list[str]]:
    """Get required entities from the feature's own const.py module.

    :param feature_id: Feature identifier
    :return: Dictionary mapping entity types to entity names
    """
    try:
        # Run the blocking import operation in a thread pool
        loop = asyncio.get_event_loop()
        required_entities = await loop.run_in_executor(
            None, _import_required_entities_sync, feature_id
        )

        _LOGGER.debug(f"Found required entities for {feature_id}: {required_entities}")
        return required_entities
    except Exception as e:
        _LOGGER.debug(f"Could not get required entities for {feature_id}: {e}")
        return {}


def build_entity_mapping_templates(
    feature_definition: dict[str, Any],
) -> dict[str, str]:
    entity_mappings = feature_definition.get("entity_mappings")
    if not isinstance(entity_mappings, dict):
        return {}

    cleaned: dict[str, str] = {}
    for key, value in entity_mappings.items():
        if isinstance(key, str) and isinstance(value, str):
            cleaned[key] = value
    return cleaned


def build_frontend_entity_mapping_templates(
    feature_definition: dict[str, Any],
) -> dict[str, str]:
    entity_mappings = build_entity_mapping_templates(feature_definition)

    config_sources = (
        ("switch", "switch_configs"),
        ("binary_sensor", "boolean_configs"),
        ("sensor", "sensor_configs"),
        ("number", "number_configs"),
    )

    for platform, config_key in config_sources:
        configs = feature_definition.get(config_key)
        if not isinstance(configs, dict):
            continue

        for entity_name, config in configs.items():
            if not isinstance(entity_name, str) or not isinstance(config, dict):
                continue
            template = config.get("entity_template")
            if not isinstance(template, str):
                continue
            entity_mappings.setdefault(f"{entity_name}_state", f"{platform}.{template}")

    return entity_mappings


def parse_entity_mapping_templates_for_device(
    entity_mappings: dict[str, str],
    device_id: str,
) -> dict[str, str]:
    device_id_underscore = device_id.replace(":", "_")
    parsed: dict[str, str] = {}
    for state_name, entity_template in entity_mappings.items():
        parsed[state_name] = entity_template.replace(
            "{device_id}",
            device_id_underscore,
        )
    return parsed


async def get_required_entity_ids_for_feature_device(
    feature_id: str,
    device_id: str,
    device_types: set[str] | None = None,
) -> list[str]:
    try:
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            _get_required_entity_ids_for_feature_device_sync,
            feature_id,
            device_id,
            device_types,
        )
    except Exception:
        return []


def _get_required_entity_ids_for_feature_device_sync(
    feature_id: str,
    device_id: str,
    device_types: set[str] | None = None,
) -> list[str]:
    feature_module = _import_feature_const_module(feature_id)
    feature_def = get_feature_definition(feature_module)

    config_sources = get_config_sources(feature_def)
    # Feature defs are untyped config — validate entry shapes at runtime.
    required_entities: dict[Any, Any] = _required_entities_from_def(feature_def)

    entity_ids: list[str] = []
    device_id_underscore = device_id.replace(":", "_")

    for platform, entity_names in required_entities.items():
        if not isinstance(platform, str) or not isinstance(entity_names, list):
            continue
        platform_configs = config_sources.get(platform, {})
        for entity_name in entity_names:
            config = platform_configs.get(entity_name, {})
            if not isinstance(config, dict):
                config = {}
            # Skip entities the device type cannot support.  Configs declare
            # class names ("HvacVentilator") and/or slugs ("FAN"); the caller
            # passes the union of both vocabularies for the device.  Unknown
            # device types (device_types is None) skip no entities — filtering
            # must never drop entities for a device that failed to resolve.
            if device_types is not None:
                supported = config.get("supported_device_types")
                if (
                    isinstance(supported, list)
                    and supported
                    and "*" not in supported
                    and not any(item in device_types for item in supported)
                ):
                    continue
            template = config.get("entity_template")
            if not isinstance(template, str) or not template:
                template = f"{entity_name}_{{device_id}}"
            entity_id = EntityHelpers.generate_entity_name_from_template(
                platform,
                template,
                device_id=device_id_underscore,
            )
            entity_ids.append(entity_id)

    return entity_ids


def get_required_entities_from_feature_sync(feature_id: str) -> dict[str, list[str]]:
    """Synchronous wrapper for get_required_entities.

    :param feature_id: Feature identifier
    :return: Dictionary mapping entity types to entity names
    """
    try:
        return _import_required_entities_sync(feature_id)
    except Exception:
        return {}


def _import_required_entities_sync(feature_id: str) -> dict[str, list[str]]:
    """Synchronous import of required entities (blocking operation).

    :param feature_id: Feature identifier
    :return: Dictionary mapping entity types to entity names
    """
    feature_module = _import_feature_const_module(feature_id)
    feature_def = get_feature_definition(feature_module)

    required_entities = _required_entities_from_def(feature_def)
    if required_entities:
        return required_entities

    # Get required_entities from the const data
    const_key = f"{feature_id.upper()}_CONST"
    if hasattr(feature_module, const_key):
        const_data = getattr(feature_module, const_key, {})
        if isinstance(const_data, dict):
            required_entities_const = const_data.get("required_entities")
            if isinstance(required_entities_const, dict) and required_entities_const:
                validated: dict[str, list[str]] = {}
                for entity_type, entity_names in required_entities_const.items():
                    if not isinstance(entity_type, str) or not isinstance(
                        entity_names, list
                    ):
                        continue
                    if all(isinstance(name, str) for name in entity_names):
                        validated[entity_type] = entity_names
                if validated:
                    return validated

    # Return empty dict if no required_entities found
    return {}


class EntityHelpers:
    """Enhanced entity helpers with automatic format detection."""

    # Class-level cache references for testing
    _DEVICE_ID_CACHE = _DEVICE_ID_CACHE
    _FORMAT_CACHE = _FORMAT_CACHE

    @staticmethod
    def _clear_caches() -> None:
        """Clear internal caches for memory management."""
        _DEVICE_ID_CACHE.clear()
        _FORMAT_CACHE.clear()
        _LOGGER.debug("Entity naming caches cleared")

    @staticmethod
    def _extract_device_id_cached(entity_name: str) -> tuple[str | None, int]:
        """Cached version of device ID extraction for improved performance."""
        if entity_name in _DEVICE_ID_CACHE:
            return _DEVICE_ID_CACHE[entity_name]

        result = EntityHelpers._extract_device_id(entity_name)
        _DEVICE_ID_CACHE[entity_name] = result

        # Limit cache size to prevent memory issues
        if len(_DEVICE_ID_CACHE) > 1000:
            _DEVICE_ID_CACHE.clear()

        return result

    @staticmethod
    def _extract_device_id(entity_name: str) -> tuple[str | None, int]:
        """Extract device ID and return (device_id, position).

        :param entity_name: Entity name that may contain a device ID
        :return: Tuple of (device_id, position) or (None, -1) if not found
        """
        # Match device ID patterns: 12_345678 or 12:345678
        pattern = r"(\d+[:_]\d+)"
        match = re.search(pattern, entity_name)
        if match:
            device_id = match.group(1).replace(":", "_")  # Convert : to _
            position = match.start()  # Position in entity name
            return device_id, position
        return None, -1

    @staticmethod
    def _calculate_format_confidence(
        position: int, entity_name: str, format_type: str
    ) -> float:
        """Calculate confidence score for format detection based on multiple factors."""
        if position == -1:
            return 0.0

        length = len(entity_name)
        relative_position = position / length if length > 0 else 0

        # Base confidence on position clarity
        if format_type == "cc" and relative_position <= 0.1:
            return 0.95  # Very confident - device_id at very beginning
        if format_type == "extras" and relative_position >= 0.7:
            return 0.95  # Very confident - device_id at very end
        if format_type == "cc" and relative_position <= 0.3:
            return 0.85  # Confident - device_id in first 30%
        if format_type == "extras" and relative_position >= 0.3:
            return 0.85  # Confident - device_id in last 70%
        return 0.6  # Moderate confidence - boundary case

    @staticmethod
    def _detect_format_by_position(position: int, entity_name: str) -> str:
        """Detect format based on device_id position."""
        if position <= len(entity_name) * 0.3:  # First 30% → CC format
            return "cc"
        # Last portion → Extras format
        return "extras"

    @staticmethod
    def _get_format_hint_from_template(template: str) -> str:
        """Analyze template structure to provide format hints."""
        device_id_pos = template.find("{device_id}")
        if device_id_pos == 0:
            return "cc"  # Device ID at beginning suggests CC format
        if device_id_pos > 0:
            # Check if device_id is at the end
            remaining = template[device_id_pos:].replace("{device_id}", "")
            if not remaining or remaining.endswith(("_", "-")):
                return "extras"  # Device ID at end suggests Extras format
        return "unknown"

    @staticmethod
    def detect_and_parse(entity_id: str) -> dict | None:
        """Complete automatic format detection and parsing with enhanced validation.

        Returns comprehensive information about the entity including:
        - entity_type, parsed_name, device_id
        - format detection confidence
        - position analysis for debugging
        - validation status
        """
        # Step 1: Validate entity_id format
        if not entity_id or "." not in entity_id:
            return None

        # Step 2: Extract components with validation
        try:
            entity_type, entity_name = entity_id.split(".", 1)
        except ValueError:
            return None

        # Step 3: Advanced device ID extraction with multiple patterns
        device_id, position = EntityHelpers._extract_device_id_cached(entity_name)
        if not device_id:
            return None

        # Step 4: Enhanced format detection with confidence scoring
        format_type = EntityHelpers._detect_format_by_position(position, entity_name)

        # Step 5: Parse based on detected format with validation
        if format_type == "cc":
            # CC Format: device_id at beginning
            identifier = entity_name[position + len(device_id) :].lstrip("_")
            parsed_name = identifier if identifier else "unknown"
        else:
            # Extras Format: device_id at end
            parsed_name = entity_name[:position].rstrip("_")

        # Step 6: Validation and confidence assessment
        confidence = EntityHelpers._calculate_format_confidence(
            position, entity_name, format_type
        )

        return {
            "entity_type": entity_type,
            "parsed_name": parsed_name,
            "device_id": device_id,
            "format": format_type,
            "position": position,
            "confidence": confidence,
            "is_valid": confidence > 0.7,
        }

    @staticmethod
    def validate_entity_name(entity_id: str) -> dict[str, Any]:
        """Comprehensive entity name validation with detailed feedback.

        :param entity_id: Entity identifier
        :return: dict with validation results including:
                 - is_valid: Overall validation status
                 - format_confidence: Confidence in format detection
                 - issues: List of specific issues found
                 - suggestions: List of suggested fixes
                 - detected_format: Detected format
                 - entity_type: Entity type
                 - device_id: Device ID
        """
        result: dict[str, Any] = {
            "is_valid": False,
            "format_confidence": 0.0,
            "issues": [],
            "suggestions": [],
            "detected_format": None,
            "entity_type": None,
            "device_id": None,
        }

        # Basic structure validation
        if not entity_id or "." not in entity_id:
            result["issues"].append("Entity ID must contain a dot separator")
            result["suggestions"].append("Use format: entity_type.entity_name")
            return result

        try:
            entity_type, entity_name = entity_id.split(".", 1)
        except ValueError:
            result["issues"].append("Invalid entity ID structure")
            result["suggestions"].append("Ensure exactly one dot separator")
            return result

        # Validate entity type
        valid_types = {
            "sensor",
            "switch",
            "number",
            "binary_sensor",
            "climate",
            "select",
        }
        if entity_type not in valid_types:
            result["issues"].append(f"Invalid entity type: {entity_type}")
            result["suggestions"].append(f"Use one of: {', '.join(valid_types)}")
            return result

        # Enhanced parsing with confidence
        parsed = EntityHelpers.detect_and_parse(entity_id)
        if not parsed:
            result["issues"].append("Could not parse entity name")
            result["suggestions"].append(
                "Ensure entity name contains a valid device_id"
            )
            return result

        # Update result with parsing details
        result.update(
            {
                "format_confidence": parsed["confidence"],
                "detected_format": parsed["format"],
                "entity_type": entity_type,
                "device_id": parsed["device_id"],
            }
        )

        # Validation checks
        if parsed["confidence"] < 0.7:
            result["issues"].append(
                f"Low format detection confidence: {parsed['confidence']:.2f}"
            )
            result["suggestions"].append(
                "Consider repositioning device_id in entity name"
            )

        if not parsed["is_valid"]:
            result["issues"].append("Entity name failed validation checks")
            result["suggestions"].append("Check device_id format and position")

        result["is_valid"] = len(result["issues"]) == 0
        return result

    @staticmethod
    def parse_entity_id_with_validation(entity_id: str) -> tuple[str, str, str]:
        """Parse entity ID with comprehensive validation and error handling.

        :param entity_id: Entity identifier
        :return: tuple of entity_type, parsed_name, device_id
        """
        try:
            result = EntityHelpers.detect_and_parse(entity_id)
            if not result:
                raise InvalidEntityFormatError(f"Cannot parse entity ID: {entity_id}")

            if result["confidence"] < 0.5:
                _LOGGER.warning(
                    f"Low confidence format detection for {entity_id}: "
                    f"{result['confidence']:.2f}"
                )

            return result["entity_type"], result["parsed_name"], result["device_id"]

        except Exception as e:
            _LOGGER.error(f"Entity parsing failed for {entity_id}: {e}")
            raise InvalidEntityFormatError(f"Failed to parse entity ID: {e}") from e

    @staticmethod
    def generate_entity_name_with_validation(
        entity_type: str, template: str, **kwargs: Any
    ) -> str:
        """Generate entity name with comprehensive validation and error handling.

        :param entity_type: Entity type
        :param template: Template string with optional {device_id} placeholder
        :param **kwargs: Additional template variables
        :return: Generated entity ID
        """
        try:
            result = EntityHelpers.generate_entity_name_from_template(
                entity_type, template, validate_format=True, **kwargs
            )

            _LOGGER.debug(f"Generated entity: {result} from template: {template}")
            return result

        except ValueError as e:
            _LOGGER.error(f"Template validation failed: {e}")
            raise TemplateValidationError(f"Template generation failed: {e}") from e
        except Exception as e:
            _LOGGER.error(f"Unexpected error during entity generation: {e}")
            raise EntityNamingError(f"Entity generation failed: {e}") from e

    @staticmethod
    def parse_entity_id(entity_id: str) -> tuple[str, str, str] | None:
        """Parse entity ID with automatic format detection.

        :param entity_id: Entity identifier
        :return: tuple of entity_type, entity_name, device_id or None if parsing fails
        """
        # Use enhanced detection
        result = EntityHelpers.detect_and_parse(entity_id)
        if result and result["is_valid"]:
            return result["entity_type"], result["parsed_name"], result["device_id"]
        return None

    @staticmethod
    def filter_entities_by_patterns(
        entities: list[Any], patterns: list[str]
    ) -> list[str]:
        """Filter entity IDs that match given patterns.

        :param entities: List of entity states or IDs
        :param patterns: List of patterns to match against
        :return: List of matching entity IDs
        """
        if not patterns:
            return []

        matching_entities = []
        for entity in entities:
            entity_id = (
                entity.entity_id if hasattr(entity, "entity_id") else str(entity)
            )
            for pattern in patterns:
                if "*" in pattern:
                    # Reject patterns without a domain prefix (e.g. "*")
                    if "." not in pattern:
                        continue
                    if fnmatch(entity_id, pattern):
                        matching_entities.append(entity_id)
                        break
                elif entity_id == pattern:
                    matching_entities.append(entity_id)
                    break
        return matching_entities

    @staticmethod
    async def generate_entity_patterns_for_feature(feature_id: str) -> list[str]:
        """Generate entity patterns for a specific feature.

        :param feature_id: Feature identifier
        :return: List of entity patterns
        """
        patterns = []
        required_entities = await get_required_entities(feature_id)

        for entity_type, entity_names in required_entities.items():
            entity_base_type = _singularize_entity_type(entity_type)
            for entity_name in entity_names:
                patterns.append(f"{entity_base_type}.{entity_name}_*")

        return patterns

    @staticmethod
    def get_entities_for_device(hass: HomeAssistant, device_id: str) -> list[str]:
        """Get all entities for a specific device.

        :param hass: Home Assistant instance
        :param device_id: Device identifier
        :return: List of entity IDs for the device
        """
        entity_ids = []
        all_states = hass.states.async_all()

        for state in all_states:
            try:
                entity_id = state.entity_id
            except AttributeError:
                continue  # Skip invalid state objects
            parsed = EntityHelpers.parse_entity_id(entity_id)
            if parsed and parsed[2] == device_id:
                entity_ids.append(entity_id)

        return entity_ids

    @staticmethod
    def cleanup_orphaned_entities(hass: HomeAssistant, device_ids: list[str]) -> int:
        """Clean up orphaned entities for given device IDs.

        :param hass: Home Assistant instance
        :param device_ids: List of device IDs to check
        :return: Number of orphaned entities cleaned up
        """
        # This is a placeholder implementation
        # In a real implementation, this would check for entities
        # that no longer have corresponding devices and remove them
        _LOGGER.debug(f"Would cleanup orphaned entities for devices: {device_ids}")
        return 0

    @staticmethod
    def get_entity_device_id(entity_id: str) -> str | None:
        """Extract device ID from entity ID.

        :param entity_id: Entity identifier
        :return: Device ID or None if extraction fails
        """
        parsed = EntityHelpers.parse_entity_id(entity_id)
        return parsed[2] if parsed else None

    @staticmethod
    def generate_entity_name_from_template(
        entity_type: str, template: str, device_id: str | None = None, **kwargs: Any
    ) -> str:
        """Generate entity name from template with device ID substitution.

        :param entity_type: Entity type
        :param template: Template string with optional {device_id} placeholder
        :param device_id: Device ID to substitute (optional if template doesn't need it)
        :param **kwargs: Additional template variables
        :return: Generated entity ID
        :raises ValueError: If template is invalid or required placeholders are missing
        """
        if not template or template.strip() == "":
            raise ValueError("Template must be a non-empty string")

        if template is None:
            raise ValueError("Template must be a non-empty string")

        # Validate entity type
        valid_entity_types = {
            "sensor",
            "switch",
            "number",
            "binary_sensor",
            "climate",
            "select",
        }
        if entity_type not in valid_entity_types:
            raise ValueError(f"Invalid entity_type: {entity_type}")

        # Check for required placeholders
        if device_id is not None and "{device_id}" in template:
            # Device ID provided and template needs it - substitute it
            template = template.replace("{device_id}", device_id)
        elif device_id is not None and "{device_id}" not in template:
            # Device ID provided but template doesn't use it - invalid
            raise ValueError("Missing required placeholders")
        elif device_id is None and "{device_id}" in template:
            # Template needs device_id but none provided
            raise ValueError("Missing required placeholders")

        # Validate device_id format if provided
        if device_id is not None and not re.match(r"\d+_\d+", device_id):
            raise ValueError("Invalid device_id format")

        # Substitute any other placeholders
        for key, value in kwargs.items():
            placeholder = f"{{{key}}}"
            if placeholder in template:
                template = template.replace(placeholder, str(value))

        # Check for remaining placeholders
        if "{" in template or "}" in template:
            raise ValueError("Missing required placeholders")

        # Ensure we have a valid entity type prefix
        if not template.startswith(f"{entity_type}."):
            template = f"{entity_type}.{template}"

        return template

    @staticmethod
    def get_all_required_entity_ids_for_device(device_id: str) -> list[str]:
        """Get all required entity IDs for a device across all features.

        This method uses the registry system to get all possible entities
        for a device, regardless of which features are enabled.

        :param device_id: Device identifier in underscore format (e.g., "32_153289")
        :return: List of all required entity IDs for this device
        """
        entity_ids: list[str] = []

        # Use the registry system to get all entity configs
        # This is feature-agnostic and will get all possible entities
        try:
            # Import the registry at runtime to avoid blocking imports
            from custom_components.ramses_extras.extras_registry import (
                extras_registry,
            )

            all_configs = {
                "sensor": extras_registry.get_all_sensor_configs(),
                "switch": extras_registry.get_all_switch_configs(),
                "number": extras_registry.get_all_number_configs(),
                "select": extras_registry.get_all_select_configs(),
                "binary_sensor": extras_registry.get_all_boolean_configs(),
            }
            for entity_type, configs in all_configs.items():
                for entity_name in configs.keys():
                    entity_id = EntityHelpers.generate_entity_name_from_template(
                        entity_type, entity_name, device_id=device_id
                    )
                    if entity_id:
                        entity_ids.append(entity_id)

        except Exception as e:
            _LOGGER.debug(f"Could not get entity IDs from registry: {e}")

        return entity_ids


async def get_feature_entity_mappings(
    feature_id: str,
    device_id: str,
    hass: HomeAssistant | None = None,
) -> dict[str, str]:
    """Get entity mappings for a feature and device.

    :param feature_id: Feature identifier
    :param device_id: Device identifier (can contain colons like "32:153289")
    :return: Dictionary mapping state names to entity IDs
    """
    mappings = await _get_entity_mappings_from_feature(feature_id, device_id)
    if hass is not None:
        mappings = await _async_apply_entity_id_fallbacks(hass, mappings, device_id)
    return mappings


async def _get_entity_mappings_from_feature(
    feature_id: str,
    device_id: str,
) -> dict[str, str]:
    try:
        loop = asyncio.get_event_loop()
        templates = await loop.run_in_executor(
            None,
            _import_entity_mapping_templates_sync,
            feature_id,
        )
    except Exception as e:
        _LOGGER.debug(f"Could not get entity mappings for {feature_id}: {e}")
        templates = {}

    return parse_entity_mapping_templates_for_device(templates, device_id)


async def _async_apply_entity_id_fallbacks(
    hass: HomeAssistant,
    entity_mappings: dict[str, str],
    device_id: str,
) -> dict[str, str]:
    registry = entity_registry.async_get(hass)
    device_id_underscore = device_id.replace(":", "_").lower()
    resolved: dict[str, str] = dict(entity_mappings)
    uid_index: dict[str, str] | None = None

    for state_name, entity_id in entity_mappings.items():
        if not isinstance(entity_id, str) or not entity_id:
            continue
        if registry.async_get(entity_id) is not None:
            continue

        transport_entity_id = f"binary_sensor.transport_state_{device_id_underscore}"
        legacy_transport_entity_id = (
            f"binary_sensor.{device_id_underscore}_transport_state"
        )
        if entity_id == transport_entity_id:
            if registry.async_get(legacy_transport_entity_id) is not None:
                resolved[state_name] = legacy_transport_entity_id
                continue
        elif entity_id == legacy_transport_entity_id:
            if registry.async_get(transport_entity_id) is not None:
                resolved[state_name] = transport_entity_id
                continue

        for candidate in iter_ramses_cc_entity_id_fallbacks(
            entity_id,
            device_id_underscore=device_id_underscore,
        ):
            if registry.async_get(candidate) is not None:
                resolved[state_name] = candidate
                break

        # If entity_id fallbacks didn't resolve, try unique_id-based
        # lookup.  With has_entity_name=True, the entity_id is derived
        # from the device/entity *names* (e.g.
        # "sensor.orcon_hrc400_wtw_indoor_temperature"), not the
        # template pattern — so for renamed devices no entity_id
        # candidate can match.  The ramses_cc unique_id
        # ("32:150000-indoor_temp", "32:150000-param_75") is stable, so
        # we search the registry by unique_id instead.
        if resolved[state_name] == entity_id:
            unique_ids = iter_ramses_cc_unique_id_fallbacks(
                entity_id,
                device_id_underscore=device_id_underscore,
            )
            if unique_ids:
                if uid_index is None:
                    uid_index = {
                        entry.unique_id: entry.entity_id
                        for entry in registry.entities.values()
                    }
                for unique_id in unique_ids:
                    if unique_id in uid_index:
                        resolved[state_name] = uid_index[unique_id]
                        break

    return resolved


def _import_entity_mapping_templates_sync(feature_id: str) -> dict[str, str]:
    feature_module_path = f"custom_components.ramses_extras.features.{feature_id}.const"
    feature_module = importlib.import_module(feature_module_path)

    feature_def_obj = getattr(feature_module, "FEATURE_DEFINITION", None)
    feature_definition: dict[str, Any] = (
        feature_def_obj if isinstance(feature_def_obj, dict) else {}
    )
    return build_entity_mapping_templates(feature_definition)


# Export all functions and classes
__all__ = [
    "EntityHelpers",
    "get_feature_entity_mappings",
    "generate_entity_from_template",
    "generate_entity_patterns_for_feature",
    "get_entities_for_device",
    "get_entity_device_id",
    "parse_entity_id",
    "filter_entities_by_patterns",
]


# Additional utility functions


def generate_entity_from_template(
    entity_type: str, template: str, **kwargs: Any
) -> str:
    """Generate entity ID using template with automatic format detection.

    This is a convenience wrapper around
    EntityHelpers.generate_entity_name_from_template.
    """
    return EntityHelpers.generate_entity_name_from_template(
        entity_type, template, **kwargs
    )


def parse_entity_id(entity_id: str) -> tuple[str, str, str] | None:
    """Parse entity ID with automatic format detection.

    This is a convenience wrapper around EntityHelpers.parse_entity_id.
    """
    return EntityHelpers.parse_entity_id(entity_id)


def get_entity_device_id(entity_id: str) -> str | None:
    """Extract device ID from entity ID.

    This is a convenience wrapper around EntityHelpers.get_entity_device_id.
    """
    return EntityHelpers.get_entity_device_id(entity_id)


def get_entities_for_device(hass: HomeAssistant, device_id: str) -> list[str]:
    """Get all entities for a specific device.

    This is a convenience wrapper around EntityHelpers.get_entities_for_device.
    """
    return EntityHelpers.get_entities_for_device(hass, device_id)


def filter_entities_by_patterns(entities: list[Any], patterns: list[str]) -> list[str]:
    """Filter entity IDs that match given patterns.

    This is a convenience wrapper around EntityHelpers.filter_entities_by_patterns.
    """
    return EntityHelpers.filter_entities_by_patterns(entities, patterns)


async def generate_entity_patterns_for_feature(feature_id: str) -> list[str]:
    """Generate entity patterns for a specific feature.

    This is a convenience wrapper around
    EntityHelpers.generate_entity_patterns_for_feature.
    """
    return await EntityHelpers.generate_entity_patterns_for_feature(feature_id)
