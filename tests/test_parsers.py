import json
from datetime import timezone

import pytest

from app.config import DEFAULT_TEXT_PATTERN
from app.parsers import JsonParser, TextParser, detect_format
from app.parsers.base import ParseError, normalize_level, parse_timestamp


def test_json_single_object_with_attributes():
    ok, bad = JsonParser().parse(json.dumps({
        "timestamp": "2026-11-28T10:00:00Z", "level": "info", "source": "api", "message": "привіт",
        "user_id": 5}))
    assert not bad and len(ok) == 1
    e = ok[0][1]
    assert (e.level, e.source, e.message) == ("INFO", "api", "привіт")
    assert e.attributes == {"user_id": 5}
    assert e.timestamp.tzinfo is not None


def test_json_aliases_array_and_ndjson():
    arr = json.dumps([{"time": 1700000000, "severity": "WARN", "service": "a", "msg": "x"},
                      {"@timestamp": "2026-01-01 10:00:00,250", "lvl": "fatal", "app": "b", "text": "y"}])
    ok, bad = JsonParser().parse(arr)
    assert [e.level for _, e in ok] == ["WARNING", "CRITICAL"] and not bad
    nd = '{"ts":"2026-01-01T00:00:00Z","level":"error","source":"s","message":"m1"}\n' \
         '{"ts":"2026-01-01T00:00:01Z","level":"info","source":"s","message":"m2"}\n'
    ok, bad = JsonParser().parse(nd)
    assert len(ok) == 2 and not bad


def test_json_bad_records_do_not_stop_batch():
    payload = json.dumps([
        {"timestamp": "2026-01-01T00:00:00Z", "level": "INFO", "source": "s", "message": "good"},
        {"level": "INFO", "source": "s", "message": "no time"},
        {"timestamp": "2026-01-01T00:00:00Z", "level": "LOUD", "source": "s", "message": "bad level"},
        {"timestamp": "2026-01-01T00:00:00Z", "level": "INFO", "message": "no source"},
        "string, not object", 42,
        {"timestamp": "not-a-date", "level": "INFO", "source": "s", "message": "bad ts"},
    ])
    ok, bad = JsonParser().parse(payload)
    assert [i for i, _ in ok] == [1]
    assert sorted(b.index for b in bad) == [2, 3, 4, 5, 6, 7]
    assert all(b.reason for b in bad)


def test_json_default_source_used():
    ok, bad = JsonParser().parse('{"timestamp":"2026-01-01T00:00:00Z","level":"INFO","message":"m"}', "fallback")
    assert ok[0][1].source == "fallback"


@pytest.mark.parametrize("payload", ["", "   ", "{broken json", "[1, 2"])
def test_json_invalid_whole_payload(payload):
    ok, bad = JsonParser().parse(payload)
    assert not ok and len(bad) == 1


def test_text_default_pattern():
    p = TextParser(DEFAULT_TEXT_PATTERN)
    ok, bad = p.parse(
        "2026-11-28 10:00:01,120 [WARN] billing: Повільний запит duration_ms=1840 user=\"Іван П\"\n"
        "2026-11-28T10:00:02Z ERROR billing: oops\n"
        "garbage line\n")
    assert len(ok) == 2 and [b.index for b in bad] == [3]
    e = ok[0][1]
    assert e.level == "WARNING" and e.source == "billing"
    assert e.attributes == {"duration_ms": "1840", "user": "Іван П"}
    assert e.timestamp.microsecond == 120000 and e.timestamp.tzinfo == timezone.utc


def test_text_custom_pattern_extra_groups_become_attributes():
    pat = r"^(?P<level>[A-Z]+)\|(?P<timestamp>[\d\- :]+)\|(?P<source>\w+)\|(?P<host>[\w.]+)\|(?P<message>.*)$"
    ok, bad = TextParser(pat).parse("ERROR|2026-11-28 10:00:00|svc|srv1.local|boom")
    assert not bad and ok[0][1].attributes["host"] == "srv1.local"


def test_text_pattern_must_have_required_groups():
    with pytest.raises(ValueError):
        TextParser(r"^(?P<message>.*)$")
    with pytest.raises(ValueError):
        TextParser(r"(unclosed")


def test_text_requires_source_when_pattern_lacks_it():
    pat = r"^(?P<timestamp>\S+) (?P<level>\w+) (?P<message>.*)$"
    p = TextParser(pat)
    ok, bad = p.parse("2026-01-01T00:00:00Z INFO hi")
    assert not ok and "джерело" in bad[0].reason
    ok, bad = p.parse("2026-01-01T00:00:00Z INFO hi", "default-src")
    assert ok[0][1].source == "default-src"


def test_timestamp_and_level_helpers():
    assert parse_timestamp("2026-01-01T10:00:00+02:00").hour == 8
    assert parse_timestamp(1700000000000).year == 2023       # мілісекунди
    assert normalize_level(30) == "WARNING" and normalize_level("Err") == "ERROR"
    for bad in (None, "", True, [], {}, "2026-13-45"):
        with pytest.raises(ParseError):
            parse_timestamp(bad)
    with pytest.raises(ParseError):
        normalize_level("nonsense")


def test_detect_format():
    assert detect_format("a.txt", "{}") == "text"
    assert detect_format("a.JSON", "x") == "json"
    assert detect_format(None, ' [{"a":1}]') == "json"
    assert detect_format(None, "2026 line") == "text"
