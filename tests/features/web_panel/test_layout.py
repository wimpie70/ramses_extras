"""Tests for the saved zone order (web_panel layout)."""

from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.ramses_extras.features.web_panel import (
    layout as layout_mod,
)
from custom_components.ramses_extras.features.web_panel.layout import (
    PanelLayout,
    sort_zones,
)


def test_sort_zones_saved_order_first_then_by_index() -> None:
    # Arrange
    zones = [{"index": i} for i in ("00", "01", "02", "03")]

    # Act
    ordered = sort_zones(zones, ["02", "00"])

    # Assert: saved ones first, the others after by index
    assert [z["index"] for z in ordered] == ["02", "00", "01", "03"]


async def test_layout_loads_and_saves_zone_order() -> None:
    # Arrange
    store = MagicMock()
    saved = {"zone_order": {"01:1": ["03", "01"]}}
    store.async_load = AsyncMock(return_value=saved)
    store.async_save = AsyncMock()
    with patch.object(layout_mod, "Store", return_value=store):
        layout = PanelLayout(MagicMock())

        # Act
        await layout.async_load()
        await layout.async_set_zone_order("01:2", ["00"])

    # Assert
    assert layout.zone_order == {"01:1": ["03", "01"], "01:2": ["00"]}
    store.async_save.assert_awaited_once_with(
        {"zone_order": {"01:1": ["03", "01"], "01:2": ["00"]}}
    )
