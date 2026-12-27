"""The log of our integrations on Home Assistant OS, from the Supervisor.

Under the Supervisor (Home Assistant OS) Home Assistant writes no log file,
unless the user turns that on.  The log is then only in the system journal,
where the log page of Home Assistant gets it through the Supervisor too.

The Supervisor cannot select by integration.  So the last lines are read, and
only the entries that name ramses_cc, its library or Ramses Extras are kept:
their own, and errors of Home Assistant that went through them.
"""

from __future__ import annotations

import os
import re

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.ramses_extras.const import DOMAIN

from .const import DOMAIN as RAMSES_DEBUGGER_DOMAIN
from .log_backend import LogSnapshot

SUPERVISOR_LOG_LINES = 10_000
SUPERVISOR_LOG_ID = "supervisor"
# The same log, with a line for each start and end of Home Assistant
SUPERVISOR_LOG_RESTARTS_ID = "supervisor_restarts"
SUPERVISOR_LOG_IDS = (SUPERVISOR_LOG_ID, SUPERVISOR_LOG_RESTARTS_ID)

_COLORS = re.compile(r"\x1b\[[0-9;]*m")
# An entry starts with its time; the lines of a traceback come after it
_ENTRY = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
_OURS = re.compile(r"ramses_(?:cc|extras|rf|tx)")
# Lines of the container Home Assistant runs in, not of Home Assistant itself
_CONTAINER = re.compile(r"s6-rc: |\[[\d:]+\] [A-Z]+: ")
_STARTED = "s6-rc: info: service legacy-services: starting"
# With 100 it is started again at once, with 256 the next line has the signal
_ENDED = re.compile(
    r"\[([\d:]+)\] INFO: Home Assistant Core finish process "
    r"(exit code (?!256)\d+|received signal \d+)"
)
# How the lines for a start and an end begin; the card looks for it too
_MARK = "===== Home Assistant "
# Enough lines to have one with a time in it: those of a traceback have none
# and come back with every same error.
_OVERLAP = 50


class SupervisorLogError(Exception):
    """The Supervisor did not give the log."""


def held_supervisor_log(hass: HomeAssistant, file_id: str) -> LogSnapshot | None:
    """Return the log as it was read last.

    :param hass: Home Assistant instance
    :param file_id: Which one of :data:`SUPERVISOR_LOG_IDS`
    :return: The lines, or None when they were not read yet
    """
    data = hass.data.get(DOMAIN, {}).get(RAMSES_DEBUGGER_DOMAIN, {})
    held = data.get("supervisor_log", {}).get(file_id)
    return held if isinstance(held, LogSnapshot) else None


async def read_supervisor_log(hass: HomeAssistant) -> dict[str, LogSnapshot]:
    """Read the last lines of the log and hold those of our integrations.

    :param hass: Home Assistant instance
    :return: The lines, for each of :data:`SUPERVISOR_LOG_IDS`
    :raises SupervisorLogError: When the Supervisor does not give them
    """
    try:
        async with async_get_clientsession(hass).get(
            f"http://{os.environ.get('SUPERVISOR', '')}/core/logs",
            params={"lines": str(SUPERVISOR_LOG_LINES), "no_colors": ""},
            headers={
                aiohttp.hdrs.AUTHORIZATION: (
                    f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}"
                )
            },
            timeout=aiohttp.ClientTimeout(total=60),
        ) as response:
            if response.status != 200:
                raise SupervisorLogError(
                    f"The Supervisor did not give the log (HTTP {response.status})"
                )
            text = await response.text(encoding="utf-8", errors="replace")
    except TimeoutError as err:
        raise SupervisorLogError("The Supervisor did not give the log in time") from err
    except aiohttp.ClientError as err:
        raise SupervisorLogError(f"The Supervisor cannot be reached: {err}") from err

    # An older Supervisor does not know no_colors
    entries = _entries(_COLORS.sub("", text).removesuffix("\n").split("\n"))
    logs = {}
    for file_id in SUPERVISOR_LOG_IDS:
        lines = [
            line
            for entry in entries
            if any(_OURS.search(part) for part in entry)
            or (file_id == SUPERVISOR_LOG_RESTARTS_ID and _is_restart(entry))
            for line in entry
        ]
        first_line = _first_line(held_supervisor_log(hass, file_id), lines)
        logs[file_id] = LogSnapshot(name=file_id, first_line=first_line, lines=lines)

    data = hass.data.setdefault(DOMAIN, {}).setdefault(RAMSES_DEBUGGER_DOMAIN, {})
    data["supervisor_log"] = logs
    return logs


def _entries(lines: list[str]) -> list[list[str]]:
    """Put the lines that belong together in one entry.

    What comes before the first entry is the end of one that was cut off.

    :param lines: The lines of the log
    :return: The entries, with one of its own for each start and end of Home
        Assistant
    """
    entries: list[list[str]] = []
    for line in lines:
        if _ENTRY.match(line):
            entries.append([line])
        elif _CONTAINER.match(line):
            # What comes next is not a part of the entry before it
            entries += [_restart(line), []]
        elif entries:
            entries[-1].append(line)
    return entries


def _is_restart(entry: list[str]) -> bool:
    return bool(entry) and entry[0].startswith(_MARK)


def _restart(line: str) -> list[str]:
    """Return what to show for a start or an end of Home Assistant.

    :param line: A line of the container
    :return: The lines to show, none when it is about something else
    """
    started = f"{_MARK}started ====="
    if line.startswith(_STARTED):
        return [started]
    if not (ended := _ENDED.match(line)):
        return []
    time, why = ended.groups()
    stopped = f"{_MARK}stopped at {time} ({why}) ====="
    return [stopped, started] if why == "exit code 100" else [stopped]


def _first_line(held: LogSnapshot | None, lines: list[str]) -> int:
    """Return the number of the first line, so that known lines keep theirs.

    A search result is extended by line number, also after the log grew.

    :param held: The log as it was read before
    :param lines: The log as it is now
    :return: The number of the first line
    """
    if held is None or not held.lines:
        return 1
    for end in range(len(lines), 0, -1):
        # Fewer lines when the oldest known ones are not in the log any more
        count = min(end, len(held.lines), _OVERLAP)
        if (
            lines[end - 1] == held.lines[-1]
            and lines[end - count : end] == held.lines[-count:]
        ):
            return held.last_line - end + 1
    return held.last_line + 1
