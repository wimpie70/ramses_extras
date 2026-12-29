# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The Ramses Debugger contribution to the systems tree.

Only what is counted anyway, so it can go with each systems tree: the
messages by the traffic collector of the debugger, the problems by the
log of Home Assistant (Settings → System → Logs).

:platform: Home Assistant
:feature: Ramses Debugger systems-tree contribution
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Final, cast

from ...const import DOMAIN as EXTRAS_DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

DEBUGGER_FEATURE_ID: Final = "ramses_debugger"

# Where the ``system_log`` integration keeps its records.
SYSTEM_LOG: Final = "system_log"

# The loggers of RAMSES RF and of Ramses Extras, with all under them.
LOGGERS: Final[tuple[str, ...]] = (
    "custom_components.ramses_cc",
    "custom_components.ramses_extras",
    "ramses_rf",
    "ramses_tx",
)


def _is_ours(name: str) -> bool:
    """Return whether a logger is one of RAMSES RF or Ramses Extras."""
    return any(name == ours or name.startswith(f"{ours}.") for ours in LOGGERS)


def _problems(data: Mapping[str, Any]) -> Counter[str] | None:
    """Count the problems in the log by level, None without a log.

    A problem that was logged many times is one, as on the page of Home
    Assistant, and is gone when the user clears it there.
    """
    if (log := data.get(SYSTEM_LOG)) is None:
        return None
    # A copy: other threads add records.
    records = list(log.records.values())
    return Counter(record.level for record in records if _is_ours(record.name))


def _messages(data: Mapping[str, Any]) -> int | None:
    """Return how many messages the debugger has seen, None if unknown."""
    debugger = data.get(EXTRAS_DOMAIN, {}).get(DEBUGGER_FEATURE_ID, {})
    if (collector := debugger.get("traffic_collector")) is None:
        return None
    return int(collector.get_stats(limit=0)["total_count"])


def debugger_status(data: Mapping[str, Any]) -> dict[str, int | None]:
    """Return the counts for the debugger, None for what is not known.

    :param data: ``hass.data``
    """
    problems = _problems(data)
    return {
        "errors": None
        if problems is None
        else problems["ERROR"] + problems["CRITICAL"],
        "warnings": None if problems is None else problems["WARNING"],
        "messages": _messages(data),
    }


def systems_tree_status(hass: HomeAssistant) -> dict[str, dict[str, int | None]]:
    """Return this feature's contribution to the panel systems tree.

    The systems tree must not lose every feature contribution because one
    optional counter source has an unexpected shape.  Historically the
    panel degraded this contribution to an empty object; keep that
    feature-owned behaviour at the provider boundary.
    """
    try:
        status = debugger_status(cast(Mapping[str, Any], hass.data))
    except Exception:  # noqa: BLE001 - one bad counter must not break the tree
        status = {}
    return {"debugger": status}
