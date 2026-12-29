"""Admin enforcement helpers for sensitive Ramses Extras services."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from functools import wraps
from typing import Any

from homeassistant.core import Context, ServiceCall
from homeassistant.exceptions import HomeAssistantError, Unauthorized, UnknownUser

from ....const import DOMAIN


class RamsesExtrasAdminRequiredError(Unauthorized):
    """Raised when a non-admin user calls a sensitive service."""

    def __init__(self, context: Context, service_name: str) -> None:
        """Initialise the error with the service call context."""
        HomeAssistantError.__init__(
            self,
            f"Administrator privileges are required to call {service_name}.",
            translation_domain=DOMAIN,
            translation_key="service_admin_required",
            translation_placeholders={"service": service_name},
        )
        self.context = context
        self.user_id = context.user_id
        self.entity_id = None
        self.config_entry_id = None
        self.perm_category = None
        self.permission = None


async def async_verify_service_admin(call: ServiceCall) -> None:
    """Verify that a user-originated service call is made by an admin.

    Calls without a user id are system or automation calls and remain allowed.
    This asymmetry is deliberate: interactive websocket/REST calls carry a
    user id, while automations and internal integration calls normally do not.
    """
    user_id = call.context.user_id
    if user_id is None:
        return

    user = await call.hass.auth.async_get_user(user_id)
    if user is None:
        raise UnknownUser(context=call.context)
    if user.is_admin:
        return

    service_name = f"{DOMAIN}.{call.service}"
    raise RamsesExtrasAdminRequiredError(call.context, service_name)


def admin_guarded_service[R](
    handler: Callable[[ServiceCall], Coroutine[Any, Any, R]],
) -> Callable[[ServiceCall], Coroutine[Any, Any, R]]:
    """Wrap a sensitive service handler with runtime admin enforcement."""

    @wraps(handler)
    async def _guarded_handler(call: ServiceCall) -> R:
        await async_verify_service_admin(call)
        return await handler(call)

    return _guarded_handler
