"""Card setup and deployment for Ramses Extras Lovelace cards.

This module provides functionality for discovering, copying, registering,
and managing Lovelace custom cards for Ramses Extras features.

Card Management Flow (Called from entry.py):
These functions are called from run_entry_setup_pipeline() and
async_update_listener() in entry.py:

1. setup_card_files_and_config (called in run_entry_setup_pipeline step 2):
   - Orchestrates the complete card setup process
   - Discovers card features from feature directories
   - Copies helper files to versioned deployment directory
   - Registers cards with Home Assistant's Lovelace system
   - Cleans up old card deployments and creates stable shims
   - Copies all card files to versioned deployment directories
   - Exposes feature configuration to frontend

2. expose_feature_config_to_frontend (called in async_update_listener):
   - Updates frontend configuration when config entry changes
   - Creates JavaScript file with feature configuration and debug settings
   - Provides version information to Lovelace cards
   - Ensures frontend stays in sync with backend configuration

Pipeline Context:
In run_entry_setup_pipeline():
- load_feature_definitions_and_platforms (step 1)
- setup_card_files_and_config (step 2)
- register_services (step 3)
- async_setup_platforms (step 4)
- validate_startup_entities_simple (step 5)
- cleanup_orphaned_devices (step 6)
- create_and_start_feature_instances (step 7)

In async_update_listener():
- Called after configuration changes
- Updates frontend configuration to match new settings

Card Deployment Strategy:
1. Version-based deployment: Each integration version gets its own www directory
2. Stable shims: Create redirect files for backward compatibility
3. Helper files: Shared JavaScript utilities copied to helpers directory
4. Feature cards: Individual card files copied to feature-specific paths
5. Configuration exposure: Feature settings exposed via JavaScript

Card Discovery Process:
1. Scan features directory for subdirectories with www folders
2. Look for JavaScript files (.js) in those www directories
3. Create feature information dictionaries with paths and metadata
4. Filter for valid card features only

Key Functions:
- async_get_integration_version: Version management with caching
- discover_card_features: Feature discovery and validation
- cleanup_old_card_deployments: Version cleanup and shims
- copy_all_card_files: Card file deployment
- copy_helper_files: Shared utilities deployment
- register_cards: Home Assistant Lovelace registration
- expose_feature_config_to_frontend: Configuration synchronization
- setup_card_files_and_config: Complete setup orchestration
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from ...const import DOMAIN
from ...feature_utils import get_enabled_features_dict
from ..helpers.card_registry import CardRegistry, LovelaceCard
from ..helpers.paths import DEPLOYMENT_PATHS

_LOGGER = logging.getLogger(__name__)

INTEGRATION_DIR = Path(__file__).resolve().parents[2]

# Relative .js specifiers in static imports/re-exports and dynamic import()
# calls. Browsers cache /local/ responses for ~31 days and only the card
# entry module is registered with a ?v= param, so nested module changes
# would otherwise go stale until cache expiry.
_JS_IMPORT_SPECIFIER_RE = re.compile(
    r"(\bfrom\s+['\"]|\bimport\s*\(\s*['\"]|\bimport\s+['\"])(\.{1,2}/[^'\"]+?\.js)(['\"])"
)


def _stamp_js_import_versions(directory: Path, version: str) -> int:
    """Append ``?v={version}`` to relative .js import specifiers in a copied dir.

    :param directory: Destination directory of copied card/helper files
    :param version: Integration version used as the cache-bust key

    :return: Number of specifiers stamped
    """
    stamped = 0
    for js_file in directory.rglob("*.js"):
        try:
            text = js_file.read_text(encoding="utf-8")
            new_text, count = _JS_IMPORT_SPECIFIER_RE.subn(
                rf"\g<1>\g<2>?v={version}\g<3>", text
            )
            if count:
                js_file.write_text(new_text, encoding="utf-8")
                stamped += count
        except OSError as e:
            _LOGGER.warning("Could not stamp imports in %s: %s", js_file, e)
    return stamped


def _frontend_assets_hash() -> str:
    """Content hash of the JS/CSS assets deployed under ``/local/ramses_extras``.

    Appended to the manifest version as the cache-bust key, so any
    deployed file change picked up at startup produces fresh ``?v=``
    URLs and browsers drop stale modules — without a version bump.

    :return: First 8 hex chars of the assets digest
    """
    digest = hashlib.sha256()
    for root in (
        INTEGRATION_DIR / "framework" / "www",
        INTEGRATION_DIR / "features",
    ):
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix in (".js", ".css"):
                digest.update(str(path.relative_to(INTEGRATION_DIR)).encode())
                try:
                    digest.update(path.read_bytes())
                except OSError:
                    continue
    return digest.hexdigest()[:8]


async def async_get_integration_version(hass: HomeAssistant) -> str:
    """Get the integration version with caching.

    Returns ``<manifest version>-<assets hash>`` — the hash suffix makes
    every ``?v=`` cache-bust key (bootstrap resource URL, stamped import
    specifiers, ``window.ramsesExtras.version``) change whenever the
    deployed frontend files change.

    :param hass: Home Assistant instance

    :return: Integration version string (e.g., "0.12.0-a1b2c3d4")
    """
    data = hass.data.setdefault(DOMAIN, {})
    cached_version = data.get("_integration_version")
    if isinstance(cached_version, str) and cached_version and cached_version != "0.0.0":
        return cached_version

    try:
        integration = await async_get_integration(hass, DOMAIN)
        version = integration.manifest.get("version")
        if isinstance(version, str) and version:
            version = f"{version}-{await asyncio.to_thread(_frontend_assets_hash)}"
            data["_integration_version"] = version
            return version
    except Exception:
        pass

    # Only set to 0.0.0 if we don't have a cached version
    # This prevents version reset during integration reloads
    if not cached_version:
        data["_integration_version"] = "0.0.0"
    return cached_version or "0.0.0"


async def discover_card_features() -> list[dict[str, Any]]:
    """Discover features that have deployable www assets.

    Scans the features directory for subdirectories containing www folders.
    A feature qualifies when its www folder contains JavaScript files
    (Lovelace cards) or other static assets (.svg, .css, .png, .woff2)
    meant to be served from /local/ramses_extras/features/<name>/.

    :return: List of dictionaries containing feature information and file paths
    """
    features_dir = INTEGRATION_DIR / "features"
    card_features: list[dict[str, Any]] = []

    if not features_dir.exists():
        return []

    def _do_discovery() -> None:
        for feature_path in features_dir.iterdir():
            if not feature_path.is_dir():
                continue

            www_dir = feature_path / "www" / feature_path.name
            if not www_dir.exists() or not any(www_dir.iterdir()):
                continue

            js_files = list(www_dir.glob("*.js"))

            card_features.append(
                {
                    "feature_name": feature_path.name,
                    "source_dir": www_dir,
                    "js_files": [f.name for f in js_files],
                }
            )

    await asyncio.to_thread(_do_discovery)
    return card_features


async def cleanup_old_card_deployments(
    hass: HomeAssistant,
    current_version: str,
    card_features: list[dict[str, Any]],
) -> None:
    """Clean up old versioned card deployments.

    Removes all old versioned directories (v0.x.x format) since we now use
    a stable deployment path without version directories.

    :param hass: Home Assistant instance
    :param current_version: Current integration version (kept for compatibility)
    :param card_features: List of discovered card features
    """
    root_dir = Path(hass.config.config_dir) / "www" / "ramses_extras"
    if not root_dir.exists():
        return

    def _do_cleanup() -> None:
        # Remove all old versioned directories (v0.x.x format)
        for entry in root_dir.iterdir():
            if not entry.is_dir():
                continue
            if entry.name.startswith("v") and entry.name[1:2].isdigit():
                _LOGGER.info(f"Removing old versioned deployment: {entry.name}")
                shutil.rmtree(entry, ignore_errors=True)

    await asyncio.to_thread(_do_cleanup)


async def copy_all_card_files(
    hass: HomeAssistant, card_features: list[dict[str, Any]]
) -> None:
    """Copy all card files to stable deployment directory.

    Copies JavaScript files for all discovered card features to the
    stable www directory structure.

    :param hass: Home Assistant instance
    :param card_features: List of discovered card features
    """
    try:
        _LOGGER.info("Starting unconditional card files copy process...")

        version = await async_get_integration_version(hass)

        for card_feature in card_features:
            feature_name = card_feature["feature_name"]
            source_dir: Path = card_feature["source_dir"]
            destination_dir = DEPLOYMENT_PATHS.get_destination_features_path(
                hass.config.config_dir,
                feature_name,
                version,
            )

            if source_dir.exists():
                destination_dir.mkdir(parents=True, exist_ok=True)

                await asyncio.to_thread(
                    shutil.copytree,
                    source_dir,
                    destination_dir,
                    dirs_exist_ok=True,
                )
                _LOGGER.info("Card file copied: %s -> %s", source_dir, destination_dir)

                stamped = await asyncio.to_thread(
                    _stamp_js_import_versions, destination_dir, version
                )
                _LOGGER.debug(
                    "Stamped %d import specifiers in %s", stamped, destination_dir
                )
            else:
                _LOGGER.warning("Card source directory not found: %s", source_dir)

        _LOGGER.info("All card files copy process complete")

    except Exception as e:
        _LOGGER.error("Failed to copy card files: %s", e)
        import traceback

        _LOGGER.debug("Full traceback: %s", traceback.format_exc())


async def copy_helper_files(hass: HomeAssistant) -> None:
    """Copy helper files to the stable deployment directory.

    Copies shared helper JavaScript files that are used by all cards
    to the stable helpers directory.

    :param hass: Home Assistant instance
    """
    try:
        _LOGGER.info("Starting helper files copy process...")

        version = await async_get_integration_version(hass)

        source_www_dir = INTEGRATION_DIR / "framework" / "www"
        destination_helpers_dir = DEPLOYMENT_PATHS.get_destination_helpers_path(
            hass.config.config_dir,
            version,
        )

        _LOGGER.info("Source www directory: %s", source_www_dir)
        _LOGGER.info("Destination helpers directory: %s", destination_helpers_dir)
        _LOGGER.info("Source directory exists: %s", source_www_dir.exists())

        if not source_www_dir.exists():
            _LOGGER.warning("Helper files directory not found: %s", source_www_dir)
            return

        destination_helpers_dir.mkdir(parents=True, exist_ok=True)
        _LOGGER.info("Created directory: %s", destination_helpers_dir)

        # Copy all .js files from www root to helpers directory
        js_files: list[Path] = await hass.async_add_executor_job(
            lambda: list(source_www_dir.glob("*.js"))
        )
        for js_file in js_files:
            dest_file = destination_helpers_dir / js_file.name
            await asyncio.to_thread(shutil.copy2, js_file, dest_file)
            _LOGGER.debug("Copied %s to %s", js_file.name, dest_file)

        # Copy helpers subdirectory if it exists
        source_helpers_subdir = source_www_dir / "helpers"
        if source_helpers_subdir.exists():
            dest_helpers_subdir = destination_helpers_dir / "helpers"
            await asyncio.to_thread(
                shutil.copytree,
                source_helpers_subdir,
                dest_helpers_subdir,
                dirs_exist_ok=True,
            )
            _LOGGER.debug("Copied helpers subdirectory")

        stamped = await asyncio.to_thread(
            _stamp_js_import_versions, destination_helpers_dir, version
        )
        _LOGGER.debug(
            "Stamped %d import specifiers in %s", stamped, destination_helpers_dir
        )

        _LOGGER.info("Helper files copied successfully")

    except Exception as e:
        _LOGGER.error("Failed to copy helper files: %s", e)
        import traceback

        _LOGGER.debug("Full traceback: %s", traceback.format_exc())


def _feature_frontend_resources(
    hass: HomeAssistant, entry: ConfigEntry | None
) -> list[str]:
    """Collect Lovelace resource URLs declared by enabled features.

    Features may declare extra module resources via
    ``FEATURE_DEFINITION["frontend_resources"]`` — e.g. floorplan_helper's
    Floorplan Studio provider plugin. They must go through CardRegistry so
    its legacy-resource cleanup keeps them instead of purging them.

    :param hass: Home Assistant instance
    :param entry: Configuration entry (enabled-feature source)
    :return: ``/local/...`` resource URLs from enabled features
    """
    enabled = get_enabled_features_dict(
        hass, entry, include_default=False, prefer_hass_data=False
    )
    urls: list[str] = []
    for name, is_enabled in enabled.items():
        if not is_enabled:
            continue
        try:
            module = importlib.import_module(
                f"custom_components.ramses_extras.features.{name}.const"
            )
        except ImportError:
            continue
        definition = getattr(module, "FEATURE_DEFINITION", None)
        if not isinstance(definition, dict):
            continue
        resources = definition.get("frontend_resources")
        if isinstance(resources, list):
            urls.extend(u for u in resources if isinstance(u, str))
    return urls


async def register_cards(hass: HomeAssistant, entry: ConfigEntry | None = None) -> None:
    """Register cards with Home Assistant's Lovelace system.

    Uses the CardRegistry to register the bootstrap resource that
    enables dynamic card loading, plus any extra module resources
    enabled features declare via ``frontend_resources``.

    :param hass: Home Assistant instance
    :param entry: Configuration entry (enabled-feature source)
    """
    try:
        _LOGGER.info("Starting feature-centric CardRegistry registration")

        version = await async_get_integration_version(hass)

        registry = CardRegistry(hass)
        cards = [registry.bootstrap_resource(version)]
        for url in _feature_frontend_resources(hass, entry):
            cards.append(
                LovelaceCard(
                    type=url.rsplit("/", 1)[-1].removesuffix(".js"),
                    resource_path=f"{url}?v={version}",
                    name=f"Ramses Extras ({url.rsplit('/', 1)[-1]})",
                )
            )
        await registry.register(cards)

        _LOGGER.info("Feature-centric CardRegistry registration complete")

    except Exception as e:
        _LOGGER.error("CardRegistry registration failed: %s", e)
        _LOGGER.warning("Continuing integration startup without card registration")


async def expose_feature_config_to_frontend(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> None:
    """Expose feature configuration to the frontend.

    Creates a JavaScript file with feature configuration, debug settings,
    and version information that can be accessed by Lovelace cards.

    :param hass: Home Assistant instance
    :param entry: Configuration entry
    """
    try:
        _LOGGER.info("Exposing feature configuration to frontend...")

        enabled_features = get_enabled_features_dict(
            hass,
            entry,
            include_default=False,
            prefer_hass_data=False,
        )

        frontend_log_level_raw = entry.options.get("frontend_log_level")
        if isinstance(frontend_log_level_raw, str) and frontend_log_level_raw:
            frontend_log_level = frontend_log_level_raw
        else:
            frontend_log_level = (
                "debug" if bool(entry.options.get("debug_mode")) else "info"
            )

        debug_mode = frontend_log_level == "debug"

        log_level = entry.options.get("log_level")
        if not isinstance(log_level, str) or not log_level:
            log_level = "info"

        version = await async_get_integration_version(hass)

        import json

        js_enabled_features = json.dumps(enabled_features, indent=2)
        js_debug_mode = json.dumps(debug_mode)
        js_log_level = json.dumps(log_level)
        js_frontend_log_level = json.dumps(frontend_log_level)

        options_payload: dict[str, Any] = {}
        default_poll_ms = entry.options.get("ramses_debugger_default_poll_ms")
        if isinstance(default_poll_ms, int):
            options_payload["ramses_debugger_default_poll_ms"] = int(default_poll_ms)
        js_options = json.dumps(options_payload, indent=2)

        console_log = (
            f"if (window.ramsesExtras.debug === true) "
            f"console.log('Ramses Extras features loaded (v{version}):', "
            "window.ramsesExtras.features);"
        )

        js_content = f"""// Ramses Extras Feature Configuration
// Auto-generated during integration setup
window.ramsesExtras = window.ramsesExtras || {{}};
window.ramsesExtras.version = \"{version}\";
window.ramsesExtras.features = {js_enabled_features};
window.ramsesExtras.debug = {js_debug_mode};
window.ramsesExtras.frontendLogLevel = {js_frontend_log_level};
window.ramsesExtras.logLevel = {js_log_level};
window.ramsesExtras.options = {js_options};

// Log feature configuration for debugging
{console_log}
"""

        destination_helpers_dir = DEPLOYMENT_PATHS.get_destination_helpers_path(
            hass.config.config_dir,
            version,
        )
        feature_config_file = destination_helpers_dir / "ramses-extras-features.js"

        # Safety net: skip the disk write if the file content is unchanged.
        # This protects flash/memory-stick storage from unnecessary writes
        # when the caller's guard didn't catch a no-op update.
        def _write_if_changed() -> bool:
            try:
                existing = feature_config_file.read_text(encoding="utf-8")
            except OSError:
                existing = None
            if existing == js_content:
                return False
            # Write via a temp file + atomic rename so a browser fetch
            # can never observe a truncated features file mid-write.
            tmp_file = feature_config_file.with_name(feature_config_file.name + ".tmp")
            tmp_file.write_text(js_content, encoding="utf-8")
            os.replace(tmp_file, feature_config_file)
            return True

        written = await asyncio.to_thread(_write_if_changed)

        if written:
            _LOGGER.info(
                "Feature configuration exposed to frontend: %s", feature_config_file
            )
        else:
            _LOGGER.debug(
                "Frontend config file unchanged, skipped write: %s",
                feature_config_file,
            )

    except Exception as e:
        _LOGGER.error("Failed to expose feature configuration to frontend: %s", e)
        import traceback

        _LOGGER.debug("Full traceback: %s", traceback.format_exc())


async def setup_card_files_and_config(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Set up all card files and configuration.

    Orchestrates the complete card setup process:
    1. Discover card features
    2. Copy helper files
    3. Register cards
    4. Clean up old deployments
    5. Copy card files
    6. Expose configuration to frontend

    :param hass: Home Assistant instance
    :param entry: Configuration entry

    :raises Exception: If card setup fails
    """
    try:
        _LOGGER.info("Setting up card files and configuration")

        card_features = await discover_card_features()

        await copy_helper_files(hass)

        await register_cards(hass, entry)

        version = await async_get_integration_version(hass)
        await cleanup_old_card_deployments(hass, version, card_features)

        await copy_all_card_files(hass, card_features)

        await expose_feature_config_to_frontend(hass, entry)

        # Signal frontend to reload only after all card files and features.js
        # are fully written - prevents the browser from fetching a missing or
        # stale ramses-extras-features.js and showing "Feature Disabled".
        hass.bus.async_fire("ramses_extras_card_refresh")

        _LOGGER.info("Card files and configuration setup complete")

    except Exception as e:
        _LOGGER.error("Card files and config setup failed: %s", e)
        raise
