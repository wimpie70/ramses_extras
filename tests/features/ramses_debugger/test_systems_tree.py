"""Tests for the debugger feature's systems-tree contribution."""

import logging
from typing import Any
from unittest.mock import MagicMock

import pytest
from homeassistant.components.system_log import DedupStore, LogEntry

from custom_components.ramses_extras.features.ramses_debugger.systems_tree import (
    debugger_status,
    systems_tree_status,
)
from custom_components.ramses_extras.features.ramses_debugger.traffic_collector import (
    TrafficCollector,
)


class _Log:
    """The log handler of Home Assistant, with its real store."""

    def __init__(self, *lines: tuple[str, int, str]) -> None:
        self.records = DedupStore()
        for name, level, text in lines:
            record = logging.LogRecord(name, level, f"/{text}.py", 1, text, None, None)
            self.records.add_entry(LogEntry(record, None))


def _data(log: _Log | None = None, collector: Any = None) -> dict[str, Any]:
    data: dict[str, Any] = {} if log is None else {"system_log": log}
    if collector is not None:
        data["ramses_extras"] = {"ramses_debugger": {"traffic_collector": collector}}
    return data


def test_counts_the_problems_of_ramses_only() -> None:
    log = _Log(
        ("custom_components.ramses_cc.coordinator", logging.ERROR, "a"),
        ("custom_components.ramses_extras", logging.CRITICAL, "b"),
        ("ramses_tx.protocol", logging.WARNING, "c"),
        ("ramses_rf", logging.WARNING, "d"),
        ("ramses_rf.device", logging.WARNING, "e"),
        # Others, also with a name that looks like it.
        ("homeassistant.components.mqtt", logging.ERROR, "f"),
        ("custom_components.ramses_ccc", logging.ERROR, "g"),
        ("ramses_rfx.device", logging.WARNING, "h"),
    )
    assert debugger_status(_data(log)) == {
        "errors": 2,
        "warnings": 3,
        "messages": None,
    }


def test_a_problem_that_repeats_is_one() -> None:
    line = ("ramses_tx.protocol", logging.WARNING, "same")
    log = _Log(line, line, line)
    assert debugger_status(_data(log))["warnings"] == 1


def test_no_problems() -> None:
    status = debugger_status(_data(_Log()))
    assert (status["errors"], status["warnings"]) == (0, 0)


def test_nothing_is_known_without_a_log_and_a_collector() -> None:
    unknown = {"errors": None, "warnings": None, "messages": None}
    assert debugger_status({}) == unknown
    assert debugger_status({"ramses_extras": {"ramses_debugger": {}}}) == unknown


@pytest.mark.parametrize("count", [0, 3])
def test_messages_of_the_traffic_collector(count: int) -> None:
    collector = TrafficCollector(MagicMock())
    for _ in range(count):
        collector._ingest_message(
            {"src": "01:145038", "dst": "18:000001", "verb": "I", "code": "30C9"}
        )
    assert debugger_status(_data(collector=collector))["messages"] == count


def test_provider_wraps_the_counts_for_the_systems_tree() -> None:
    hass = MagicMock()
    hass.data = _data(_Log())
    assert systems_tree_status(hass) == {
        "debugger": {"errors": 0, "warnings": 0, "messages": None}
    }


def test_provider_keeps_the_historic_empty_fallback() -> None:
    hass = MagicMock()
    hass.data = {"system_log": object()}
    assert systems_tree_status(hass) == {"debugger": {}}
