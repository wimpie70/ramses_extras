# Part of the Ramses Extra integration
# See https://github.com/wimpie70/ramses_extras for more information
#
"""Schedule write/read emulation for the Device Simulator (opcode 0404).

Emulates how a real evohome controller handles schedule fragment writes:

- each intermediate fragment is acknowledged with an `I 0404` echo of the
  7-byte fragment header;
- the final fragment is answered with a verdict in the byte position the
  parser reads as ``total_frags``: ``00`` accepted, ``FF`` rejected;
- DHW switchpoint records (``230008`` fragment prefix) are only accepted
  when every 20-byte record carries byte 0 = ``0x01`` — real controllers
  reject records packed with ``00`` there
  (see https://github.com/ramses-rf/ramses_cc/issues/1427);
- accepted schedules are stored and served back on subsequent RQ reads.
"""

from __future__ import annotations

import logging
import zlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final

_LOGGER = logging.getLogger(__name__)

#: struct layout of one compressed switchpoint record (20 bytes)
_RECORD_SIZE: Final[int] = 20
#: fragment prefix used for zone (heating) schedules
_PREFIX_ZONE: Final[bytes] = b"\x20\x00\x08"
#: fragment prefix used for DHW schedules
_PREFIX_DHW: Final[bytes] = b"\x23\x00\x08"
#: record-type flag values at byte 0 of a switchpoint record
_FLAG_ZONE: Final[int] = 0x00
_FLAG_DHW: Final[int] = 0x01

SendFrameT = Callable[[str], Awaitable[None]]


@dataclass
class Fragment:
    """Parsed header fields and data of one 0404 fragment."""

    zone_idx: int
    prefix: bytes
    frag_len: int
    frag_num: int
    total_frags: int
    data: bytes


def _parse_fragment(payload_hex: str) -> Fragment | None:
    """Parse a 0404 fragment payload into header fields and data.

    :param payload_hex: Fragment payload as hex string.
    :return: Parsed fragment, or None if malformed.
    """
    try:
        raw = bytes.fromhex(payload_hex)
    except ValueError:
        return None
    if len(raw) < 7:
        return None
    prefix = raw[1:4]
    if prefix not in (_PREFIX_ZONE, _PREFIX_DHW):
        return None
    return Fragment(
        zone_idx=raw[0],
        prefix=prefix,
        frag_len=raw[4],
        frag_num=raw[5],
        total_frags=raw[6],
        data=raw[7:],
    )


def _validate_blob(blob: bytes, is_dhw: bool) -> bool:
    """Validate a reassembled compressed schedule blob.

    Returns True when the blob decompresses to whole 20-byte records and
    every record carries the byte-0 record-type flag matching the domain
    (0x01 for DHW, 0x00 for zones) — mirroring controller validation.

    :param blob: Compressed schedule blob (zlib, 16k window).
    :param is_dhw: True when the schedule is for DHW (prefix ``230008``).
    :return: True if the controller would accept the write.
    """
    try:
        raw = zlib.decompress(blob, 14)
    except zlib.error:
        return False
    if not raw or len(raw) % _RECORD_SIZE:
        return False
    expected = _FLAG_DHW if is_dhw else _FLAG_ZONE
    for offset in range(0, len(raw), _RECORD_SIZE):
        if raw[offset] != expected:
            return False
    return True


class ScheduleEmulator:
    """Stateful per-controller schedule write/read emulation."""

    def __init__(self, send_frame: SendFrameT) -> None:
        """Initialise the emulator.

        :param send_frame: Async callback transmitting one raw frame.
        """
        self._send_frame = send_frame
        # in-progress writes: (ctl, zone_idx) -> {frag_num: data bytes}
        self._writes: dict[tuple[str, int], dict[int, bytes]] = {}
        # accepted schedules: (ctl, zone_idx) -> list of fragment data chunks
        self._schedules: dict[tuple[str, int], list[bytes]] = {}

    async def handle_write(self, parsed: dict[str, str]) -> bool:
        """Handle an inbound W 0404 frame.

        :param parsed: Parsed frame fields (src/dst/code/payload).
        :return: True when the frame was consumed here.
        """
        frag = _parse_fragment(parsed.get("payload") or "")
        if frag is None:
            return False

        ctl = parsed["dst"]
        writer = parsed["src"]
        key = (ctl, frag.zone_idx)
        if frag.frag_num == 1:
            self._writes[key] = {}
        self._writes.setdefault(key, {})[frag.frag_num] = frag.data

        if frag.frag_num < frag.total_frags:
            # intermediate fragment: plain header echo, byte 6 = total
            await self._send_echo_or_verdict(ctl, writer, frag, verdict=None)
            return True

        # final fragment: reassemble, validate, verdict
        frags = self._writes.get(key, {})
        complete = all(n in frags for n in range(1, frag.total_frags + 1))
        blob = b"".join(frags.get(n, b"") for n in range(1, frag.total_frags + 1))
        is_dhw = frag.prefix == _PREFIX_DHW

        accepted = complete and _validate_blob(blob, is_dhw)
        if accepted:
            self._schedules[key] = [frags[n] for n in range(1, frag.total_frags + 1)]
            _LOGGER.debug(
                "ScheduleEmulator: accepted schedule write for %s zone %02X "
                "(%d fragment(s))",
                ctl,
                frag.zone_idx,
                frag.total_frags,
            )
        else:
            _LOGGER.debug(
                "ScheduleEmulator: REJECTED schedule write for %s zone %02X "
                "(complete=%s, dhw=%s)",
                ctl,
                frag.zone_idx,
                complete,
                is_dhw,
            )

        await self._send_echo_or_verdict(
            ctl, writer, frag, verdict=0x00 if accepted else 0xFF
        )
        self._writes.pop(key, None)
        return True

    async def _send_echo_or_verdict(
        self,
        ctl: str,
        writer: str,
        frag: Fragment,
        verdict: int | None,
    ) -> None:
        """Transmit the 7-byte header echo or final verdict I frame.

        :param ctl: Controller device id (becomes frame source).
        :param writer: Writer device id (becomes frame destination).
        :param frag: Parsed fragment header fields.
        :param verdict: Verdict byte for the final fragment, or None for
            an intermediate echo (byte 6 then carries total_frags).
        """
        byte6 = frag.total_frags if verdict is None else verdict
        header = (
            bytes([frag.zone_idx])
            + frag.prefix
            + bytes([frag.frag_len, frag.frag_num, byte6])
        )
        frame = (
            f"000  I --- {ctl} {writer} --:------ 0404 "
            f"{len(header):03d} {header.hex().upper()}"
        )
        await self._send_frame(frame)

    def build_read_response(self, parsed: dict[str, str]) -> str | None:
        """Build an RP fragment payload for an RQ 0404, if a schedule is stored.

        :param parsed: Parsed frame fields (src/dst/code/payload).
        :return: Full RP payload (header + fragment data) or None when no
            schedule was stored for this zone.
        """
        frag = _parse_fragment(parsed.get("payload") or "")
        if frag is None:
            return None
        stored = self._schedules.get((parsed["dst"], frag.zone_idx))
        if stored is None:
            return None

        total = len(stored)
        if not 0 < frag.frag_num <= total:
            return None
        data = stored[frag.frag_num - 1]
        header = (
            bytes([frag.zone_idx])
            + frag.prefix
            + bytes([len(data), frag.frag_num, total])
        )
        return (header + data).hex().upper()
