"""Web Panel - How the panel arranges things, kept in Home Assistant.

For now the order of the zones of each controller on the Home view.  It
is the display order only: the zone numbers of the controller and the
ramses_cc schema are not changed.  Saved in Home Assistant's storage
(``.storage/ramses_extras_web_panel``), so every browser and the
dashboard card show the same order.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

STORE_KEY: Final = "ramses_extras_web_panel"
STORE_VERSION: Final = 1
DATA_KEY: Final = "ramses_extras_web_panel_layout"
SZ_ZONE_ORDER: Final = "zone_order"


class PanelLayout:
    """The saved arrangement of the panel."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the layout; it is empty until loaded.

        :param hass: Home Assistant instance.
        :type hass: HomeAssistant
        :rtype: None
        """
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORE_VERSION,
            STORE_KEY,
        )
        self.zone_order: dict[str, list[str]] = {}

    async def async_load(self) -> None:
        """Load the saved layout from Home Assistant's storage.

        Anything not in the expected shape is left out.

        :rtype: None
        """
        data = await self._store.async_load() or {}
        order = data.get(SZ_ZONE_ORDER)
        if isinstance(order, dict):
            self.zone_order = {
                str(ctl): [str(i) for i in idxs]
                for ctl, idxs in order.items()
                if isinstance(idxs, list)
            }

    async def async_set_zone_order(
        self, controller_id: str, order: Iterable[str]
    ) -> None:
        """Save the display order of the zones of a controller.

        :param controller_id: The controller.
        :type controller_id: str
        :param order: Its zone indexes, in display order.
        :type order: Iterable[str]
        :rtype: None
        """
        self.zone_order[controller_id] = [str(i) for i in order]
        await self._store.async_save({SZ_ZONE_ORDER: self.zone_order})


def get_layout(hass: HomeAssistant) -> PanelLayout | None:
    """Return the panel layout, if the feature is running.

    :param hass: Home Assistant instance.
    :type hass: HomeAssistant
    :returns: The layout, or None when the feature is not running.
    :rtype: PanelLayout | None
    """
    layout = hass.data.get(DATA_KEY)
    return layout if isinstance(layout, PanelLayout) else None


def sort_zones(
    zones: list[Mapping[str, Any]], order: Iterable[str]
) -> list[Mapping[str, Any]]:
    """Return zones in a saved order.

    Zones not in the saved order (new ones) follow, by index.

    :param zones: The zone nodes of a system (with ``index``).
    :type zones: list[Mapping[str, Any]]
    :param order: The saved zone indexes.
    :type order: Iterable[str]
    :returns: The same zones, in display order.
    :rtype: list[Mapping[str, Any]]
    """
    position = {idx: n for n, idx in enumerate(order)}
    return sorted(
        zones,
        key=lambda z: (position.get(z["index"], len(position)), z["index"]),
    )
