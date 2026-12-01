from datetime import UTC, datetime

from gplugd_exporter import parsers


def test_number():
    assert parsers.number(3) == 3.0
    assert parsers.number(0.454) == 0.454
    assert parsers.number(True) == 1.0
    assert parsers.number("3") is None
    assert parsers.number(None) is None


def test_scaled_hides_float_noise():
    assert parsers.scaled(0.461, 1000) == 461.0
    assert parsers.scaled(162, 1024) == 165888.0
    assert parsers.scaled(None, 1000) is None


def test_parse_duration():
    assert parsers.parse_duration("0T19:46:23") == 19 * 3600 + 46 * 60 + 23
    assert parsers.parse_duration("2T00:00:10") == 2 * 86400 + 10
    assert parsers.parse_duration("bogus") is None
    assert parsers.parse_duration(None) is None


def test_parse_utc_timestamp():
    expected = datetime(2026, 12, 1, 18, 5, 1, tzinfo=UTC).timestamp()
    assert parsers.parse_utc_timestamp("2026-12-01T18:05:01Z") == expected
    assert parsers.parse_utc_timestamp("2026-12-01T18:05:01") == expected
    # Unsynced clock (Tasmota starts at the epoch) is rejected.
    assert parsers.parse_utc_timestamp("1970-01-01T00:00:12") is None
    assert parsers.parse_utc_timestamp("") is None


def test_utc_offset_seconds():
    assert parsers.utc_offset_seconds("2026-12-01T18:05:01Z", "2026-12-01T19:05:01") == 3600
    assert parsers.utc_offset_seconds("2026-07-01T18:05:01Z", "2026-07-01T20:05:02") == 7200
    assert parsers.utc_offset_seconds(None, "2026-07-01T20:05:02") is None


def test_local_hhmm_to_timestamp():
    ts = parsers.local_hhmm_to_timestamp("08:22", "2026-12-01T19:05:01", 3600)
    assert ts == datetime(2026, 12, 1, 7, 22, tzinfo=UTC).timestamp()
    assert parsers.local_hhmm_to_timestamp("--:--", "2026-12-01T19:05:01", 3600) is None
    assert parsers.local_hhmm_to_timestamp("08:22", "2026-12-01T19:05:01", None) is None


def test_parse_ratio():
    assert parsers.parse_ratio("418/699") == (418.0, 699.0)
    assert parsers.parse_ratio("418") is None
    assert parsers.parse_ratio("a/b") is None


def test_parse_int():
    assert parsers.parse_int("FFFF", 16) == 65535
    assert parsers.parse_int("0", 2) == 0
    assert parsers.parse_int("101", 2) == 5
    assert parsers.parse_int("", 2) is None
    assert parsers.parse_int("xyz", 16) is None


def test_decode_hex_ascii():
    assert parsers.decode_hex_ascii("3145535230303030303432") == "1ESR0000042"
    assert parsers.decode_hex_ascii("zz") is None
    assert parsers.decode_hex_ascii("0001") is None
