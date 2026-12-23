"""Recipe R170: DHW schedule write emulation end-to-end (issue 1427).

Verifies the simulator's 0404 schedule-write emulation against real
evohome controller behaviour, and the ramses_rf verdict handling
(https://github.com/ramses-rf/ramses_rf/pull/1420):

1. ``set_dhw_schedule`` succeeds — the write fragments are echoed,
   the final verdict frame carries byte 6 = 00 (accepted), and the
   library marks the write synchronised instead of falsely reporting
   success.
2. The emulator serves the written schedule back on RQ 0404 when a
   fresh read is requested.
3. A hand-crafted write with the pre-fix record packing (byte 0 = 00
   in DHW switchpoint records) is REJECTED with verdict byte 6 = FF,
   matching real controller captures byte-for-byte.

See: https://github.com/ramses-rf/ramses_cc/issues/1427
"""

from __future__ import annotations

import json
import re
import struct
import time
import zlib

import paho.mqtt.client as paho_mqtt

from ..base import Recipe, RecipeContext
from ..const import CTL, HGI, MQTT_BROKER_URL, MQTT_TOPIC_NS
from ..helpers import (
    call_service,
    container_log_timestamp,
    get_entities,
    log_lines_since,
    wait_for_schema_populated,
    wait_for_transport_ready,
    ws_send,
)

# verdict/echo frames look like:
#   <ts>  I --- 01:150000 18:001234 --:------ 0404 007 00230008120200
_RE_VERDICT = re.compile(
    r" I --- " + re.escape(CTL) + r" \S+ --:------ 0404 007 ([0-9A-F]{14})"
)
# read-back RP fragment frames:
#   <ts> RP --- 01:150000 18:001234 --:------ 0404 048 0023000829010268...
_RE_RP_FRAG = re.compile(
    r"RP --- " + re.escape(CTL) + r" \S+ --:------ 0404 \d{3} ([0-9A-F]+)"
)

_SCHEDULE = [
    {
        "day_of_week": dow,
        "switchpoints": [
            {"time_of_day": "06:30", "enabled": True},
            {"time_of_day": "08:30", "enabled": False},
        ],
    }
    for dow in range(7)
]


def _entity_has_switchpoints(token: str, entity_id: str) -> bool:
    """Return whether an entity's schedule attribute has switchpoints."""
    for entity in get_entities(token):
        if entity.get("entity_id") != entity_id:
            continue
        schedule = entity.get("attributes", {}).get("schedule")
        if not isinstance(schedule, list):
            return False
        return any(
            bool(day.get("switchpoints")) for day in schedule if isinstance(day, dict)
        )
    return False


def _poll_wire_frames(ts: str, pattern: re.Pattern, timeout: float = 15.0) -> list:
    """Poll the packet log for frames matching pattern, returning matches.

    Fixed short waits are tight under parallel-run load: the MQTT hop,
    simulator processing and packet-log write all queue behind other
    containers.  Poll instead, returning as soon as a frame matches.
    """
    deadline = time.monotonic() + timeout
    while True:
        lines = log_lines_since("packet_log.log*", ts)
        matches = [m.group(1) for line in lines if (m := pattern.search(line))]
        if matches or time.monotonic() >= deadline:
            return matches
        time.sleep(1.0)


def _record(flag: int, zi: int, dow: int, mins: int, val: int) -> bytes:
    return struct.pack("<BxxxBxxxBxxxHxxHH", flag, zi, dow, mins, val, 0)


def _bad_dhw_write_frame() -> str:
    """Build a 1-fragment W 0404 frame with byte-0 = 0x00 records.

    This is exactly what ramses_rf produced before the issue-1427 fix —
    real controllers reject it with verdict FF.
    """
    recs = _record(0, 0, 0, 390, 1) + _record(0, 0, 0, 510, 0)
    comp = zlib.compressobj(level=9, wbits=14)
    blob = comp.compress(recs) + comp.flush()
    hdr = bytes([0]) + b"\x23\x00\x08" + bytes([len(blob), 1, 1])
    payload = (hdr + blob).hex().upper()
    return f" W --- {HGI} {CTL} --:------ 0404 {len(hdr + blob):03d} {payload}"


def _publish_tx_frame(frame: str) -> None:
    """Publish a frame to the simulator's /tx topic (as ramses_rf would)."""
    from urllib.parse import urlparse

    parsed = urlparse(MQTT_BROKER_URL)
    client = paho_mqtt.Client(
        paho_mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"r170_inject_{int(__import__('time').time())}",
        protocol=paho_mqtt.MQTTv5,
    )
    if parsed.username:
        client.username_pw_set(parsed.username, parsed.password or "")
    client.connect(parsed.hostname or "localhost", int(parsed.port or 1883), 60)
    client.loop_start()
    topic = f"{MQTT_TOPIC_NS}/{HGI}/tx"
    payload = json.dumps({"msg": frame, "ts": "2026-01-01T00:00:00"})
    client.publish(topic, payload=payload, qos=0)
    client.loop_stop()
    client.disconnect()


class R170DhwScheduleWriteEmulationIssue1427(Recipe):
    id = "R170"
    seq = 1700
    title = "DHW schedule write emulation (issue 1427)"
    tags = ("dhw", "schedule", "0404", "tx")

    async def run(self, ctx: RecipeContext) -> None:
        ctx.log_section("Recipe 170: DHW schedule write emulation (issue 1427)")

        # 1. Load mixed profile (CTL 01:150000 with DHW + zones)
        print("  Loading mixed profile...")
        await ws_send(
            ctx.token,
            {
                "type": "ramses_extras/device_simulator/load_profile",
                "profile": "mixed",
                "speed": 0.01,
                "preload_schema": True,
                "reload_ramses_cc": True,
                "enable_auto_answer": True,
            },
        )
        ctx.wait_for_ramses_cc_reload(timeout=30)
        ctx.refresh_token()
        wait_for_transport_ready(timeout=30)
        wait_for_schema_populated(timeout=30)

        wh_entities = [
            e
            for e in get_entities(ctx.token)
            if e["entity_id"].startswith("water_heater.")
        ]
        ctx.check(
            "water_heater entity exists",
            bool(wh_entities),
            "no water_heater entity found",
        )
        if not wh_entities:
            return
        wh = wh_entities[0]["entity_id"]

        # 2. Write a DHW schedule — must be accepted end-to-end
        ts_write = container_log_timestamp()
        print(f"  Writing DHW schedule to {wh}...")
        write_ok = True
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "set_dhw_schedule",
                {"entity_id": wh, "schedule": _SCHEDULE},
                timeout=40,
            )
        except Exception as err:  # noqa: BLE001
            write_ok = False
            print(f"  set_dhw_schedule raised: {str(err)[:120]}")
        ctx.check(
            "set_dhw_schedule service call succeeded (verdict accepted)",
            write_ok,
            "set_dhw_schedule raised — write not accepted",
        )

        verdicts = _poll_wire_frames(ts_write, _RE_VERDICT)
        accept = [v for v in verdicts if v[12:14] == "00"]
        ctx.check(
            "accept verdict (byte6=00) on the wire",
            bool(accept),
            f"no accept verdict found; verdicts seen: {verdicts}",
        )

        # 3. Read the schedule back — served from the emulator's store.
        # force_io is required here because a correct cache implementation
        # does not re-fetch fragments after the write has synchronised them.
        print("  Reading schedule back via get_dhw_schedule(force_io=true)...")
        ts_read = container_log_timestamp()
        read_ok = True
        try:
            call_service(
                ctx.token,
                "ramses_cc",
                "get_dhw_schedule",
                {"entity_id": wh, "force_io": True},
                timeout=30,
            )
        except Exception as err:  # noqa: BLE001
            read_ok = False
            print(f"  get_dhw_schedule raised: {str(err)[:120]}")
        ctx.check(
            "get_dhw_schedule service call succeeded",
            read_ok,
            "get_dhw_schedule raised — readback failed",
        )
        ctx.check(
            "readback exposes the written switchpoints",
            _entity_has_switchpoints(ctx.token, wh),
            f"entity {wh} has no schedule switchpoints",
        )

        rp_frags = _poll_wire_frames(ts_read, _RE_RP_FRAG)
        ctx.check(
            "RP fragments served on the wire for the read",
            bool(rp_frags),
            "no RP 0404 fragments seen during readback",
        )

        # 4. Negative control: pre-fix packing (byte0=00) must be rejected
        print("  Injecting pre-fix (byte0=00) write — expecting FF verdict...")
        ts_bad = container_log_timestamp()
        bad_frame = _bad_dhw_write_frame()
        _publish_tx_frame(bad_frame)
        verdicts = _poll_wire_frames(ts_bad, _RE_VERDICT)
        rejected = [v for v in verdicts if v[12:14] == "FF"]
        ctx.check(
            "pre-fix write rejected with verdict FF (real controller behaviour)",
            bool(rejected),
            f"no FF verdict; verdicts seen: {verdicts}",
        )

        print("  R170 complete")
