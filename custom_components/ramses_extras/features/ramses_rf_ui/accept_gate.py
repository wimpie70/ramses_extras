"""RAMSES RF UI - What must be accepted before a device can be.

ramses_cc puts an accepted device under its main controller and does
not check the order, so the panel does: the gateway (HGI) first, then
a controller, then the heating devices of that controller.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any, Final

SZ_OWNER: Final = "_owner"
SZ_DISABLED: Final = "_disabled"
SZ_SKIPPED: Final = "_skipped"
HGI_PREFIX: Final = "18:"
CONTROLLER_PREFIXES: Final = ("01:", "23:")
ACCEPTED: Final = "accepted"


def _accepted_in_schema(schema: Mapping[str, Any], dev_id: str) -> bool:
    """Return whether the schema holds a device as one of ours.

    Only with an ``_owner`` of its own: an entry without one is not an
    accepted device (ramses_cc writes the owner when it accepts).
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
        return _accepted_in_schema(schema, dev_id)

    ids = {k for k in schema if isinstance(k, str)} | set(status)
    return {
        "hgi": any(i.startswith(HGI_PREFIX) and accepted(i) for i in ids),
        "controller": any(
            i.startswith(CONTROLLER_PREFIXES) and "_" not in i and accepted(i)
            for i in ids
        ),
    }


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


def owner_choices(schema: Mapping[str, Any]) -> list[str]:
    """Return the owner names a device can be accepted with.

    The owners of the gateways in the schema, the first gateway's first:
    that one is the default.  Without a gateway owner, the schema's own
    owner, else ``me`` (ramses_cc's default).

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :returns: The distinct names, the default first.
    :rtype: list[str]
    """
    names: list[str] = []
    for _, entry in _active_gateways(schema):
        owner = entry.get(SZ_OWNER)
        if isinstance(owner, str) and owner and owner not in names:
            names.append(owner)
    if names:
        return names
    root = schema.get(SZ_OWNER)
    return [root] if isinstance(root, str) and root else ["me"]


def foreign_gateways(schema: Mapping[str, Any]) -> list[dict[str, str]]:
    """Return the gateways ramses_cc treats as another owner's.

    A gateway whose ``_owner`` is not the schema's own owner is left out
    of the gateway pool; with no other gateway there is no radio and the
    scan sees no devices.

    :param schema: The ramses_cc system schema.
    :type schema: Mapping[str, Any]
    :returns: ``{"id", "owner"}`` for each, in schema order.
    :rtype: list[dict[str, str]]
    """
    root = schema.get(SZ_OWNER)
    if not (isinstance(root, str) and root):
        return []
    found: list[dict[str, str]] = []
    for dev_id, entry in _active_gateways(schema):
        owner = entry.get(SZ_OWNER)
        if isinstance(owner, str) and owner and owner != root:
            found.append({"id": dev_id, "owner": owner})
    return found
