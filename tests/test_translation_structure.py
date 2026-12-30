"""Structural parity tests for the root integration translations."""

import json
from pathlib import Path


def _leaf_paths(node: object, path: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    """Return the key paths of all leaf values in a nested mapping."""
    if not isinstance(node, dict):
        return {path}
    return {
        leaf for key, value in node.items() for leaf in _leaf_paths(value, (*path, key))
    }


def test_root_translation_key_structure_matches() -> None:
    """Test that Dutch and English root translations have the same shape."""
    translations = (
        Path(__file__).parents[1]
        / "custom_components"
        / "ramses_extras"
        / "translations"
    )
    english = json.loads((translations / "en.json").read_text(encoding="utf-8"))
    dutch = json.loads((translations / "nl.json").read_text(encoding="utf-8"))

    english_paths = _leaf_paths(english)
    dutch_paths = _leaf_paths(dutch)

    missing = {".".join(path) for path in sorted(english_paths - dutch_paths)}
    extra = {".".join(path) for path in sorted(dutch_paths - english_paths)}
    assert missing == set()
    assert extra == set()
