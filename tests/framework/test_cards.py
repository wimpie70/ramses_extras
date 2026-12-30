"""Tests for cards setup helpers."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.ramses_extras.const import DOMAIN
from custom_components.ramses_extras.framework.setup import cards


@pytest.mark.asyncio
async def test_async_get_integration_version_uses_cache(hass) -> None:
    hass.data.setdefault(DOMAIN, {})["_integration_version"] = "1.2.3"

    with patch(
        "custom_components.ramses_extras.framework.setup.cards.async_get_integration"
    ) as get_int:
        version = await cards.async_get_integration_version(hass)

    assert version == "1.2.3"
    get_int.assert_not_called()


@pytest.mark.asyncio
async def test_async_get_integration_version_hashes_assets_off_loop(hass) -> None:
    """The frontend asset scan must not run on the event-loop thread."""
    hass.data[DOMAIN] = {}
    integration = MagicMock()
    integration.manifest = {"version": "2.0.0"}
    loop_thread = threading.get_ident()
    hash_threads: list[int] = []

    def assets_hash() -> str:
        hash_threads.append(threading.get_ident())
        return "abc12345"

    with (
        patch(
            "custom_components.ramses_extras.framework.setup.cards.async_get_integration",
            return_value=integration,
        ),
        patch(
            "custom_components.ramses_extras.framework.setup.cards._frontend_assets_hash",
            side_effect=assets_hash,
        ),
    ):
        version = await cards.async_get_integration_version(hass)

    assert version == "2.0.0-abc12345"
    assert hash_threads
    assert hash_threads[0] != loop_thread


@pytest.mark.asyncio
async def test_async_get_integration_version_fallback(hass) -> None:
    with patch(
        "custom_components.ramses_extras.framework.setup.cards.async_get_integration",
        side_effect=RuntimeError("boom"),
    ):
        version = await cards.async_get_integration_version(hass)

    assert version == "0.0.0"
    assert hass.data[DOMAIN]["_integration_version"] == "0.0.0"


@pytest.mark.asyncio
async def test_discover_card_features_no_features_dir(tmp_path) -> None:
    # point integration dir to temporary location without features
    original_dir = cards.INTEGRATION_DIR
    cards.INTEGRATION_DIR = tmp_path
    try:
        features = await cards.discover_card_features()
    finally:
        cards.INTEGRATION_DIR = original_dir

    assert features == []


@pytest.mark.asyncio
async def test_discover_card_features_skips_non_directory(tmp_path) -> None:
    """Test discover_card_features skips non-directory entries."""
    original_dir = cards.INTEGRATION_DIR
    features_dir = tmp_path / "features"
    features_dir.mkdir()
    (features_dir / "file.txt").write_text("test")
    cards.INTEGRATION_DIR = tmp_path
    try:
        features = await cards.discover_card_features()
    finally:
        cards.INTEGRATION_DIR = original_dir
    assert features == []


@pytest.mark.asyncio
async def test_discover_card_features_skips_missing_www_dir(tmp_path) -> None:
    """Test discover_card_features skips features without www directory."""
    original_dir = cards.INTEGRATION_DIR
    features_dir = tmp_path / "features"
    features_dir.mkdir()
    feature_dir = features_dir / "test_feature"
    feature_dir.mkdir()
    cards.INTEGRATION_DIR = tmp_path
    try:
        features = await cards.discover_card_features()
    finally:
        cards.INTEGRATION_DIR = original_dir
    assert features == []


@pytest.mark.asyncio
async def test_discover_card_features_skips_empty_www_dir(tmp_path) -> None:
    """Test discover_card_features skips features with empty www directory."""
    original_dir = cards.INTEGRATION_DIR
    features_dir = tmp_path / "features"
    features_dir.mkdir()
    feature_dir = features_dir / "test_feature"
    feature_dir.mkdir()
    www_dir = feature_dir / "www" / "test_feature"
    www_dir.mkdir(parents=True)
    cards.INTEGRATION_DIR = tmp_path
    try:
        features = await cards.discover_card_features()
    finally:
        cards.INTEGRATION_DIR = original_dir
    assert features == []


@pytest.mark.asyncio
async def test_cleanup_old_card_deployments_missing_root(hass, tmp_path) -> None:
    hass.config.config_dir = tmp_path
    # ensure no exception when www/ramses_extras missing
    await cards.cleanup_old_card_deployments(hass, "1.0.0", [])


@pytest.mark.asyncio
async def test_cleanup_old_card_deployments_removes_old_versions(
    hass, tmp_path
) -> None:
    hass.config.config_dir = tmp_path
    root = Path(tmp_path) / "www" / "ramses_extras"
    dirs = [root / "v1.0.0", root / "v0.9.0", root / "v2.0.0"]
    for p in dirs:
        p.mkdir(parents=True, exist_ok=True)

    await cards.cleanup_old_card_deployments(hass, "1.0.0", [])

    # All versioned directories should be removed when using stable paths
    assert not any(p.exists() for p in dirs)


@pytest.mark.asyncio
async def test_cleanup_old_card_deployments_skips_files(hass, tmp_path) -> None:
    """Test cleanup skips non-directory entries."""
    hass.config.config_dir = tmp_path
    root = Path(tmp_path) / "www" / "ramses_extras"
    root.mkdir(parents=True, exist_ok=True)
    (root / "file.txt").write_text("test")

    await cards.cleanup_old_card_deployments(hass, "1.0.0", [])

    # File should not be removed
    assert (root / "file.txt").exists()


@pytest.mark.asyncio
async def test_copy_helper_files_missing_source(hass, tmp_path, caplog) -> None:
    hass.config.config_dir = tmp_path

    caplog.set_level("WARNING")

    with patch(
        "custom_components.ramses_extras.framework.setup.cards.INTEGRATION_DIR",
        tmp_path / "nope",
    ):
        await cards.copy_helper_files(hass)

    assert any(
        "Helper files directory not found" in msg for msg in caplog.text.splitlines()
    )


@pytest.mark.asyncio
async def test_expose_feature_config_to_frontend_writes_file(hass, tmp_path) -> None:
    hass.config.config_dir = tmp_path

    entry = MagicMock()
    entry.options = {"debug_mode": True, "log_level": "info"}

    with patch(
        "custom_components.ramses_extras.framework.setup.cards.async_get_integration_version",
        return_value="1.0.0",
    ):
        dest_helpers = tmp_path / "www" / "ramses_extras" / "helpers"
        dest_helpers.mkdir(parents=True, exist_ok=True)
        await cards.expose_feature_config_to_frontend(hass, entry)

    dest = dest_helpers / "ramses-extras-features.js"
    assert dest.exists()
    content = dest.read_text()
    assert "window.ramsesExtras" in content


@pytest.mark.asyncio
async def test_register_cards_handles_error(hass, caplog) -> None:
    caplog.set_level("ERROR")

    with patch(
        "custom_components.ramses_extras.framework.setup.cards.CardRegistry.register",
        new=AsyncMock(side_effect=RuntimeError("fail")),
    ):
        await cards.register_cards(hass)

    assert any(
        "CardRegistry registration failed" in msg for msg in caplog.text.splitlines()
    )


@pytest.mark.asyncio
async def test_register_cards_includes_feature_resources(hass) -> None:
    """Enabled features' frontend_resources register alongside the bootstrap."""
    with (
        patch(
            "custom_components.ramses_extras.framework.setup.cards.async_get_integration_version",
            return_value="1.0.0",
        ),
        patch(
            "custom_components.ramses_extras.framework.setup.cards.get_enabled_features_dict",
            return_value={"floorplan_helper": True, "no_such_feature": True},
        ),
        patch(
            "custom_components.ramses_extras.framework.setup.cards.CardRegistry"
        ) as mock_registry_class,
    ):
        mock_registry = mock_registry_class.return_value
        mock_registry.register = AsyncMock()

        await cards.register_cards(hass)

        registered = mock_registry.register.await_args.args[0]
        paths = [c.resource_path for c in registered]
        assert (
            "/local/ramses_extras/features/floorplan_helper/"
            "ramses-studio-provider.js?v=1.0.0" in paths
        )


@pytest.mark.asyncio
async def test_copy_all_card_files_missing_source(hass, tmp_path, caplog) -> None:
    hass.config.config_dir = tmp_path

    caplog.set_level("WARNING")

    card_features = [
        {"feature_name": "foo", "source_dir": tmp_path / "nope"},
    ]

    with patch(
        "custom_components.ramses_extras.framework.setup.cards.async_get_integration_version",
        return_value="1.0.0",
    ):
        await cards.copy_all_card_files(hass, card_features)

    assert any(
        "Card source directory not found" in msg for msg in caplog.text.splitlines()
    )


@pytest.mark.asyncio
async def test_copy_all_card_files_copy_error_logs(hass, tmp_path, caplog) -> None:
    hass.config.config_dir = tmp_path

    caplog.set_level("ERROR")

    src = tmp_path / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "file.js").write_text("// test")

    card_features = [
        {"feature_name": "foo", "source_dir": src},
    ]

    with (
        patch(
            "custom_components.ramses_extras.framework.setup.cards.async_get_integration_version",
            return_value="1.0.0",
        ),
        patch(
            "custom_components.ramses_extras.framework.setup.cards.shutil.copytree",
            side_effect=RuntimeError("boom"),
        ),
    ):
        await cards.copy_all_card_files(hass, card_features)

    assert any("Failed to copy card files" in msg for msg in caplog.text.splitlines())


@pytest.mark.asyncio
async def test_discover_card_features_discovers_features(tmp_path) -> None:
    """Test discover_card_features discovers card features with JS files."""
    # Create test structure
    features_dir = tmp_path / "custom_components" / "ramses_extras" / "features"
    features_dir.mkdir(parents=True)

    # Create a feature with www directory and JS file
    feature_dir = features_dir / "test_feature"
    feature_dir.mkdir()
    www_dir = feature_dir / "www" / "test_feature"
    www_dir.mkdir(parents=True)
    js_file = www_dir / "test.js"
    js_file.write_text("// test js")

    # Mock INTEGRATION_DIR to point to our test structure
    original_dir = cards.INTEGRATION_DIR
    cards.INTEGRATION_DIR = tmp_path / "custom_components" / "ramses_extras"
    try:
        features = await cards.discover_card_features()
    finally:
        cards.INTEGRATION_DIR = original_dir

    assert len(features) == 1
    assert features[0]["feature_name"] == "test_feature"
    assert features[0]["source_dir"] == www_dir
    assert "test.js" in features[0]["js_files"]


@pytest.mark.asyncio
async def test_cleanup_old_card_deployments_skips_current_version(
    hass, tmp_path
) -> None:
    """Test cleanup leaves non-version directories intact."""
    hass.config.config_dir = tmp_path
    root = Path(tmp_path) / "www" / "ramses_extras"
    helpers = root / "helpers"
    helpers.mkdir(parents=True)
    (helpers / "file.txt").write_text("content")

    await cards.cleanup_old_card_deployments(hass, "1.0.0", [])

    # Stable helpers directory should still exist
    assert helpers.exists()
    assert (helpers / "file.txt").exists()


@pytest.mark.asyncio
async def test_expose_feature_config_with_poll_ms_option(hass, tmp_path) -> None:
    """Test expose_feature_config_to_frontend includes poll_ms option."""
    hass.config.config_dir = tmp_path

    entry = MagicMock()
    entry.options = {
        "debug_mode": False,
        "log_level": "info",
        "ramses_debugger_default_poll_ms": 5000,
    }

    with patch(
        "custom_components.ramses_extras.framework.setup.cards.async_get_integration_version",
        return_value="1.0.0",
    ):
        dest_helpers = tmp_path / "www" / "ramses_extras" / "helpers"
        dest_helpers.mkdir(parents=True, exist_ok=True)
        await cards.expose_feature_config_to_frontend(hass, entry)

    dest = dest_helpers / "ramses-extras-features.js"
    assert dest.exists()
    content = dest.read_text()
    assert '"ramses_debugger_default_poll_ms": 5000' in content


def test_stamp_js_import_versions_stamps_relative_imports(tmp_path) -> None:
    card_dir = tmp_path / "card"
    (card_dir / "templates").mkdir(parents=True)
    (card_dir / "card.js").write_text(
        "import { a } from '../../helpers/logger.js';\n"
        "import './editor.js';\n"
        "const m = await import('./dyn.js');\n"
        "export { b } from './templates/barrel.js';\n"
        "import { c } from 'https://unpkg.com/lib.js';\n"
        "import { d } from 'lit';\n"
        "const p = './plain-string.js';\n"
    )
    (card_dir / "templates" / "barrel.js").write_text(
        "export { e } from './top-section.js';\n"
    )

    stamped = cards._stamp_js_import_versions(card_dir, "1.2.3")

    assert stamped == 5
    content = (card_dir / "card.js").read_text()
    assert "from '../../helpers/logger.js?v=1.2.3'" in content
    assert "import './editor.js?v=1.2.3'" in content
    assert "import('./dyn.js?v=1.2.3')" in content
    assert "from './templates/barrel.js?v=1.2.3'" in content
    assert "unpkg.com/lib.js'" in content
    assert "from 'lit'" in content
    assert "'./plain-string.js'" in content
    barrel = (card_dir / "templates" / "barrel.js").read_text()
    assert "from './top-section.js?v=1.2.3'" in barrel


def test_stamp_js_import_versions_idempotent_and_clean(tmp_path) -> None:
    card_dir = tmp_path / "card"
    card_dir.mkdir()
    no_imports = card_dir / "plain.js"
    no_imports.write_text("const x = 1;\n")

    assert cards._stamp_js_import_versions(card_dir, "1.2.3") == 0
    assert no_imports.read_text() == "const x = 1;\n"

    (card_dir / "has.js").write_text("import { a } from './a.js';\n")
    assert cards._stamp_js_import_versions(card_dir, "1.2.3") == 1
    # Source files are re-copied unstamped on each deploy, but re-running on
    # already-stamped output must not double-stamp.
    assert cards._stamp_js_import_versions(card_dir, "1.2.3") == 0
    assert (card_dir / "has.js").read_text() == "import { a } from './a.js?v=1.2.3';\n"
