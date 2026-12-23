"""Full configuration YAML import utilities.

Provides validated YAML import for the complete ramses_extras configuration,
enabling advanced users to import full setups from YAML files.

Each feature validates its own section via registered validators.
Features must register their schemas using register_config_schema() and
validators using register_config_validator().
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import probatio
import yaml

from .import_validation import validate_import_config
from .model import (
    CONFIG_DEVICE_FEATURE_MATRIX_KEY,
    CONFIG_ENABLED_FEATURES_KEY,
    CONFIG_FEATURES_KEY,
    CONFIG_FRAMEWORK_KEY,
    CONFIG_ROOT_KEY,
    CONFIG_SCHEMA_VERSION_KEY,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


# Framework-level validation only - feature schemas registered dynamically
# Features call register_config_schema(feature_id, schema) to register

# Full config schema - uses dynamically registered feature schemas
RAMSES_EXTRAS_CONFIG_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONFIG_ROOT_KEY): {
            probatio.Optional(CONFIG_SCHEMA_VERSION_KEY, default=1): probatio.All(
                int, probatio.Range(min=1, max=1)
            ),
            probatio.Optional(CONFIG_FEATURES_KEY): probatio.Schema(
                {}, extra=probatio.ALLOW_EXTRA
            ),
        }
    },
    extra=probatio.ALLOW_EXTRA,
)


def _build_features_schema() -> probatio.Schema:
    """Build features schema dynamically from registered schemas."""
    from .import_validation import get_registered_schemas

    feature_schemas: dict[Any, Any] = {}
    for feature_id, schema in get_registered_schemas().items():
        feature_schemas[probatio.Optional(feature_id)] = schema

    return probatio.Schema(feature_schemas, extra=probatio.ALLOW_EXTRA)


# Feature validators are registered dynamically by features
# No hardcoded feature validators in framework code


def parse_full_config_yaml(yaml_content: str) -> dict[str, Any]:
    """Parse and validate full ramses_extras YAML configuration.

    :param yaml_content: YAML string containing full ramses_extras configuration
    :return: Validated configuration dictionary
    :raises ValueError: If YAML is invalid or doesn't match schema
    """
    try:
        parsed = yaml.safe_load(yaml_content)
    except yaml.YAMLError as e:
        raise ValueError(f"Invalid YAML syntax: {e}") from e

    if not isinstance(parsed, dict):
        raise ValueError("YAML content must be a dictionary")

    # Build dynamic schema with registered feature schemas
    features_schema = _build_features_schema()
    full_schema = probatio.Schema(
        {
            probatio.Required(CONFIG_ROOT_KEY): {
                probatio.Optional(CONFIG_SCHEMA_VERSION_KEY, default=1): probatio.All(
                    int, probatio.Range(min=1, max=1)
                ),
                probatio.Optional(CONFIG_ENABLED_FEATURES_KEY): dict,
                probatio.Optional(CONFIG_DEVICE_FEATURE_MATRIX_KEY): dict,
                probatio.Optional(CONFIG_FRAMEWORK_KEY): dict,
                probatio.Optional(CONFIG_FEATURES_KEY): features_schema,
            }
        },
        extra=probatio.ALLOW_EXTRA,
    )

    # Apply schema validation
    try:
        validated: dict[str, Any] = full_schema(parsed)
    except probatio.MultipleInvalid as e:
        raise ValueError(f"Schema validation failed: {e}") from e

    return validated


def validate_full_config_import(
    config: dict[str, Any],
    hass: Any | None = None,
) -> list[str]:
    """Validate a full configuration import using registered validators.

    :param config: Configuration dictionary to validate
    :param hass: Optional Home Assistant instance for entity/device validation
    :return: List of validation warnings/errors (empty if valid)
    """
    from .import_validation import format_validation_errors

    result = validate_import_config(config, hass)
    return format_validation_errors(result)


def validate_full_config_import_detailed(
    config: dict[str, Any],
    hass: Any | None = None,
) -> dict[str, Any]:
    """Validate a full configuration import with detailed results.

    :param config: Configuration dictionary to validate
    :param hass: Optional Home Assistant instance for entity/device validation
    :return: Detailed validation result with per-feature breakdown:
        {
            "valid": bool,
            "framework_errors": list[str],
            "feature_errors": dict[str, list[str]],
            "total_errors": int,
        }
    """
    return validate_import_config(config, hass)


__all__ = [
    "parse_full_config_yaml",
    "RAMSES_EXTRAS_CONFIG_SCHEMA",
    "validate_full_config_import",
    "validate_full_config_import_detailed",
]
