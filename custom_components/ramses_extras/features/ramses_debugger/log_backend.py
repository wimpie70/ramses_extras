"""Log file helpers for the Ramses Debugger.

This module provides:

- Discovery of log files (base file + rotated variants).
- Allowlisted resolution of a user-provided ``file_id`` to an on-disk path.
- Efficient tail reading for plain text and gzip files.
- Best-effort search with context blocks.

All public helpers are designed for use by WebSocket handlers.
"""

from __future__ import annotations

import gzip
import mmap
import os
import re
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from homeassistant.core import HomeAssistant

from custom_components.ramses_extras.const import DOMAIN


@dataclass(frozen=True)
class LogFileInfo:
    """Metadata about a discovered log file."""

    file_id: str
    path: Path
    size: int
    modified_at: str


@dataclass(frozen=True)
class LogSnapshot:
    """The last lines of a log that is not a file.

    ``first_line`` is the number of the first one of them.
    """

    name: str
    first_line: int
    lines: list[str] = field(repr=False)

    @property
    def last_line(self) -> int:
        """Return the number of the last line."""
        return self.first_line + len(self.lines) - 1


def _get_config_entry(hass: HomeAssistant) -> Any | None:
    domain_data = hass.data.get(DOMAIN)
    if not isinstance(domain_data, dict):
        return None
    return domain_data.get("config_entry")


def get_configured_log_path(hass: HomeAssistant) -> Path:
    """Return the configured Home Assistant log path.

    The configured path comes from the Ramses Debugger options if set,
    otherwise it falls back to ``hass.config.path('home-assistant.log')``.
    """

    entry = _get_config_entry(hass)
    options = getattr(entry, "options", {}) if entry else {}
    raw = options.get("ramses_debugger_log_path")
    if isinstance(raw, str) and raw.strip():
        return Path(raw.strip())

    return Path(hass.config.path("home-assistant.log"))


def _newest_existing_file(candidates: Iterable[Path]) -> Path | None:
    """Return the existing candidate with the newest modification time.

    A stale log left behind by a previous configuration must not shadow the
    file that is actively being written (issue 438 follow-up: a legacy
    ``/config/packet_log.log`` hid the live ``ramses_rf_logs`` default).
    """
    best: tuple[float, Path] | None = None
    for candidate in candidates:
        try:
            if not candidate.is_file():
                continue
            mtime = candidate.stat().st_mtime
        except OSError:
            continue
        if best is None or mtime > best[0]:
            best = (mtime, candidate)
    return best[1] if best is not None else None


def _resolve_packet_log_base_path(
    packet_log_path: str | None,
    packet_log_prefix: str | None,
) -> Path | None:
    """Construct the full base path for packet logs.

    packet_log_path is a directory (e.g., /config/ramses_rf_logs/).
    packet_log_prefix is the filename prefix (default: packet_log).
    Returns full path to base log file (e.g.,
    /config/ramses_rf_logs/packet_log.log).
    """
    if not isinstance(packet_log_path, str) or not packet_log_path.strip():
        return None

    path = Path(packet_log_path.strip())

    # If path ends with .log, assume it's already a file path (legacy format)
    if path.suffix == ".log":
        return path

    # Otherwise, it's a directory - construct full path with prefix
    prefix = packet_log_prefix if isinstance(packet_log_prefix, str) else "packet_log"
    return path / f"{prefix}.log"


def get_configured_packet_log_path(hass: HomeAssistant) -> Path | None:
    """Return the configured ramses_cc packet log base file path.

    This is resolved from the Ramses Debugger options if set. Otherwise it is
    derived from the active ``ramses_cc`` config entry using packet_log.path
    and packet_log.prefix to construct the full base file path.
    """

    entry = _get_config_entry(hass)
    options = getattr(entry, "options", {}) if entry else {}

    raw_override = options.get("ramses_debugger_packet_log_path")
    if isinstance(raw_override, str) and raw_override.strip():
        return _resolve_packet_log_base_path(raw_override, "packet_log")

    def _default_packet_log_candidates(prefix: str | None = None) -> list[Path]:
        chosen_prefix = prefix if isinstance(prefix, str) and prefix else "packet_log"
        return [
            Path(hass.config.path(f"{chosen_prefix}.log")),
            Path(hass.config.path("ramses_rf_logs", f"{chosen_prefix}.log")),
        ]

    try:
        entries = hass.config_entries.async_entries("ramses_cc")
        for cc_entry in entries:
            cc_options = getattr(cc_entry, "options", {})
            cc_data = getattr(cc_entry, "data", {})
            merged_config: dict[str, Any] = {}
            if isinstance(cc_data, dict):
                merged_config.update(cc_data)
            if isinstance(cc_options, dict):
                merged_config.update(cc_options)

            # v2 location: packet_log.packet_log_path + packet_log_prefix
            packet_log = merged_config.get("packet_log")
            if isinstance(packet_log, dict):
                packet_log_path = packet_log.get("packet_log_path") or packet_log.get(
                    "path"
                )
                packet_log_prefix = packet_log.get(
                    "packet_log_prefix"
                ) or packet_log.get("prefix")
                path = _resolve_packet_log_base_path(
                    packet_log_path,
                    packet_log_prefix,
                )
                if path:
                    return path

                if not packet_log_path:
                    path = _newest_existing_file(
                        _default_packet_log_candidates(packet_log_prefix)
                    )
                    if path:
                        return path

            path = _newest_existing_file(_default_packet_log_candidates())
            if path:
                return path
    except Exception:
        return None

    return None


def discover_log_files(base_path: Path) -> list[LogFileInfo]:
    """Discover the base log file and rotated variants.

    Rotated variants are discovered by matching ``<base>.X`` and
    ``<base>.X.gz`` siblings in the same directory.

    :param base_path: Path to the base log file.
    :return: Sorted list (newest first) of discovered files.
    """

    base_path = base_path.expanduser()

    candidates: list[Path] = []
    if base_path.exists():
        candidates.append(base_path)

    parent = base_path.parent
    stem = base_path.name

    if parent.exists() and parent.is_dir():
        for p in parent.iterdir():
            name = p.name
            if name == stem:
                continue
            if name.startswith(stem + "."):
                candidates.append(p)

    seen: set[Path] = set()
    files: list[LogFileInfo] = []

    for path in candidates:
        if path in seen:
            continue
        seen.add(path)

        try:
            stat = path.stat()
        except OSError:
            continue

        if not path.is_file():
            continue

        file_id = path.name
        files.append(
            LogFileInfo(
                file_id=file_id,
                path=path,
                size=int(stat.st_size),
                modified_at=datetime.fromtimestamp(stat.st_mtime).isoformat(
                    timespec="seconds"
                ),
            )
        )

    def rotation_key(info: LogFileInfo) -> tuple[int, float, str]:
        """Sort the base file first, then numbered rotations newest-first."""
        if info.file_id == stem:
            return (0, 0.0, info.file_id)

        rotated = info.file_id[len(stem) + 1 :]
        if rotated.endswith(".gz"):
            rotated = rotated[:-3]
        try:
            return (1, float(int(rotated)), info.file_id)
        except ValueError:
            pass

        try:
            modified = info.path.stat().st_mtime
        except OSError:
            modified = 0.0
        return (2, -modified, info.file_id)

    files.sort(key=rotation_key)
    return files


def resolve_log_file_id(base_path: Path, file_id: str) -> Path | None:
    """Resolve a file_id to a Path if it is allowlisted by discovery.

    The allowlist is the set of files discovered from the configured base path
    and its rotated variants (same directory). The resolved path must remain
    inside the base directory.
    """

    allowed = {f.path.name: f.path for f in discover_log_files(base_path)}
    p = allowed.get(file_id)
    if p is None:
        return None

    try:
        resolved = p.resolve()
        base_dir = base_path.expanduser().resolve().parent
        if base_dir not in resolved.parents and resolved != base_dir:
            return None
    except OSError:
        return None

    return p


_TIMESTAMP_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:Z|[+-]\d{2}:?\d{2})?)"
)
_SECRET_ASSIGNMENT_RE = re.compile(
    r"\b(password|passwd|token|api[_-]?key|secret|authorization|"
    r"access[_-]?token|refresh[_-]?token|client[_-]?secret)\b"
    r"(['\"]?)"
    r"(\s*[=:]\s*)"
    r"(['\"]?)"
    r"([^\s,'\"\]}]+)",
    re.IGNORECASE,
)
_AUTHORIZATION_RE = re.compile(
    r"\b(authorization\b)(['\"]?)(\s*[=:]\s*)(['\"]?)"
    r"(?:bearer\s+|basic\s+)?[^\s,'\"\]}]+",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"\b(bearer\s+)([A-Za-z0-9._~+/-]+=*)", re.IGNORECASE)


def _local_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone().replace(tzinfo=None)


def _parse_log_timestamp(line: str) -> datetime | None:
    """Parse the ISO-like timestamp at the start of a log line."""
    match = _TIMESTAMP_RE.match(line)
    if not match:
        return None

    raw = match.group(1)
    if len(raw) > 10 and raw[10] == " ":
        raw = f"{raw[:10]}T{raw[11:]}"
    if raw.endswith("Z"):
        raw = f"{raw[:-1]}+00:00"
    if re.search(r"[+-]\d{4}$", raw):
        raw = f"{raw[:-2]}:{raw[-2:]}"

    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return _local_naive(parsed)


def _scrub_secret_line(line: str) -> str:
    """Redact obvious key/value secrets from one log line."""

    def assignment(match: re.Match[str]) -> str:
        key, key_quote, separator, value_quote, _value = match.groups()
        return f"{key}{key_quote}{separator}{value_quote}<redacted>"

    line = _AUTHORIZATION_RE.sub(
        lambda match: (
            f"{match.group(1)}{match.group(2)}{match.group(3)}"
            f"{match.group(4)}<redacted>"
        ),
        line,
    )
    line = _BEARER_RE.sub(lambda match: f"{match.group(1)}<redacted>", line)
    return _SECRET_ASSIGNMENT_RE.sub(assignment, line)


def _iter_lines_reverse(path: Path) -> Iterable[str]:
    """Yield the lines of a plain log file backwards without reading it all."""
    if path.suffix == ".gz":
        try:
            lines = list(_open_text(path))
        except OSError:
            return
        yield from reversed(lines)
        return

    try:
        with path.open("rb") as raw_file:
            try:
                mapped = mmap.mmap(raw_file.fileno(), 0, access=mmap.ACCESS_READ)
            except OSError, ValueError:
                return
            with mapped:
                end = len(mapped)
                ends_with_newline = end > 0 and mapped[end - 1 : end] == b"\n"
                first = True
                while end > 0:
                    newline = mapped.rfind(b"\n", 0, end)
                    if newline == -1:
                        raw = mapped[:end]
                        end = 0
                    else:
                        raw = mapped[newline + 1 : end]
                        end = newline

                    if first:
                        first = False
                        if ends_with_newline and raw == b"":
                            continue
                    if raw.endswith(b"\r"):
                        raw = raw[:-1]
                    yield raw.decode("utf-8", errors="replace") + "\n"
    except OSError:
        return


def extract_windowed_log(
    paths: Iterable[Path],
    *,
    since: datetime,
    max_chars: int = 4_000_000,
    scrub_secrets: bool = True,
) -> dict[str, Any]:
    """Extract the newest log entries inside a time window.

    ``paths`` must be ordered newest first, as returned by
    :func:`discover_log_files`. Lines without a timestamp are treated as
    continuations of the preceding timestamped log entry, so tracebacks stay
    attached to their first line. When the result is too large, the oldest
    complete entries are omitted and ``truncated`` is true.

    :param paths: Log files to scan, newest first.
    :type paths: Iterable[Path]
    :param since: Start of the window; naive values are local time.
    :type since: datetime
    :param max_chars: Maximum characters in the returned raw log body.
    :type max_chars: int
    :param scrub_secrets: Redact obvious key/value secrets when true.
    :type scrub_secrets: bool
    :return: Extraction result with text, metadata and truncation state.
    :rtype: dict[str, Any]
    """
    since_local = _local_naive(since)
    max_chars = max(1, min(int(max_chars), 8_000_000))

    # Tuples are (entry text, line count, timestamp, file name). The scan is
    # backwards, so this list is ordered newest-to-oldest until reversed below.
    entries_reverse: list[tuple[str, int, datetime, str]] = []
    chars = 0
    truncated = False
    stop_scanning = False

    for path in paths:
        if stop_scanning:
            break
        pending_continuation: list[str] = []
        for raw_line in _iter_lines_reverse(path):
            line = raw_line if raw_line.endswith("\n") else f"{raw_line}\n"
            stamp = _parse_log_timestamp(line)
            if stamp is None:
                pending_continuation.append(line)
                continue
            if stamp < since_local:
                stop_scanning = True
                pending_continuation = []
                break

            entry_lines = [line, *reversed(pending_continuation)]
            pending_continuation = []
            if scrub_secrets:
                entry_lines = [_scrub_secret_line(item) for item in entry_lines]
            entry = "".join(entry_lines)
            entries_reverse.append((entry, len(entry_lines), stamp, path.name))
            chars += len(entry)

            if chars > max_chars:
                truncated = True
                stop_scanning = True
                break

    while entries_reverse and chars > max_chars:
        removed, _line_count, _stamp, _file_name = entries_reverse.pop()
        chars -= len(removed)

    entries = list(reversed(entries_reverse))
    text = "".join(entry for entry, _count, _stamp, _name in entries)
    files: list[str] = []
    for _entry, _count, _stamp, file_name in entries:
        if file_name not in files:
            files.append(file_name)

    first_stamp = entries[0][2] if entries else None
    last_stamp = entries[-1][2] if entries else None
    return {
        "text": text,
        "line_count": sum(count for _entry, count, _stamp, _name in entries),
        "char_count": len(text),
        "truncated": truncated,
        "files": files,
        "first_timestamp": first_stamp.isoformat() if first_stamp else None,
        "last_timestamp": last_stamp.isoformat() if last_stamp else None,
    }


def _open_text(path: Path | LogSnapshot) -> Iterable[str]:
    if isinstance(path, LogSnapshot):
        yield from (f"{line}\n" for line in path.lines)
    elif path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
            yield from f
    else:
        with path.open("rt", encoding="utf-8", errors="replace") as f:
            yield from f


def tail_text(
    path: Path | LogSnapshot, *, max_lines: int = 200, max_chars: int = 200_000
) -> str:
    """Read the tail of a log file.

    For plain text files this seeks backwards from EOF to limit reads.
    For gzip files it falls back to streaming and retaining the last
    ``max_lines``.

    :param path: Log file path, or the last lines of a log that is not a file.
    :param max_lines: Maximum lines returned.
    :param max_chars: Maximum characters returned.
    :return: Tail content.
    """

    max_lines = max(0, min(int(max_lines), 10_000))
    max_chars = max(0, min(int(max_chars), 2_000_000))

    if max_lines == 0 or max_chars == 0:
        return ""

    if isinstance(path, LogSnapshot) or path.suffix == ".gz":
        buf: deque[str] = deque(maxlen=max_lines)
        for line in _open_text(path):
            buf.append(line)
        out = "".join(buf)
        if len(out) > max_chars:
            out = out[-max_chars:]
        return out

    try:
        with path.open("rb") as f:
            f.seek(0, os.SEEK_END)
            end = f.tell()
            block_size = 8192
            data = b""
            pos = end

            while (
                pos > 0 and data.count(b"\n") <= max_lines + 1 and len(data) < max_chars
            ):
                read_size = min(block_size, pos)
                pos -= read_size
                f.seek(pos)
                data = f.read(read_size) + data

            text = data.decode("utf-8", errors="replace")
    except OSError:
        text = "".join(_open_text(path))

    lines = text.splitlines(keepends=True)
    out = "".join(lines[-max_lines:])
    if len(out) > max_chars:
        out = out[-max_chars:]
    return out


@dataclass(frozen=True)
class LogBlock:
    """A contiguous block of log lines returned from search."""

    file_id: str
    start_line: int
    end_line: int
    lines: list[str]


def read_file_lines(
    path: Path | LogSnapshot, start_line: int, end_line: int
) -> list[str]:
    """Read a specific range of lines from a file.

    :param path: Path to the file, or the last lines of a log that is not a file
    :param start_line: 1-based line number to start from
    :param end_line: 1-based line number to end at (inclusive)
    :return: List of lines in the specified range
    """
    if isinstance(path, LogSnapshot):
        first = path.first_line
        return path.lines[max(0, start_line - first) : max(0, end_line - first + 1)]

    if not path.exists() or not path.is_file():
        return []

    lines = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for current_line, line in enumerate(f, 1):
                if current_line > end_line:
                    break
                if current_line >= start_line:
                    lines.append(line.rstrip("\n\r"))
    except OSError, UnicodeDecodeError:
        return []

    return lines


def _merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not ranges:
        return []

    ranges.sort()
    merged: list[tuple[int, int]] = [ranges[0]]
    for start, end in ranges[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def search_with_context(
    path: Path | LogSnapshot,
    *,
    query: str,
    before: int = 3,
    after: int = 3,
    max_matches: int = 200,
    max_chars: int = 400_000,
    case_sensitive: bool = False,
) -> dict[str, Any]:
    """Search for one or more terms and return surrounding context blocks.

    :param path: Log file path, or the last lines of a log that is not a file.
    :param query: Search query. Multiple lines are treated as OR terms.
    :param before: Context lines before each match.
    :param after: Context lines after each match.
    :param max_matches: Maximum matches considered.
    :param max_chars: Maximum returned output size.
    :param case_sensitive: Whether matching is case sensitive.
    :return: A dict containing plain/markdown content plus structured blocks.
    """

    before = max(0, min(int(before), 200))
    after = max(0, min(int(after), 200))
    max_matches = max(0, min(int(max_matches), 5000))
    max_chars = max(0, min(int(max_chars), 2_000_000))

    if not isinstance(query, str) or not query:
        return {
            "matches": 0,
            "blocks": [],
            "truncated": False,
            "truncated_by_max_chars": False,
            "truncated_by_max_matches": False,
        }

    terms = [t.strip() for t in query.splitlines() if t.strip()]
    if not terms:
        return {
            "matches": 0,
            "blocks": [],
            "truncated": False,
            "truncated_by_max_chars": False,
            "truncated_by_max_matches": False,
        }

    needles = terms if case_sensitive else [t.lower() for t in terms]
    first = path.first_line if isinstance(path, LogSnapshot) else 1

    match_lines: list[int] = []
    ranges: list[tuple[int, int]] = []
    truncated_by_max_matches = False

    for idx, line in enumerate(_open_text(path), start=first):
        hay = line if case_sensitive else line.lower()
        if any(needle in hay for needle in needles):
            match_lines.append(idx)
            ranges.append((max(first, idx - before), idx + after))
            if len(match_lines) >= max_matches:
                truncated_by_max_matches = True
                break

    merged = _merge_ranges(ranges)
    if not merged:
        return {
            "matches": 0,
            "blocks": [],
            "truncated": False,
            "truncated_by_max_chars": False,
            "truncated_by_max_matches": False,
        }

    blocks: list[LogBlock] = []
    current_idx = 0
    current_range = merged[current_idx]
    start, end = current_range
    current_lines: list[str] = []

    total_chars = 0
    truncated = False
    truncated_by_max_chars = False

    for idx, line in enumerate(_open_text(path), start=first):
        while idx > end:
            blocks.append(
                LogBlock(
                    file_id=path.name,
                    start_line=start,
                    end_line=end,
                    lines=current_lines,
                )
            )
            current_idx += 1
            if current_idx >= len(merged):
                break
            start, end = merged[current_idx]
            current_lines = []

        if current_idx >= len(merged):
            break

        if start <= idx <= end:
            s = line.rstrip("\n")
            total_chars += len(s) + 1
            if total_chars > max_chars:
                truncated = True
                truncated_by_max_chars = True
                break
            current_lines.append(s)

    if current_idx < len(merged) and current_lines and not truncated:
        blocks.append(
            LogBlock(
                file_id=path.name,
                start_line=start,
                end_line=end,
                lines=current_lines,
            )
        )

    plain = "\n\n".join(
        "\n".join(block.lines) for block in blocks if block.lines
    ).strip("\n")
    markdown = f"```text\n{plain}\n```" if plain else ""

    truncated = truncated or truncated_by_max_matches

    return {
        "matches": len(match_lines),
        "match_lines": match_lines,
        "blocks": [
            {
                "file_id": b.file_id,
                "start_line": b.start_line,
                "end_line": b.end_line,
                "lines": b.lines,
            }
            for b in blocks
        ],
        "plain": plain,
        "markdown": markdown,
        "truncated": truncated,
        "truncated_by_max_chars": truncated_by_max_chars,
        "truncated_by_max_matches": truncated_by_max_matches,
    }


def resolve_file_id(hass: HomeAssistant, file_id: str) -> Path | None:
    base = get_configured_log_path(hass)
    allowed = {f.path.name: f.path for f in discover_log_files(base)}
    p = allowed.get(file_id)
    if p is None:
        return None

    try:
        resolved = p.resolve()
        base_dir = base.expanduser().resolve().parent
        if base_dir not in resolved.parents and resolved != base_dir:
            return None
    except OSError:
        return None

    return p
