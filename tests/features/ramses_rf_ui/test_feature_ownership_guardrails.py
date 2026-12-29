"""Guardrails against feature-owned knowledge returning to the RF UI shell."""

from pathlib import Path

from custom_components.ramses_extras.const import ALWAYS_ON_FEATURES, AVAILABLE_FEATURES

RF_UI_ROOT = (
    Path(__file__).parents[3]
    / "custom_components"
    / "ramses_extras"
    / "features"
    / "ramses_rf_ui"
)
SOURCE_SUFFIXES = {".py", ".js"}


def test_shell_does_not_name_switchable_features() -> None:
    """The RF UI shell consumes feature manifests, never feature-id literals."""
    forbidden = sorted(set(AVAILABLE_FEATURES) - set(ALWAYS_ON_FEATURES))
    violations = []
    for path in RF_UI_ROOT.rglob("*"):
        if path.suffix not in SOURCE_SUFFIXES or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for feature_id in forbidden:
            if feature_id in text:
                violations.append(f"{path.relative_to(RF_UI_ROOT)}: {feature_id}")
    assert violations == []


def test_shell_does_not_know_feature_internal_demand_encoding() -> None:
    """Feature-owned automation internals stay outside shell rendering."""
    violations = []
    for path in RF_UI_ROOT.rglob("*"):
        if path.suffix not in SOURCE_SUFFIXES or "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "humidity_overrun" in text:
            violations.append(f"{path.relative_to(RF_UI_ROOT)}: humidity_overrun")
    assert violations == []
