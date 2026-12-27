"""Tests for the Log tab when there is no log file, as on Home Assistant OS."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import aiohttp
import pytest
from aiohasupervisor import SupervisorClient

from custom_components.ramses_extras.const import DOMAIN
from custom_components.ramses_extras.features.ramses_debugger import (
    supervisor_log,
    websocket_commands,
)

CC = "[custom_components.ramses_cc.coordinator]"


def _entry(second: int, text: str) -> str:
    return f"2026-12-27 12:00:{second:02}.000 ERROR (MainThread) {text}"


class _Connection:
    """A connection that keeps the answers."""

    def __init__(self, *, is_admin: bool = True) -> None:
        self.user = SimpleNamespace(is_admin=is_admin)
        self.errors: list[tuple[str, str]] = []
        self.result: dict[str, Any] = {}

    def send_error(self, msg_id: int, code: str, message: str) -> None:
        self.errors.append((code, message))

    def send_result(self, msg_id: int, payload: dict[str, Any]) -> None:
        self.result = payload


async def _ask(hass, command: str, connection=None, **msg: Any) -> _Connection:
    """Give a command of the Log tab and return the connection."""
    connection = connection or _Connection()
    handler = getattr(websocket_commands, f"ws_log_{command}").__wrapped__
    await handler(hass, connection, {"id": 1, **msg})
    return connection


@pytest.fixture
def log_path(hass, tmp_path: Path) -> Path:
    """Return the path of the log file, which is not there."""
    path = tmp_path / "home-assistant.log"
    entry = MagicMock(
        options={
            "ramses_debugger_log_path": str(path),
            "ramses_debugger_cache_ttl_ms": 0,
        }
    )
    hass.data[DOMAIN] = {"config_entry": entry}
    return path


class _Supervisor:
    """The Supervisor, as the client of Home Assistant reaches it."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.headers: dict[str, str] = {}
        self.content = self
        self()

    def __call__(
        self,
        *lines: str,
        status: int = 200,
        error: Exception | None = None,
        read_error: Exception | None = None,
    ) -> None:
        """Set what it answers."""
        self._text = "".join(f"{line}\n" for line in lines)
        self.status, self._error, self._read_error = status, error, read_error

    async def request(self, method: str, url: object, **options: Any) -> _Supervisor:
        self.asked.append((f"{method} {url}", options))
        if self._error:
            raise self._error
        self._unread = self._text.encode()
        return self

    async def readany(self) -> bytes:
        if self._read_error:
            raise self._read_error
        part, self._unread = self._unread[:100], self._unread[100:]
        return part

    def close(self) -> None:
        """Close the answer."""


@pytest.fixture
def supervisor(hass, log_path, monkeypatch) -> _Supervisor:
    """Run Home Assistant under the Supervisor; call it to set the log."""
    hass.config.components.add("hassio")
    fake = _Supervisor()
    client = SupervisorClient(session=fake, unix_socket=Path("supervisor.sock"))
    monkeypatch.setattr(supervisor_log, "get_supervisor_client", lambda _: client)
    return fake


async def _file_ids(hass, connection=None) -> list[str]:
    result = (await _ask(hass, "list_files", connection)).result
    return [file["file_id"] for file in result["files"]]


async def test_supervisor_log_is_offered_first_without_a_log_file(
    hass, supervisor, log_path
) -> None:
    """The file from before an update is still there, but gets no new lines."""
    log_path.with_name("home-assistant.log.old").write_text("old\n", encoding="utf-8")
    assert await _file_ids(hass) == ["supervisor", "home-assistant.log.old"]


async def test_supervisor_log_is_not_offered_with_a_log_file(
    hass, supervisor, log_path
) -> None:
    """The user turned the file on."""
    log_path.write_text("new\n", encoding="utf-8")
    assert await _file_ids(hass) == ["home-assistant.log"]


async def test_no_supervisor_log_without_the_supervisor(hass, log_path) -> None:
    """In a container of its own there is nobody to ask."""
    assert await _file_ids(hass) == []
    asked = await _ask(hass, "get_tail", file_id="supervisor")
    assert asked.errors[0][0] == "file_not_allowed"


async def test_supervisor_log_is_only_for_who_may_see_it(hass, supervisor) -> None:
    """Home Assistant shows this log to its administrators only."""
    supervisor(_entry(1, f"{CC} one"))
    connection = _Connection(is_admin=False)
    assert await _file_ids(hass, connection) == []
    for command, msg in (
        ("get_tail", {}),
        ("search", {"query": "one"}),
        ("get_lines", {"start_line": 1, "end_line": 2}),
    ):
        asked = await _ask(
            hass, command, _Connection(is_admin=False), file_id="supervisor", **msg
        )
        assert asked.errors == [("unauthorized", "Unauthorized")]
        assert asked.result == {}
    assert len(supervisor.asked) == 0


async def test_only_entries_of_our_integrations_are_shown(hass, supervisor) -> None:
    """Whole entries, also of Home Assistant when the error went through one."""
    through_extras = [
        _entry(3, "[homeassistant.helpers.event] Error in a listener"),
        "Traceback (most recent call last):",
        '  File "/config/custom_components/ramses_extras/button.py", line 1',
        "KeyError: 'zone'",
    ]
    supervisor(
        '  File "/config/custom_components/ramses_cc/climate.py", line 1',
        "KeyError: 'the start of this one is not in the lines'",
        _entry(1, "[homeassistant.components.met] No weather"),
        "Traceback (most recent call last):",
        "TimeoutError",
        _entry(1, "[homeassistant.components.mqtt] No answer on RAMSES/GATEWAY"),
        _entry(2, "[ramses_tx.transport] Lost"),
        *through_extras,
        _entry(4, "[homeassistant.components.met] No weather again"),
    )
    asked = await _ask(hass, "get_tail", file_id="supervisor")

    assert asked.result["text"].splitlines() == [
        _entry(2, "[ramses_tx.transport] Lost"),
        *through_extras,
    ]
    assert (asked.result["start_line"], asked.result["end_line"]) == (1, 5)
    [(url, options)] = supervisor.asked
    assert url == "GET http://localhost/core/logs"
    assert options["params"] == {"lines": "10000", "no_colors": ""}
    # The token is deprecated: Home Assistant shows a repair when it is used
    assert "Authorization" not in options["headers"]


async def test_restarts_are_shown_when_asked_for(hass, supervisor) -> None:
    """A restart, a crash, and an end after which it is started again at once."""
    start = [
        "s6-rc: info: service s6rc-oneshot-runner: starting",
        "s6-rc: info: service legacy-services: starting",
        "s6-rc: info: service legacy-services successfully started",
    ]
    end = "INFO: Home Assistant Core finish process"
    supervisor(
        _entry(1, f"{CC} one"),
        "s6-rc: info: service legacy-services: stopping",
        f"[12:00:10] {end} exit code 0",
        "[12:00:10] INFO: Home Assistant Core service shutdown",
        *start,
        _entry(20, f"{CC} two"),
        f"[12:00:30] {end} exit code 256",
        f"[12:00:30] {end} received signal 11",
        *start,
        f"[12:00:40] {end} exit code 100",
        _entry(50, f"{CC} three"),
    )
    asked = await _ask(hass, "get_tail", file_id="supervisor")
    assert asked.result["text"].splitlines() == [
        _entry(1, f"{CC} one"),
        _entry(20, f"{CC} two"),
        _entry(50, f"{CC} three"),
    ]

    asked = await _ask(hass, "get_tail", file_id="supervisor_restarts", held=True)
    assert len(supervisor.asked) == 1
    assert (asked.result["start_line"], asked.result["end_line"]) == (1, 9)
    assert asked.result["text"].splitlines() == [
        _entry(1, f"{CC} one"),
        "===== Home Assistant stopped at 12:00:10 (exit code 0) =====",
        "===== Home Assistant started =====",
        _entry(20, f"{CC} two"),
        "===== Home Assistant stopped at 12:00:30 (received signal 11) =====",
        "===== Home Assistant started =====",
        "===== Home Assistant stopped at 12:00:40 (exit code 100) =====",
        "===== Home Assistant started =====",
        _entry(50, f"{CC} three"),
    ]


async def test_search_result_is_extended_with_its_own_lines(hass, supervisor) -> None:
    """Also when new lines came and the oldest are not in the log any more."""
    lines = [_entry(second, f"{CC} line {second}") for second in range(20)]
    supervisor(*lines[:12])
    found = await _ask(
        hass, "search", file_id="supervisor", query="line 8", before=1, after=0
    )
    [block] = found.result["blocks"]
    assert block["lines"] == lines[7:9]

    supervisor(*lines[4:])
    tail = await _ask(hass, "get_tail", file_id="supervisor", max_lines=2)
    assert (tail.result["start_line"], tail.result["end_line"]) == (19, 20)
    more = await _ask(
        hass,
        "get_lines",
        file_id="supervisor",
        start_line=block["end_line"] + 1,
        end_line=block["end_line"] + 2,
    )
    assert more.result["lines"] == lines[9:11]
    again = await _ask(
        hass, "search", file_id="supervisor", query="line 8", before=9, after=0
    )
    [longer] = again.result["blocks"]
    assert longer["lines"] == lines[4:9]
    assert (longer["start_line"], longer["end_line"]) == (5, block["end_line"])
    gone = await _ask(hass, "get_lines", file_id="supervisor", start_line=1, end_line=3)
    assert gone.result["lines"] == []


async def test_same_error_again_does_not_change_the_numbers(hass, supervisor) -> None:
    """The lines of a traceback have no time, so they are not enough."""
    error = ["Traceback (most recent call last):", "KeyError: 'zone'"]
    first, second = ([_entry(at, f"{CC} Error"), *error] for at in (1, 2))
    supervisor(*first)
    await _ask(hass, "get_tail", file_id="supervisor")
    supervisor(*first, *second)
    tail = await _ask(hass, "get_tail", file_id="supervisor")
    assert (tail.result["start_line"], tail.result["end_line"]) == (1, 6)


async def test_restarts_are_not_taken_for_one_another(hass, supervisor) -> None:
    """The line for a start has no time, so it is the same for each of them."""
    start = "s6-rc: info: service legacy-services: starting"
    one, two = _entry(1, f"{CC} one"), _entry(2, f"{CC} two")
    supervisor(start, one, start)
    await _ask(hass, "get_tail", file_id="supervisor_restarts")
    supervisor(start, one, start, two)
    tail = await _ask(hass, "get_tail", file_id="supervisor_restarts")
    assert (tail.result["start_line"], tail.result["end_line"]) == (1, 4)


async def test_all_lines_new_gives_new_numbers(hass, supervisor) -> None:
    """No line gets the number of another one."""
    supervisor(_entry(1, f"{CC} one"), _entry(2, f"{CC} two"))
    await _ask(hass, "get_tail", file_id="supervisor")
    supervisor(_entry(3, f"{CC} three"))
    tail = await _ask(hass, "get_tail", file_id="supervisor")
    assert (tail.result["start_line"], tail.result["end_line"]) == (3, 3)


async def test_moving_the_window_does_not_ask_the_supervisor(hass, supervisor) -> None:
    """Only the Tail button gets new lines."""
    lines = [_entry(second, f"{CC} line {second}") for second in range(6)]
    supervisor(*lines)
    msg = {"file_id": "supervisor", "max_lines": 2}
    await _ask(hass, "get_tail", **msg)
    moved = await _ask(hass, "get_tail", **msg, offset_lines=2, held=True)
    assert moved.result["text"].splitlines() == lines[2:4]
    assert (moved.result["start_line"], moved.result["end_line"]) == (3, 4)
    assert len(supervisor.asked) == 1

    await _ask(hass, "get_tail", **msg, offset_lines=2)
    assert len(supervisor.asked) == 2


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (
            {"status": 403},
            "The Supervisor did not give the log (SupervisorForbiddenError)",
        ),
        ({"error": TimeoutError()}, "The Supervisor did not give the log in time"),
        ({"read_error": TimeoutError()}, "The Supervisor did not give the log in time"),
        ({"error": aiohttp.ClientError()}, "The Supervisor cannot be reached"),
    ],
)
async def test_error_of_the_supervisor_is_told(
    hass, supervisor, answer, message
) -> None:
    """The tab can then say how to turn the file on."""
    supervisor(**answer)
    asked = await _ask(hass, "get_tail", file_id="supervisor")
    assert asked.errors == [("supervisor_log_failed", message)]
    assert supervisor_log.held_supervisor_log(hass, "supervisor") is None
