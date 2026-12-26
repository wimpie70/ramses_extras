"""RAMSES RF UI - What must be accepted before a device can be.

ramses_cc puts an accepted device under the controller it hears it with
now, or under its main controller when it does not or when that one is
not in the schema.  It does not check the order, so the panel does: the
gateway (HGI) first, then a controller, then the heating devices of that
controller.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any, Final

from .const import SZ_MAIN_TCS

SZ_OWNER: Final = "_owner"
SZ_DISABLED: Final = "_disabled"
SZ_SKIPPED: Final = "_skipped"
SZ_REMOVED_FROM_POOL: Final = "_removed_from_pool"
HGI_PREFIX: Final = "18:"
# What ramses_rf calls a gateway whose id it does not know yet.
PLACEHOLDER_HGI: Final = "18:000730"
CONTROLLER_PREFIXES: Final = ("01:", "23:")
ACCEPTED: Final = "accepted"


def accepted_in_schema(schema: Mapping[str, Any], dev_id: str) -> bool:
    """Return whether the schema holds a device as one of ours.

    Only with an ``_owner`` of its own: an entry without one is not an
    accepted device (ramses_cc writes the owner when it accepts).

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param dev_id: The device to look up.
    :type dev_id: str
    :returns: True for an accepted device.
    :rtype: bool
    """
    entry = schema.get(dev_id)
    if not isinstance(entry, dict):
        return False
    if entry.get(SZ_DISABLED) is True or entry.get(SZ_SKIPPED) is True:
        return False
    owner, root = entry.get(SZ_OWNER), schema.get(SZ_OWNER)
    if not (isinstance(owner, str) and owner):
        return False
    # A device of another owner is blocked, not accepted.
    return not isinstance(root, str) or owner == root


def accepted_roles(
    schema: Mapping[str, Any],
    entries: Iterable[Mapping[str, Any]] = (),
) -> dict[str, bool]:
    """Return whether a gateway and a controller have been accepted.

    The passive scan decides for a device it lists: its status is what
    the table shows.  The schema decides for one the scan does not list.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param entries: The passive scan entries.
    :type entries: Iterable[Mapping[str, Any]]
    :returns: ``hgi`` and ``controller``, each True once accepted.
    :rtype: dict[str, bool]
    """
    status: dict[str, Any] = {}
    for entry in entries:
        if entry.get("device_id"):
            status[str(entry["device_id"])] = entry.get("status")

    def accepted(dev_id: str) -> bool:
        if dev_id in status:
            return bool(status[dev_id] == ACCEPTED)
        return accepted_in_schema(schema, dev_id)

    ids = {k for k in schema if isinstance(k, str)} | set(status)
    return {
        "hgi": any(i.startswith(HGI_PREFIX) and accepted(i) for i in ids),
        "controller": any(
            i.startswith(CONTROLLER_PREFIXES) and "_" not in i and accepted(i)
            for i in ids
        ),
    }


def schema_controllers(schema: Mapping[str, Any]) -> list[str]:
    """Return the controllers a device can be put under.

    As ramses_cc's own rule: each one the schema has an entry of, whether
    it is accepted or not.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :returns: The controller ids, in schema order.
    :rtype: list[str]
    """
    return [
        dev_id
        for dev_id in schema
        if isinstance(dev_id, str) and dev_id.startswith(CONTROLLER_PREFIXES)
    ]


def main_controller(schema: Mapping[str, Any], running: str | None) -> str | None:
    """Return the controller ramses_cc puts a device under when in doubt.

    That is when the scan does not have the device with a controller now,
    as after a restart, until the device is heard again.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param running: The main controller ramses_rf uses now, if known.
    :type running: str | None
    :returns: The controller id, None when there is none.
    :rtype: str | None
    """
    main = schema.get(SZ_MAIN_TCS)
    return main if isinstance(main, str) and main else running


def _active_gateways(
    schema: Mapping[str, Any],
) -> Iterator[tuple[str, Mapping[str, Any]]]:
    """Yield each gateway (HGI) entry of the schema that is in use.

    A gateway that is disabled or skipped is left out.
    """
    for dev_id, entry in schema.items():
        if not (isinstance(dev_id, str) and dev_id.startswith(HGI_PREFIX)):
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get(SZ_DISABLED) is True or entry.get(SZ_SKIPPED) is True:
            continue
        yield dev_id, entry


def root_owner(schema: Mapping[str, Any]) -> str:
    """Return the schema's own owner, ``me`` when it has none.

    ramses_cc treats a missing root ``_owner`` as ``me`` throughout;
    the panel mirrors that.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :returns: The effective root owner name.
    :rtype: str
    """
    root = schema.get(SZ_OWNER)
    return root if isinstance(root, str) and root else "me"


def owner_choices(schema: Mapping[str, Any]) -> list[str]:
    """Return the owner names a device can be accepted with.

    The schema's own owner first — it is the default, as ramses_cc
    stamps it on accepts — then the distinct owners of the active
    gateways that differ from it
    (https://github.com/ramses-rf/ramses_cc/issues/1482).

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :returns: The distinct names, the default first.
    :rtype: list[str]
    """
    names = [root_owner(schema)]
    for _, entry in _active_gateways(schema):
        owner = entry.get(SZ_OWNER)
        if isinstance(owner, str) and owner and owner not in names:
            names.append(owner)
    return names


def foreign_gateways(schema: Mapping[str, Any]) -> list[dict[str, str]]:
    """Return the gateways ramses_cc treats as another owner's.

    A gateway whose ``_owner`` is not the schema's own owner is left out
    of the gateway pool; with no other gateway there is no radio and the
    scan sees no devices.  Not one taken out of the pool by hand: its
    owner is not why it is left out.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :returns: ``{"id", "owner"}`` for each, in schema order.
    :rtype: list[dict[str, str]]
    """
    root = root_owner(schema)
    found: list[dict[str, str]] = []
    for dev_id, entry in _active_gateways(schema):
        if entry.get(SZ_REMOVED_FROM_POOL):
            continue
        owner = entry.get(SZ_OWNER)
        if isinstance(owner, str) and owner and owner != root:
            found.append({"id": dev_id, "owner": owner})
    return found


def has_other_gateway(
    schema: Mapping[str, Any],
    running: Iterable[str | None] = (),
) -> bool:
    """Return whether there is a gateway besides those of another owner.

    One without an owner counts too: ramses_cc listens with it until it
    is accepted.  So does one that is running but not in the schema yet.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :param running: The gateways ramses_rf uses now, as far as known.
    :type running: Iterable[str | None]
    :returns: True when devices can still be detected.
    :rtype: bool
    """
    foreign = {gateway["id"] for gateway in foreign_gateways(schema)}
    ids = {
        dev_id
        for dev_id, entry in _active_gateways(schema)
        if not entry.get(SZ_REMOVED_FROM_POOL)
    }
    ids.update(i for i in running if i and i not in schema)
    return bool(ids - foreign - {PLACEHOLDER_HGI})


def adoptable_owners(schema: Mapping[str, Any]) -> list[str]:
    """Return the gateway owners that can be the whole schema's owner.

    That is so when everything was saved under another name than the
    schema's own: no device has the schema's own owner, and a device
    that is not a gateway has the same owner as the gateway.  In any
    other case the gateway alone has the wrong owner, or it is a
    neighbour's (https://github.com/wimpie70/ramses_extras/issues/427).

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :returns: The distinct names, in schema order.
    :rtype: list[str]
    """
    owners = {
        dev_id: entry.get(SZ_OWNER)
        for dev_id, entry in schema.items()
        if isinstance(dev_id, str) and isinstance(entry, dict)
    }
    if root_owner(schema) in owners.values():
        return []
    used = {o for i, o in owners.items() if not i.startswith(HGI_PREFIX)}
    names = [gateway["owner"] for gateway in foreign_gateways(schema)]
    return [name for name in dict.fromkeys(names) if name in used]
