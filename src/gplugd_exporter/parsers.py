"""Pure helpers that turn Tasmota's JSON values into Prometheus-friendly numbers.

Tasmota encodes many values as strings (durations, timestamps, hex bitmasks,
"used/total" ratios) and reports memory sizes in KiB. Every helper returns
``None`` for missing or malformed input so the caller can simply skip the metric.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta, timezone

KIB = 1024
MHZ = 1_000_000

# Tasmota treats any clock before this as "not yet synchronised" (START_VALID_TIME).
_MIN_VALID_TIME = datetime(2016, 1, 1, tzinfo=UTC)

_DURATION_RE = re.compile(r"^(\d+)T(\d{1,2}):(\d{2}):(\d{2})$")
_HHMM_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def number(value: object) -> float | None:
    """Return ``value`` as a float if it is a JSON number (or bool), else ``None``."""
    if isinstance(value, bool | int | float):
        return float(value)
    return None


def scaled(value: object, factor: float) -> float | None:
    """Multiply a JSON number by ``factor`` (e.g. kW -> W, KiB -> bytes)."""
    n = number(value)
    if n is None:
        return None
    # Rounding hides float noise such as 0.461 * 1000 = 461.00000000000006.
    return round(n * factor, 6)


def parse_duration(value: object) -> float | None:
    """Parse Tasmota's ``<days>T<hh>:<mm>:<ss>`` duration (``0T19:46:23``) into seconds."""
    if not isinstance(value, str):
        return None
    match = _DURATION_RE.match(value.strip())
    if not match:
        return None
    days, hours, minutes, seconds = (int(g) for g in match.groups())
    return float(((days * 24 + hours) * 60 + minutes) * 60 + seconds)


def parse_datetime(value: object) -> datetime | None:
    """Parse an ISO-8601 timestamp as printed by Tasmota; naive results stay naive."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def parse_utc_timestamp(value: object) -> float | None:
    """Unix timestamp for a UTC datetime string, or ``None`` if the clock was not synced."""
    dt = parse_datetime(value)
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    if dt < _MIN_VALID_TIME:
        return None
    return dt.timestamp()


def utc_offset_seconds(utc_value: object, local_value: object) -> float | None:
    """Device's current UTC offset (incl. DST) from its ``UTC`` and ``Local`` fields."""
    utc = parse_datetime(utc_value)
    local = parse_datetime(local_value)
    if utc is None or local is None:
        return None
    delta = local.replace(tzinfo=None) - utc.replace(tzinfo=None)
    # Both fields come from the same response; round away a possible second tick.
    return float(round(delta.total_seconds() / 60) * 60)


def local_hhmm_to_timestamp(hhmm: object, local_now: object, offset: float | None) -> float | None:
    """Convert a local ``HH:MM`` time on the device's current date into a Unix timestamp."""
    if not isinstance(hhmm, str) or offset is None:
        return None
    match = _HHMM_RE.match(hhmm.strip())
    local = parse_datetime(local_now)
    if not match or local is None:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23 or minutes > 59:
        return None
    tz = timezone(timedelta(seconds=offset))
    return datetime.combine(local.date(), time(hours, minutes), tzinfo=tz).timestamp()


def parse_ratio(value: object) -> tuple[float, float] | None:
    """Parse a ``used/total`` string such as ``"418/699"``."""
    if not isinstance(value, str) or "/" not in value:
        return None
    used, _, total = value.partition("/")
    try:
        return float(int(used)), float(int(total))
    except ValueError:
        return None


def parse_int(value: object, base: int) -> float | None:
    """Parse an integer encoded as a string in ``base`` (``"FFFF"``, ``"0101"``)."""
    if isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return float(int(value.strip(), base))
    except ValueError:
        return None


def decode_hex_ascii(value: object) -> str | None:
    """Decode a hex-encoded ASCII string (DSMR equipment identifiers are sent this way)."""
    if not isinstance(value, str):
        return None
    try:
        text = bytes.fromhex(value.strip()).decode("ascii")
    except ValueError:
        return None
    return text if text.isprintable() else None
