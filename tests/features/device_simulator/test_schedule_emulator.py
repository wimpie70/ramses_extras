"""Tests for the 0404 schedule write/read emulation."""

from __future__ import annotations

import struct
import zlib

import pytest

from custom_components.ramses_extras.features.device_simulator import (
    schedule_emulator as se,
)

ScheduleEmulator = se.ScheduleEmulator
_parse_fragment = se._parse_fragment
_validate_blob = se._validate_blob


def _record(flag: int, zi: int, dow: int, mins: int, val: int) -> bytes:
    return struct.pack("<BxxxBxxxBxxxHxxHH", flag, zi, dow, mins, val, 0)


def _compress(records: bytes) -> bytes:
    comp = zlib.compressobj(level=9, wbits=14)
    return comp.compress(records) + comp.flush()


def _fragment_hex(
    zone_idx: int,
    prefix: bytes,
    frag_num: int,
    total: int,
    data: bytes,
) -> str:
    header = bytes([zone_idx]) + prefix + bytes([len(data), frag_num, total])
    return (header + data).hex().upper()


def _write_frame(src: str, dst: str, payload: str) -> dict[str, str]:
    return {
        "verb": "W",
        "src": src,
        "dst": dst,
        "code": "0404",
        "payload": payload,
    }


DHW_PREFIX = b"\x23\x00\x08"
ZONE_PREFIX = b"\x20\x00\x08"


class TestValidateBlob:
    """Validation mirrors the controller's record-type checks."""

    def test_valid_dhw_blob_accepted(self) -> None:
        blob = _compress(_record(1, 0, 0, 390, 1) + _record(1, 0, 0, 510, 0))
        assert _validate_blob(blob, is_dhw=True) is True

    def test_dhw_blob_with_zone_flags_rejected(self) -> None:
        # exactly what ramses_rf <= 0.61.x packed: byte 0 = 0x00
        blob = _compress(_record(0, 0, 0, 390, 1) + _record(0, 0, 0, 510, 0))
        assert _validate_blob(blob, is_dhw=True) is False

    def test_valid_zone_blob_accepted(self) -> None:
        blob = _compress(_record(0, 1, 0, 390, 2100))
        assert _validate_blob(blob, is_dhw=False) is True

    def test_zone_blob_with_dhw_flag_rejected(self) -> None:
        blob = _compress(_record(1, 1, 0, 390, 2100))
        assert _validate_blob(blob, is_dhw=False) is False

    def test_garbage_blob_rejected(self) -> None:
        assert _validate_blob(b"\x00\x01\x02", is_dhw=True) is False

    def test_empty_blob_rejected(self) -> None:
        assert _validate_blob(_compress(b""), is_dhw=True) is False


class TestParseFragment:
    def test_valid_fragment(self) -> None:
        hexed = _fragment_hex(0, DHW_PREFIX, 1, 2, b"\xaa" * 10)
        frag = _parse_fragment(hexed)
        assert frag is not None
        assert frag.zone_idx == 0
        assert frag.prefix == DHW_PREFIX
        assert frag.frag_num == 1
        assert frag.total_frags == 2
        assert frag.frag_len == 10
        assert frag.data == b"\xaa" * 10

    def test_short_payload_rejected(self) -> None:
        assert _parse_fragment("0023") is None

    def test_bad_prefix_rejected(self) -> None:
        hexed = _fragment_hex(0, b"\x99\x99\x99", 1, 1, b"\xaa")
        assert _parse_fragment(hexed) is None


@pytest.mark.asyncio
class TestWriteEmulation:
    async def test_intermediate_echo_and_accept_verdict(self) -> None:
        sent: list[str] = []

        async def send(frame: str) -> None:
            sent.append(frame)

        emu = ScheduleEmulator(send)
        blob = _compress(_record(1, 0, 0, 390, 1) + _record(1, 0, 0, 510, 0))
        # split blob into two fragments
        f1, f2 = blob[:15], blob[15:]

        await emu.handle_write(
            _write_frame(
                "18:000572", "01:145038", _fragment_hex(0, DHW_PREFIX, 1, 2, f1)
            )
        )
        # intermediate echo: byte 6 = total (02), not a verdict
        assert len(sent) == 1
        assert sent[0].startswith("000  I --- 01:145038 18:000572 --:------ 0404 007 ")
        echo = bytes.fromhex(sent[0].split()[-1])
        assert echo[5] == 1  # frag_num
        assert echo[6] == 2  # total, echoed

        await emu.handle_write(
            _write_frame(
                "18:000572", "01:145038", _fragment_hex(0, DHW_PREFIX, 2, 2, f2)
            )
        )
        assert len(sent) == 2
        verdict = bytes.fromhex(sent[1].split()[-1])
        assert verdict[5] == 2  # final frag_num
        assert verdict[6] == 0x00  # ACCEPTED

        # and the schedule is stored for read-back
        assert ("01:145038", 0) in emu._schedules

    async def test_zoneflag_dhw_write_rejected(self) -> None:
        sent: list[str] = []

        async def send(frame: str) -> None:
            sent.append(frame)

        emu = ScheduleEmulator(send)
        # byte 0 = 0x00 in DHW records: the pre-fix ramses_rf behaviour
        blob = _compress(_record(0, 0, 0, 390, 1))
        await emu.handle_write(
            _write_frame(
                "18:000572", "01:145038", _fragment_hex(0, DHW_PREFIX, 1, 1, blob)
            )
        )
        assert len(sent) == 1
        verdict = bytes.fromhex(sent[0].split()[-1])
        assert verdict[6] == 0xFF  # REJECTED
        assert ("01:145038", 0) not in emu._schedules

    async def test_zone_write_accepted(self) -> None:
        sent: list[str] = []

        async def send(frame: str) -> None:
            sent.append(frame)

        emu = ScheduleEmulator(send)
        blob = _compress(_record(0, 1, 0, 390, 2100))
        await emu.handle_write(
            _write_frame(
                "18:000572", "01:145038", _fragment_hex(1, ZONE_PREFIX, 1, 1, blob)
            )
        )
        verdict = bytes.fromhex(sent[0].split()[-1])
        assert verdict[0] == 1  # zone index echoed
        assert verdict[6] == 0x00
        assert ("01:145038", 1) in emu._schedules

    async def test_readback_serves_stored_schedule(self) -> None:
        sent: list[str] = []

        async def send(frame: str) -> None:
            sent.append(frame)

        emu = ScheduleEmulator(send)
        blob = _compress(_record(1, 0, 0, 390, 1))
        await emu.handle_write(
            _write_frame(
                "18:000572", "01:145038", _fragment_hex(0, DHW_PREFIX, 1, 1, blob)
            )
        )

        rq = {
            "verb": "RQ",
            "src": "18:000572",
            "dst": "01:145038",
            "code": "0404",
            "payload": bytes([0]).hex().upper() + "230008" + "000100",
        }
        rp = emu.build_read_response(rq)
        assert rp is not None
        raw = bytes.fromhex(rp)
        assert raw[6] == 1  # total fragments
        assert raw[7:] == blob  # fragment data verbatim

    async def test_readback_none_when_nothing_stored(self) -> None:
        async def send(frame: str) -> None:
            pass

        emu = ScheduleEmulator(send)
        emu.seed_defaults = False
        rq = {
            "verb": "RQ",
            "src": "18:000572",
            "dst": "01:145038",
            "code": "0404",
            "payload": "002300080001 00".replace(" ", ""),
        }
        assert emu.build_read_response(rq) is None


def _read_rq(zone_idx: int, prefix: bytes, frag_num: int = 1) -> dict[str, str]:
    payload = bytes([zone_idx, *prefix, 0, frag_num, 0]).hex().upper()
    return {
        "verb": "RQ",
        "src": "18:000572",
        "dst": "01:145038",
        "code": "0404",
        "payload": payload,
    }


def _read_all_fragments(emu: ScheduleEmulator, zone_idx: int, prefix: bytes) -> bytes:
    """Read every fragment back and return the reassembled blob."""
    first = emu.build_read_response(_read_rq(zone_idx, prefix, 1))
    assert first is not None
    total = bytes.fromhex(first)[6]
    data = [bytes.fromhex(first)[7:]]
    for frag_num in range(2, total + 1):
        rp = emu.build_read_response(_read_rq(zone_idx, prefix, frag_num))
        assert rp is not None
        data.append(bytes.fromhex(rp)[7:])
    return b"".join(data)


async def _noop_send(frame: str) -> None:
    pass


class TestDefaultScheduleSeeding:
    """Reads for zones without a written schedule get a valid default."""

    def _emu(self) -> ScheduleEmulator:
        return ScheduleEmulator(_noop_send)

    def test_seed_served_when_nothing_written(self) -> None:
        emu = self._emu()
        rp = emu.build_read_response(_read_rq(3, ZONE_PREFIX))
        assert rp is not None
        raw = bytes.fromhex(rp)
        assert raw[0] == 3  # requested zone echoed
        assert raw[1:4] == ZONE_PREFIX
        assert raw[5] == 1  # fragment number
        assert raw[6] >= 1  # total fragments

    def test_seeded_blob_is_valid_and_parseable(self) -> None:
        emu = self._emu()
        blob = _read_all_fragments(emu, 0, ZONE_PREFIX)
        assert _validate_blob(blob, is_dhw=False) is True
        raw = zlib.decompress(blob, 14)
        assert len(raw) % 20 == 0
        # every day of the week has switchpoints, all for zone 0
        days = {raw[off + 8] for off in range(0, len(raw), 20)}
        assert days == {1, 2, 3, 4, 5, 6, 7}
        zones = {raw[off + 4] for off in range(0, len(raw), 20)}
        assert zones == {0}

    def test_seeds_vary_per_zone(self) -> None:
        emu = self._emu()
        blob0 = _read_all_fragments(emu, 0, ZONE_PREFIX)
        blob3 = _read_all_fragments(emu, 3, ZONE_PREFIX)
        assert blob0 != blob3

    def test_dhw_seed_has_dhw_flags(self) -> None:
        emu = self._emu()
        blob = _read_all_fragments(emu, 0, DHW_PREFIX)
        assert _validate_blob(blob, is_dhw=True) is True

    def test_seed_is_stable_across_reads(self) -> None:
        emu = self._emu()
        first = emu.build_read_response(_read_rq(1, ZONE_PREFIX))
        emu2_key = ("01:145038", 1)
        assert emu2_key in emu._schedules
        again = emu.build_read_response(_read_rq(1, ZONE_PREFIX))
        assert first == again

    async def test_write_overrides_seed(self) -> None:
        sent: list[str] = []

        async def send_frame(frame: str) -> None:
            sent.append(frame)

        emu = ScheduleEmulator(send_frame)
        # seed first
        assert emu.build_read_response(_read_rq(1, ZONE_PREFIX)) is not None
        seeded = _read_all_fragments(emu, 1, ZONE_PREFIX)
        # write a different schedule
        blob = _compress(_record(0, 1, 0, 390, 2100))
        await emu.handle_write(
            _write_frame(
                "18:000572", "01:145038", _fragment_hex(1, ZONE_PREFIX, 1, 1, blob)
            )
        )
        written = _read_all_fragments(emu, 1, ZONE_PREFIX)
        assert written == blob
        assert written != seeded
