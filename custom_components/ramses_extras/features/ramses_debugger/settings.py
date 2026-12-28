# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""The settings of the Ramses Debugger feature."""

from __future__ import annotations

from typing import Final

from ...framework.helpers.config.settings import Section, Setting

# Used when the feature starts, not while it runs.
_AT_START: Final = "Used from the next start of Home Assistant."

SECTION: Final = Section(
    step_id="feature_ramses_debugger",
    sentences=(
        "The traffic and the packet log are refreshed every "
        "{ramses_debugger_default_poll_ms}.",
        "Of the messages, the last {ramses_debugger_buffer_max_global} are kept: "
        "up to {ramses_debugger_buffer_max_per_flow} between two devices, for "
        "{ramses_debugger_buffer_max_flows} of such pairs.",
        "The traffic is counted for {ramses_debugger_max_flows} pairs of devices.",
        "The log is read from {ramses_debugger_log_path}, and the packet log from "
        "{ramses_debugger_packet_log_path}.",
        "What was read is used again for {ramses_debugger_cache_ttl_ms}, up to "
        "{ramses_debugger_cache_max_entries} answers.",
    ),
    settings=(
        Setting(
            key="ramses_debugger_log_path",
            name="Log file",
            default=lambda hass, _: hass.config.path("home-assistant.log"),
            help=(
                "The whole path. Home Assistant OS has no such file: there the "
                "log comes from the Supervisor."
            ),
        ),
        Setting(
            key="ramses_debugger_packet_log_path",
            name="Packet log",
            default="",
            empty="where RAMSES RF writes it",
            help="A file or a folder. Leave it empty to find it by itself.",
        ),
        Setting(
            key="ramses_debugger_cache_ttl_ms",
            name="Answers used again for",
            default=1000,
            minimum=0,
            maximum=30_000,
            common=(0, 500, 1000, 5000),
            unit="s",
            factor=1000,
            help="So that two pages that ask the same do not read it twice.",
        ),
        Setting(
            key="ramses_debugger_cache_max_entries",
            name="Answers kept",
            default=256,
            minimum=1,
            maximum=10_000,
            common=(64, 256, 1024),
            help=_AT_START,
        ),
        Setting(
            key="ramses_debugger_max_flows",
            name="Pairs of devices counted",
            default=2000,
            minimum=1,
            maximum=50_000,
            common=(500, 2000, 10_000),
            help=_AT_START,
        ),
        Setting(
            key="ramses_debugger_buffer_max_global",
            name="Messages kept",
            default=5000,
            minimum=1,
            maximum=200_000,
            common=(1000, 5000, 20_000, 50_000),
            help=f"More messages take more memory. {_AT_START}",
        ),
        Setting(
            key="ramses_debugger_buffer_max_per_flow",
            name="Messages kept of each pair",
            default=500,
            minimum=1,
            maximum=50_000,
            common=(100, 500, 2000),
            help=_AT_START,
        ),
        Setting(
            key="ramses_debugger_buffer_max_flows",
            name="Pairs of devices with messages",
            default=2000,
            minimum=1,
            maximum=50_000,
            common=(500, 2000, 10_000),
            help=_AT_START,
        ),
        Setting(
            key="ramses_debugger_default_poll_ms",
            name="Refreshed every",
            default=1000,
            minimum=250,
            maximum=60_000,
            common=(1000, 2000, 5000, 10_000),
            unit="s",
            factor=1000,
            help="Less than 1 second counts as 1 second.",
        ),
    ),
)
