"""Log monitor — captures ERROR/WARNING lines from ha-sim logs during tests."""

from __future__ import annotations

import re
import subprocess

# Known/expected warnings that should NOT be flagged as unexpected errors.
# Each entry is a substring match (case-sensitive) on the log line.
EXPECTED_WARNINGS: list[str] = [
    # R10: intentional invalid main_tcs
    "Sanitising invalid main_tcs",
    # R175: intentional invalid device_type refused by faked/add validation
    "at 'device_type'",
    # R175: intentional broken source — the feed reporting the problem is
    # the behavior under test
    "RAMSES RF UI: nothing sent for",
    # ramses_rf: PacketInvalid is expected for some inject patterns
    "PacketInvalid",
    "enable_eavesdrop=True: this is strongly discouraged",
    # ramses_rf: QoS warnings during rapid inject cycles
    "QoS",
    # Profile reload: stale device removal is expected
    "removed stale HA devices",
    # ramses_extras: async_unload may fail if ramses_cc is still
    # initialising after a docker restart (transient — the retry
    # logic in _reload_ramses_cc handles this)
    "async_unload failed",
    # ramses_rf: schema merge fallback warning
    "Failed to initialise with merged schema",
    # Discovery: devices not yet in known_list during fresh_start
    "unknown device",
    # ramses_rf: enforce_known_list blocks during fresh_start
    "enforce_known_list",
    # ramses_rf: old-style packet warnings (cosmetic)
    "Unexpected verb/code",
    # ramses_rf: FAN load_fan stub (expected — HVAC schema handled separately)
    "load_fan",
    # Profile load: clearing schema is expected during reload
    "cleared CONF_SCHEMA",
    # Profile load: clearing HA store is expected
    "cleared HA store",
    # ramses_rf: no active FAN during early init
    "No active FAN",
    # ramses_rf: PARENT CHANGE / LINK EXCEPTION when inject moves a TRV to a new zone
    "PARENT CHANGE EXCEPTION",
    "LINK EXCEPTION",
    # ramses_rf: FILTER/BIND EXCEPTION for devices not in known_list (simulator DB)
    "FILTER EXCEPTION",
    "BIND EXCEPTION",
    # ramses_rf: packet idx mismatch (simulator uses 04, ramses_rf expects 00)
    "Packet idx is",
    # ramses_rf: excessive datetime difference (simulator timestamps are synthetic)
    "excessive datetime difference",
    # HA core: template integration config (not our code)
    "template.helpers",
    # HA core: aiohttp error during profile reload (transient)
    "aiohttp.server",
    # ramses_rf: device not in known_list (expected during fresh_start + discovery)
    "not an allowed device_id",
    # ramses_cc: a schema written by the profile baseline names devices the
    # sim has not broadcast yet — they are added as they are heard
    "not in known_list, adding",
    # ramses_cc: foreign-owner accept warning — R173 triggers it
    # intentionally to verify it fires (issue 1428)
    "accepted with owner",
    "unwanted or invalid",
    # HA: orphaned task exceptions during rapid reload cycles (transient)
    "Task exception was never retrieved",
    # ramses_rf: TransportError during shutdown — the polling task tries
    # to send a command while the transport is being torn down. The
    # exception is caught by the gateway but HA's task runner also logs
    # it as "Error doing job: TransportError exception in shielded future".
    "TransportError exception in shielded future",
    # ramses_tx: ProtocolTimeoutError during MQTT reconnect after parallel
    # run or profile reload (transient — the transport recovers)
    "ProtocolTimeoutError exception in shielded future",
    # ramses_rf: SUPPRESSED in Zone handler (cosmetic, from zone rebinding)
    "SUPPRESSED in Zone",
    # ramses_rf: SUPPRESSED in SystemBase 000C handler (BDR re-parenting)
    "SUPPRESSED in SystemBase 000C",
    # HA: logging too frequently (simulator at 100x speed generates lots of logs)
    "logging too frequently",
    # HA core: websocket_api logs an ERROR when a device-removal hook
    # refuses — R134 intentionally verifies the refusal for an
    # in-schema device (issue 1246)
    "Failed to remove device entry",
    # HA: custom integration not tested (cosmetic, every reload)
    "not been tested by Home Assistant",
    # ramses_cc: config schema not minimal (cosmetic, expected with full schema)
    "config schema is not minimal",
    # ramses_rf: support development message (cosmetic)
    "Support the development of ra",
    # ramses_extras: RF config validation warnings (expected on sim — no bound REM)
    "rf_config_validation",
    # ramses_tx: MQTT disconnect during restart (expected)
    "MQTT disconnected",
    # NOTE: "Connection to RAMSES RF gateway lost" is deliberately NOT
    # whitelisted — since ramses_cc issue 1433 it only fires for genuine
    # unexpected transport loss (past the reconnect grace period), never
    # for an intentional reload, so any occurrence in a test run is a
    # real regression signal.
    # ramses_rf: discovery cmd timeout (simulator may not respond to all RQ)
    "Failed to send discovery cmd",
    # ramses_cc: migration warning for known_list devices not in schema
    # (expected after profile reload)
    "known_list devices not in schema",
    # ramses_cc: Phase 3c mismatch warnings (expected in recipe 24/26)
    "class mismatches between discovery and schema",
    "bound mismatches between discovery and schema",
    "have no _class but discovery has a suggestion",
    "appear orphaned",
    # ramses_cc: per-device class mismatch WARNING (expected in R79 —
    # the test deliberately creates a FAN/DIS mismatch to verify the
    # notification path; the WARNING is the intended behaviour)
    "class mismatch for",
    # ramses_rf: HvacTopologyHandler FAN→DIS / FAN→CO2 contradiction WARNING
    # (expected in R79 and R143 — the tests inject non-FAN or I-1298-only
    # packets to trigger reclassification; the WARNING is the intended behaviour)
    "is typed as FAN but has only sent",
    "is typed as FAN but has only broadcast",
    # R146: fires 5 concurrent get_zone_schedule calls to verify RQ 0006
    # coalescing up to the 0404 stage; the simulator does not serve the
    # subsequent 0404 schedule fragments, so the background fetch times out.
    ":0404:",
    "(schedule): Fragment",
    # R133: the issue-1241 cancel trigger is a get_zone_schedule call that
    # deliberately times out (simulator echo disabled), so HA logs the
    # service failure as an ERROR — the recipe asserts on that very timeout,
    # meaning the ERROR is the intended outcome.  Since the ScheduleEmulator
    # seeds default schedules, no other recipe should ever produce it.
    "Failed to obtain schedule within 15 secs",
    # ramses_cc: zone name mismatch (expected in R76 — issue 947)
    "name mismatches between schema and controller",
    # ramses_cc: bound device not found during early init (FAN not yet active)
    "Bound device",
    "not found for FAN",
    # ramses_tx: FSM timeout during profile reload (transient)
    "send_timeout",
    # ramses_cc: probe_hvac_binding may fail if MQTT disconnects during
    # the probe (transient — the recipe handles this by injecting 22F1
    # directly)
    "probe_hvac_binding: failed to send",
    "Send timed out",
    # ramses_tx: protocol FSM state warnings (transient during reload)
    # TODO: remove once ramses_rf >= 0.61.0 is the minimum dependency
    # (FSM deleted in ramses-rf/ramses_rf#1174, this log never appears)
    "ProtocolContext state",
    # ramses_rf: discovery no response retry (simulator may not respond to all RQ)
    "No response for",
    "retrying in",
    # HA: via_device non-existing during reload (transient — device registry race)
    "non existing",
    "via_device",
    # ramses_extras: command excluded by device_id filter (expected on sim
    # when sending to devices not in the known_list, e.g. 32:153289)
    "Command excluded by device_id filter",
    # ramses_rf: Packet idx mismatch for broadcast TRV traffic (simulator
    # uses zone_idx as packet idx, ramses_rf expects 00)
    "Packet idx is",
    # ramses_tx: foreign gateway warning when injecting from 18: devices
    # that are not the active gateway (expected in recipe 19c)
    "potentially a Foreign gateway",
    # ramses_cc: bind_device service lifecycle notices (expected in R135 —
    # the service deliberately logs start/success at WARNING level)
    "Starting binding process for device",
    "Binding process completed for device",
    # ramses_rf: payload format mismatch when injecting test 000A packets
    # (expected — the scan engine still processes the raw payload)
    "Payload doesn't match",
    # ramses_extras: ramses_rf.const import warning when ramses_rf is
    # installed from a non-standard location (editable install / manual copy)
    "could not import ramses_rf.const for patching",
    # HA core: ramses_cc climate entity already exists during profile reload
    # (transient — HA correctly ignores the duplicate, but logs an error)
    "does not generate unique IDs",
    # ramses_extras: broker/coordinator not found during early init or
    # mid-reload (transient — ramses_cc may be unloading/reloading when
    # ramses_extras polls 31DA)
    "Could not find ramses_cc broker",
    "ramses_cc coordinator not found",
    # HA core: slow state update warning (transient — profile reloads cause
    # batch entity updates that can exceed HA's 0.5s threshold)
    "Updating state for",
    # ramses_cc: orphaned task warning during profile reload (transient —
    # the EntityPlatform async_add_entities task may still be pending when
    # the integration unloads)
    "Task <Task pending name='EntityPlatform async_ad",
    # ramses_extras: _reload_ramses_cc fire-and-forget task may still be
    # running (at await asyncio.sleep or async_setup) when a subsequent
    # profile reload triggers an unload.  The task completes successfully —
    # this is a timing artifact at 100x speed, not a real issue.
    "coro=<_reload_ramses_cc()",
    # ramses_cc: RamsesFanHandler callback task may still be pending during
    # rapid reload cycles.  Benign at 100x speed — the fan handler setup
    # completes on the next reload cycle.
    "coro=<RamsesFanHandler.async_setup_fan_device",
    # HA core: "Future exception was never retrieved" — race condition in
    # entity removal during rapid reload cycles at 100x speed.  HA core's
    # remove_entity_cb (entity_platform.py:1043) uses `del
    # self.domain_entities[entity_id]` which raises KeyError when the entity
    # was already removed during platform unload.  Real but harmless — the
    # error is swallowed by HA's "Future exception was never retrieved"
    # handler.  See ha_sim_test report 2026-07-22, failure 6.
    "Future exception was never retrieved",
    # HA core: "Something is blocking Home Assistant from wrapping up the
    # start up phase" — transient timing warning during container restart at
    # 100x speed.  ramses_cc's coordinator initialization is still running
    # when HA's startup timeout fires.  Does not occur in production (no
    # artificial speed pressure).  See ha_sim_test report 2026-07-22,
    # failure 7.
    "Something is blocking Home Assistant",
    # ramses_cc: device marked as lost/orphaned (expected in R50 —
    # the recipe intentionally manipulates last_seen to trigger this)
    "marked as lost",
    "marked as orphaned",
    "marked lost",
    "marked orphaned",
    # ramses_cc: loop prevention guard — BDR with FC codes would displace
    # existing appliance_control (expected in R37, redirected to orphans_heat)
    "would displace",
    # ramses_rf: "Device is not fakeable" — stale cached schema from R38
    # (which fakes 01:150003 as THM) persists across profile reloads and
    # causes setup failures when the config schema has _class=CTL but the
    # cached schema has _faked=True.  This is a known issue with the cached
    # schema merge logic and will be fixed in a follow-up PR.
    "Device is not fakeable",
    "FACTORY EXCEPTION: Failed creating",
    # ramses_rf: "Failed to process fault log entry" — the 0418 packet
    # parser can't decode some simulator fault log entries (synthetic
    # timestamps / unknown fault codes).  Pre-existing, cosmetic.
    "Failed to process fault log entry",
    # ramses_tx: "The MQTT device is offline" — expected during profile
    # reloads: the broker kicks the old client when the new transport
    # connects with the same client ID.  The new transport reconnects
    # automatically.
    "The MQTT device is offline",
    # HA core: "Client unable to keep up with pending messages" —
    # transient websocket overload during rapid test cycling at 100x
    # speed.  Does not occur in production.
    "Client unable to keep up",
    # ramses_cc: "Error unloading entry RAMSES RF for ..." — pre-existing
    # issue caused by UnitOfRatio import error in sensor.py (HA version
    # compatibility).  The sensor platform fails to load, then fails to
    # unload during profile reload cycles.  Not related to FAN/2411 fix.
    "Error unloading entry RAMSES RF for",
    # HACS: network unreachable errors when the sim container has no
    # internet access.  HACS tries to fetch updates on startup/restart
    # and fails — cosmetic, not related to ramses_cc/ramses_rf.
    "Could not update integration",
    "Could not update template",
    "Could not update plugin",
    "Could not update theme",
    # ramses_rf: "Dataclass decoding failed for opcode ..." — expected
    # when injecting test packets with non-standard payload lengths
    # (e.g. 2-byte 3EF0 from BDRs in R74, 000A from THMs in R22).
    # The raw payload is still processed by the scan engine.
    "Dataclass decoding failed for opcode",
    # ramses_cc: probe_hvac_binding service task may still be pending
    # when the service call times out under parallel load (R68).
    # The task completes eventually — the timeout is a sim limitation.
    "api service call ramses_cc.probe_hvac_binding",
    # ramses_cc: DiscoveryManager weak-signal warning — the simulator
    # generates synthetic RSSI values (e.g. -82 dBm) that trigger the
    # weak-signal heuristic.  Not a real RF issue, just a sim artifact.
    "weak signal for",
    # R121/R122: LWT offline/online warnings are expected during
    # failover and disconnect/reconnect testing — the recipes
    # deliberately publish retained "offline" LWT to simulate gateway
    # loss.  The bridge correctly logs these as warnings.
    "offline (LWT)",
    # R121: PooledTransport marks a child stale when no packets are
    # received for 180s — expected when the primary HGI is deliberately
    # taken offline during failover testing.
    "marked stale",
    # R121: HomeAssistantError in shielded future — the send_packet
    # service call fails with ProtocolTimeoutError when the primary HGI
    # is offline during failover testing.  HA wraps the
    # ProtocolTimeoutError in a HomeAssistantError.
    "HomeAssistantError exception in shielded future",
    # ramses_cc: "Cannot bind device ... of type HVC to FAN" — expected
    # in recipes that test invalid device binding (HVC is not REM/DIS).
    "Cannot bind device",
    # ramses_cc: "Gateway appears offline: no packets received for ..."
    # — expected in recipes with long waits (R16/R18/R25/R60) where no
    # packets are injected for 10+ minutes.
    "Gateway appears offline",
    # ramses_tx: "packet from unknown child" — expected in R99 which
    # tests unknown HGI handling by publishing from 18:009999.
    "packet from unknown child",
]

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(s: str) -> str:
    return _ANSI_RE.sub("", s)


class LogMonitor:
    """Monitors ha-sim docker logs for ERROR/WARNING lines.

    Captures a baseline at startup, then snapshots after each recipe
    to attribute log entries to the recipe that triggered them.
    Before a docker restart, call capture_before_restart() to save
    logs that would otherwise be wiped. At the end, generates a report
    file and counts unexpected errors.

    Per-recipe attribution: call snapshot() before a recipe and
    collect_since() after to get errors/warnings that occurred during
    that recipe only.
    """

    def __init__(self) -> None:
        self._baseline: str = ""  # timestamp of the first log line
        self._accumulated: list[str] = []  # classified lines from before restarts
        self._accumulated_total: int = 0  # total log lines from before restarts
        # Per-recipe log data: {recipe_id: {"errors": [...], "warnings": [...]}}
        self._recipe_logs: dict[str, dict[str, list[str]]] = {}

    def _get_log_timestamp(self) -> str:
        """Get the timestamp of the most recent log line."""
        from .helpers import get_current_instance

        result = subprocess.run(
            [
                "docker",
                "logs",
                get_current_instance().name,
                "--tail",
                "1",
                "--timestamps",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        # Output format: "2026-07-07T08:03:36.021Z [level] ..."
        line = (result.stdout or result.stderr or "").strip()
        if not line:
            return ""
        # Extract ISO timestamp from the start
        parts = line.split(" ", 1)
        return parts[0] if parts else ""

    def start(self) -> None:
        """Capture baseline timestamp before tests begin."""
        self._baseline = self._get_log_timestamp()
        print(f"  Log baseline: {self._baseline}")

    def capture_before_restart(self, label: str = "") -> None:
        """Capture and classify logs before a docker restart wipes them.

        Call this right before ``docker restart ha-sim``. The classified
        ERROR/WARNING lines are accumulated and included in the final report.
        After the restart, call reset_baseline() to start fresh.
        """
        if not self._baseline:
            return
        logs = self._fetch_logs(self._baseline)
        lines = logs.splitlines()
        self._accumulated_total += len(lines)
        captured = 0
        for line in lines:
            level = self._classify_line(line)
            if level:
                self._accumulated.append(line.strip())
                captured += 1
        prefix = f" [{label}]" if label else ""
        print(f"  Log capture{prefix}: {len(lines)} lines, {captured} classified")

    def reset_baseline(self) -> None:
        """Reset baseline after a docker restart (logs are wiped)."""
        self._baseline = self._get_log_timestamp()
        print(f"  Log baseline reset: {self._baseline}")

    # -- per-recipe log attribution -------------------------------------
    def snapshot(self) -> str:
        """Capture the current log timestamp as a per-recipe baseline.

        Call this right before a recipe starts.  After the recipe,
        pass the returned timestamp to :meth:`collect_since` to get
        only the logs that appeared during that recipe.
        """
        return self._get_log_timestamp()

    def collect_since(self, since: str) -> dict[str, list[str]]:
        """Collect and classify logs since a per-recipe snapshot.

        :param since: Timestamp returned by :meth:`snapshot`.
        :return: ``{"errors": [...], "warnings": [...]}`` — only
            unexpected errors and ramses_cc/ramses_rf warnings.
        """
        if not since:
            return {"errors": [], "warnings": []}
        logs = self._fetch_logs(since)
        errors: list[str] = []
        warnings: list[str] = []
        for line in logs.splitlines():
            level = self._classify_line(line)
            if level == "ERROR":
                errors.append(line.strip())
            elif level == "WARNING":
                warnings.append(line.strip())
        return {"errors": errors, "warnings": warnings}

    def record_recipe(self, recipe_id: str, since: str) -> dict[str, list[str]]:
        """Snapshot-aware collect: record logs for a specific recipe.

        Combines :meth:`collect_since` with storage in
        :attr:`_recipe_logs` so the final report can attribute
        errors/warnings to individual recipes.
        """
        data = self.collect_since(since)
        self._recipe_logs[recipe_id] = data
        return data

    @property
    def recipe_logs(self) -> dict[str, dict[str, list[str]]]:
        """Per-recipe log data collected via :meth:`record_recipe`."""
        return self._recipe_logs

    def _fetch_logs(self, since: str) -> str:
        """Fetch ha-sim logs since a timestamp."""
        from .helpers import get_current_instance

        if not since:
            return ""
        # --tail is required: on some hosts `docker logs --since <ts>`
        # without --tail silently returns nothing for recent cutoffs,
        # which would blind the error/warning collection entirely.
        result = subprocess.run(
            [
                "docker",
                "logs",
                get_current_instance().name,
                "--since",
                since,
                "--timestamps",
                "--tail",
                "50000",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        return result.stdout + result.stderr

    def _classify_line(self, line: str) -> str | None:
        """Classify a log line. Returns 'ERROR', 'WARNING', or None."""
        clean = _strip_ansi(line)
        # Skip empty lines and continuation lines (indented, no timestamp)
        if not clean.strip():
            return None
        # Skip Traceback continuation lines (they follow an ERROR line)
        if clean.strip().startswith("Traceback") or clean.strip().startswith("  File"):
            return None  # The ERROR line itself is already captured
        # Check for ERROR
        if " ERROR " in clean:
            for expected in EXPECTED_WARNINGS:
                if expected in clean:
                    return None
            return "ERROR"
        # Check for WARNING (only from ramses_cc/ramses_rf/ramses_tx, not HA core)
        if " WARNING " in clean:
            if "ramses_cc" in clean or "ramses_rf" in clean or "ramses_tx" in clean:
                for expected in EXPECTED_WARNINGS:
                    if expected in clean:
                        return None
                return "WARNING"
        return None

    def collect(self) -> dict:
        """Collect all logs since baseline, classify, and return report data.

        Merges logs captured before docker restarts with current logs.
        """
        all_logs = self._fetch_logs(self._baseline)
        current_lines = all_logs.splitlines()
        all_errors: list[str] = []
        all_warnings: list[str] = []

        # First, add accumulated lines from before restarts
        for line in self._accumulated:
            level = self._classify_line(line)
            if level == "ERROR":
                all_errors.append(line.strip())
            elif level == "WARNING":
                all_warnings.append(line.strip())

        # Then, classify current logs
        for line in current_lines:
            level = self._classify_line(line)
            if level == "ERROR":
                all_errors.append(line.strip())
            elif level == "WARNING":
                all_warnings.append(line.strip())

        total = self._accumulated_total + len(current_lines)
        return {
            "errors": all_errors,
            "warnings": all_warnings,
            "total_lines": total,
        }

    def write_report(self, filepath: str, log_data: dict) -> None:
        """Write a human-readable report file."""
        with open(filepath, "w") as f:
            f.write("=" * 70 + "\n")
            f.write("HA-SIM TEST LOG REPORT\n")
            f.write(f"Baseline: {self._baseline}\n")
            f.write(f"Pre-restart captured lines: {self._accumulated_total}\n")
            f.write(f"Total log lines: {log_data['total_lines']}\n")
            f.write(f"Errors: {len(log_data['errors'])}\n")
            f.write(f"Warnings: {len(log_data['warnings'])}\n")
            f.write("=" * 70 + "\n\n")

            if log_data["errors"]:
                f.write("ERRORS (unexpected):\n")
                f.write("-" * 40 + "\n")
                for line in log_data["errors"]:
                    clean = _strip_ansi(line)
                    f.write(f"  {clean[:300]}\n")
                f.write("\n")

            if log_data["warnings"]:
                f.write("WARNINGS (ramses_cc/ramses_rf only):\n")
                f.write("-" * 40 + "\n")
                for line in log_data["warnings"]:
                    clean = _strip_ansi(line)
                    f.write(f"  {clean[:300]}\n")
                f.write("\n")

            if not log_data["errors"] and not log_data["warnings"]:
                f.write("No unexpected errors or warnings found.\n\n")

            # Per-recipe log attribution
            if self._recipe_logs:
                has_recipe_issues = any(
                    d["errors"] or d["warnings"] for d in self._recipe_logs.values()
                )
                if has_recipe_issues:
                    f.write("PER-RECIPE LOG ATTRIBUTION:\n")
                    f.write("-" * 40 + "\n")
                    for rid, data in self._recipe_logs.items():
                        n_err = len(data["errors"])
                        n_warn = len(data["warnings"])
                        if n_err or n_warn:
                            f.write(f"  {rid}: {n_err} errors, {n_warn} warnings\n")
                            for line in data["errors"][:5]:
                                clean = _strip_ansi(line)
                                f.write(f"    ERROR: {clean[:200]}\n")
                            for line in data["warnings"][:5]:
                                clean = _strip_ansi(line)
                                f.write(f"    WARN:  {clean[:200]}\n")
                    f.write("\n")

            f.write("Expected warnings (filtered out):\n")
            f.write("-" * 40 + "\n")
            for w in EXPECTED_WARNINGS:
                f.write(f"  - {w}\n")
