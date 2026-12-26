"""Tests for the set_area_enabled websocket command."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from custom_components.ramses_extras.features.sensor_control.websocket_commands import (
    ws_set_area_enabled,
)

DEVICE = "32:153289"
SLUG = "32_153289"


def _hass_with_areas(areas: list[dict[str, Any]]) -> Any:
    """A hass whose config entry holds the given area sensor config."""
    options = {
        "sensor_control": {
            "devices": {SLUG: {"area_sensors": areas}},
        }
    }
    entry = SimpleNamespace(options=options)
    updated: list[dict[str, Any]] = []

    def _update_entry(e: Any, *, options: dict[str, Any], **kw: Any) -> bool:
        e.options = options
        updated.append(options)
        return True

    tasks: list[Any] = []

    def _bg_task(coro: Any, *a: Any, **kw: Any) -> Any:
        import asyncio

        task = asyncio.ensure_future(coro)
        tasks.append(task)
        return task

    hass = SimpleNamespace(
        data={"ramses_extras": {"config_entry": entry}},
        config_entries=SimpleNamespace(async_update_entry=_update_entry),
        async_create_background_task=_bg_task,
    )
    hass._test_updated = updated  # type: ignore[attr-defined]
    hass._test_tasks = tasks  # type: ignore[attr-defined]
    return hass


async def _settle(hass: Any) -> None:
    """Let the background tasks the async_response decorator made finish."""
    import asyncio

    if hass._test_tasks:  # type: ignore[attr-defined]
        await asyncio.gather(*hass._test_tasks, return_exceptions=True)  # type: ignore[attr-defined]


class _Conn:
    def __init__(self, *, admin: bool = True) -> None:
        self.results: list[dict[str, Any]] = []
        self.errors: list[tuple[str, str]] = []
        self.user = SimpleNamespace(is_admin=admin)

    def send_result(self, mid: int, payload: Any = None) -> None:
        self.results.append(payload or {})

    def send_error(self, mid: int, code: str, message: str) -> None:
        self.errors.append((code, message))


AREAS = [
    {"area_id": "potstal", "enabled": True, "temperature_entity": "sensor.t"},
    {"area_id": "eetkamer", "enabled": False, "temperature_entity": "sensor.t2"},
]


@pytest.mark.asyncio
async def test_set_area_enabled_disables_and_enables() -> None:
    hass = _hass_with_areas([dict(a) for a in AREAS])
    conn = _Conn()
    ws_set_area_enabled(
        hass,
        conn,
        {"id": 1, "device_id": DEVICE, "area_id": "potstal", "enabled": False},
    )
    await _settle(hass)
    assert conn.results[0]["success"] is True
    # Persisting writes the legacy shape: area_sensors keyed by device slug.
    areas = hass._test_updated[-1]["sensor_control"]["area_sensors"][SLUG]  # type: ignore[attr-defined]
    assert areas[0]["enabled"] is False
    assert areas[1]["enabled"] is False  # untouched value preserved

    conn2 = _Conn()
    ws_set_area_enabled(
        hass,
        conn2,
        {"id": 2, "device_id": DEVICE, "area_id": "eetkamer", "enabled": True},
    )
    await _settle(hass)
    areas = hass._test_updated[-1]["sensor_control"]["area_sensors"][SLUG]  # type: ignore[attr-defined]
    assert areas[1]["enabled"] is True


@pytest.mark.asyncio
async def test_set_area_enabled_unknown_area_errors() -> None:
    hass = _hass_with_areas([dict(a) for a in AREAS])
    conn = _Conn()
    ws_set_area_enabled(
        hass, conn, {"id": 1, "device_id": DEVICE, "area_id": "nope", "enabled": False}
    )
    await _settle(hass)
    assert conn.errors and conn.errors[0][0] == "area_not_found"
    assert not hass._test_updated  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_set_area_enabled_requires_ids() -> None:
    hass = _hass_with_areas([])
    conn = _Conn()
    ws_set_area_enabled(
        hass, conn, {"id": 1, "device_id": "", "area_id": "x", "enabled": True}
    )
    await _settle(hass)
    assert conn.errors[0][0] == "missing_device_id"


@pytest.mark.asyncio
async def test_set_area_enabled_rejects_non_admin() -> None:
    hass = _hass_with_areas([dict(a) for a in AREAS])
    conn = _Conn(admin=False)
    # require_admin raises before the handler body runs.
    with pytest.raises(Exception):  # noqa: B017 — HA raises its own unauthorized error
        ws_set_area_enabled(
            hass,
            conn,
            {"id": 1, "device_id": DEVICE, "area_id": "potstal", "enabled": False},
        )
    await _settle(hass)
    assert not hass._test_updated  # type: ignore[attr-defined]
    assert not conn.results
