"""Рядки та записи демо-сервісів мають розбиратися парсерами модуля."""
import random

from app.config import DEFAULT_TEXT_PATTERN
from app.parsers import JsonParser, TextParser
from demo_services import orders_service, payments_service


def test_orders_records_parse_except_the_intentionally_broken_one():
    rng = random.Random(1)
    records = [orders_service.make_record(rng) for _ in range(400)]
    import json
    ok, bad = JsonParser().parse(json.dumps(records))
    assert len(ok) > 350 and 0 < len(bad) < 30
    assert all("level" not in records[b.index - 1] for b in bad)


def test_payments_lines_parse_except_the_intentionally_broken_one():
    rng = random.Random(2)
    lines = [payments_service.make_line(rng) for _ in range(400)]
    ok, bad = TextParser(DEFAULT_TEXT_PATTERN).parse("\n".join(lines))
    assert len(ok) > 350 and 0 < len(bad) < 30
    assert all("некоректний рядок" in lines[b.index - 1] for b in bad)
    assert {e.level for _, e in ok} >= {"INFO", "WARNING", "ERROR"}
