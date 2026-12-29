"""Tests for admin enforcement helpers for sensitive services."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import Context, ServiceCall
from homeassistant.exceptions import UnknownUser

from custom_components.ramses_extras.const import DOMAIN
from custom_components.ramses_extras.framework.helpers.service.auth import (
    RamsesExtrasAdminRequiredError,
    admin_guarded_service,
    async_verify_service_admin,
)

SERVICE = "device_simulator_inject_message"


def _hass_with_user(user: object | None) -> MagicMock:
    """Return a mock hass whose auth lookup returns the supplied user."""
    hass = MagicMock()
    hass.auth.async_get_user = AsyncMock(return_value=user)
    return hass


def _service_call(hass: MagicMock, user_id: str | None = None) -> ServiceCall:
    """Return a service call with the supplied user context."""
    return ServiceCall(
        hass,
        DOMAIN,
        SERVICE,
        {},
        context=Context(user_id=user_id),
    )


@pytest.mark.asyncio
async def test_system_context_is_allowed_without_user_lookup() -> None:
    """Automation and internal calls have no user id and remain allowed."""
    # Arrange
    hass = _hass_with_user(None)
    call = _service_call(hass)

    # Act
    await async_verify_service_admin(call)

    # Assert
    hass.auth.async_get_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_admin_user_is_allowed() -> None:
    """Admin users pass the service admin check."""
    # Arrange
    hass = _hass_with_user(SimpleNamespace(is_admin=True))
    call = _service_call(hass, "admin-user")

    # Act / Assert: no exception
    await async_verify_service_admin(call)


@pytest.mark.asyncio
async def test_non_admin_user_is_rejected() -> None:
    """Normal users cannot call a guarded sensitive service."""
    # Arrange
    hass = _hass_with_user(SimpleNamespace(is_admin=False))
    call = _service_call(hass, "normal-user")

    # Act / Assert
    with pytest.raises(RamsesExtrasAdminRequiredError) as err:
        await async_verify_service_admin(call)

    assert str(err.value) == (
        f"Administrator privileges are required to call {DOMAIN}.{SERVICE}."
    )
    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == "service_admin_required"
    assert err.value.translation_placeholders == {"service": f"{DOMAIN}.{SERVICE}"}


@pytest.mark.asyncio
async def test_unknown_user_is_rejected() -> None:
    """A user id that no longer exists is rejected."""
    # Arrange
    hass = _hass_with_user(None)
    call = _service_call(hass, "missing-user")

    # Act / Assert
    with pytest.raises(UnknownUser):
        await async_verify_service_admin(call)


@pytest.mark.asyncio
async def test_guard_rejects_non_admin_before_handler() -> None:
    """The wrapped handler is not invoked for a normal user."""
    # Arrange
    hass = _hass_with_user(SimpleNamespace(is_admin=False))
    handler = AsyncMock(return_value={"success": True})
    guarded = admin_guarded_service(handler)

    # Act / Assert
    with pytest.raises(RamsesExtrasAdminRequiredError):
        await guarded(_service_call(hass, "normal-user"))

    handler.assert_not_awaited()


@pytest.mark.asyncio
async def test_guard_allows_admin_and_preserves_result() -> None:
    """The wrapped handler runs normally for an administrator."""
    # Arrange
    hass = _hass_with_user(SimpleNamespace(is_admin=True))
    handler = AsyncMock(return_value={"success": True})
    guarded = admin_guarded_service(handler)

    # Act
    result = await guarded(_service_call(hass, "admin-user"))

    # Assert
    assert result == {"success": True}
    handler.assert_awaited_once()
