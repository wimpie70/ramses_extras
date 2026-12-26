# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""What the Ramses Extras panel says of the Ramses Debugger.

Only what is counted anyway, so it can go with each systems tree: the
messages by the traffic collector of the debugger, the problems by the
log of Home Assistant (Settings → System → Logs).

:platform: Home Assistant
:feature: RAMSES RF UI debugger status
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any, Final

from ...const import DOMAIN as EXTRAS_DOMAIN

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
