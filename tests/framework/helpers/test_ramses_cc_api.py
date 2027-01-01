"""Tests for the access to ramses_cc, with and without its public API."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.ramses_extras.framework.helpers import ramses_cc_api

HELPERS = [
    ("get_device", ("32:000001",)),
    ("get_options", ()),
    ("get_schema", ()),
    ("get_devices", ()),
    ("get_zones", ()),
    ("get_entities", ()),
    ("get_registry_devices", ()),
    ("get_removed_device_ids", ()),
    ("get_active_hgi_id", ()),
    ("get_pool_status", ()),
    ("get_main_tcs_id", ()),
    ("is_client_ready", ()),
]


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Stand in for custom_components.ramses_cc.api."""
    fake = MagicMock()
    monkeypatch.setattr(ramses_cc_api, "_api", fake)
    return fake


@pytest.mark.parametrize(("helper", "args"), HELPERS)
def test_uses_the_api(api: MagicMock, helper: str, args: tuple[str, ...]) -> None:
    coordinator = MagicMock()

    result = getattr(ramses_cc_api, helper)(coordinator, *args)

    getattr(api, helper).assert_called_once_with(coordinator, *args)
    if helper != "is_client_ready":
        assert result is getattr(api, helper).return_value


def test_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ramses_cc_api, "_api", None)
    registry = SimpleNamespace(device_by_id={"32:000001": "fan"})
    coordinator = MagicMock()
    coordinator.client = SimpleNamespace(
        tcs=SimpleNamespace(id="01:000001"), device_registry=registry
    )
    coordinator.entry.options = {"schema": {"a": 1}}
    coordinator.options = {"schema": {}}

    assert ramses_cc_api.is_client_ready(coordinator)
    assert ramses_cc_api.get_main_tcs_id(coordinator) == "01:000001"
    assert ramses_cc_api.get_registry_devices(coordinator) == {"32:000001": "fan"}
    assert ramses_cc_api.get_schema(coordinator) == {"a": 1}
    assert ramses_cc_api.get_options(coordinator) == {"schema": {}}
    assert ramses_cc_api.get_registry_devices(None) == {}
    assert ramses_cc_api.get_options(None) == {}


def test_coordinator_with_and_without_the_api(
    api: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    hass = MagicMock()
    assert ramses_cc_api.get_coordinator(hass) is api.get_coordinator.return_value

    monkeypatch.setattr(ramses_cc_api, "_api", None)
    coordinator = SimpleNamespace(client=None)
    hass.config_entries.async_entries.return_value = [
        SimpleNamespace(runtime_data=coordinator)
    ]
    assert ramses_cc_api.get_coordinator(hass) is coordinator
    assert ramses_cc_api.get_ready_coordinator(hass) is None


async def test_runtime_schema(api: MagicMock) -> None:
    api.get_runtime_schema = AsyncMock(return_value={"main_tcs": None})

    assert await ramses_cc_api.async_get_runtime_schema(None) == {}
    schema = await ramses_cc_api.async_get_runtime_schema(MagicMock())
    assert schema == {"main_tcs": None}
