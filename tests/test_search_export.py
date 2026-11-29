import csv
import io
import json
from datetime import datetime, timezone

from app.export import to_csv, to_json
from app.models import LogQuery


def load(service):
    rows = [
        ("2026-11-28T10:00:00Z", "INFO", "orders", "Замовлення створено", {"id": 1}),
        ("2026-11-28T10:05:00Z", "ERROR", "orders", "Помилка 100% оплати", {"id": 2}),
        ("2026-11-28T10:10:00Z", "WARNING", "payments", "Повторна спроба", {"id": 3}),
        ("2026-11-28T10:15:00Z", "ERROR", "payments", "=cmd|' /C calc'!A0", {"id": 4}),
        ("2026-11-28T10:20:00Z", "DEBUG", "payments", "snake_case value", {}),
    ]
    service.ingest(json.dumps([{"timestamp": t, "level": l, "source": s, "message": m, **a}
                               for t, l, s, m, a in rows]), "json")


def test_search_filter_sort_paginate(repo, service):
    load(service)
    assert repo.search(LogQuery(q="помилка")).total == 1                     # без урахування регістру
    assert repo.search(LogQuery(q="100%")).total == 1
    assert repo.search(LogQuery(levels=["ERROR", "WARNING"])).total == 3
    assert repo.search(LogQuery(source="payments")).total == 3
    t = datetime(2026, 11, 28, 10, 7, tzinfo=timezone.utc)
    assert repo.search(LogQuery(time_from=t)).total == 3
    assert repo.search(LogQuery(time_to=t)).total == 2
    asc = repo.search(LogQuery(sort_by="timestamp", order="asc")).items
    assert [r.level for r in asc][0] == "INFO"
    by_level = repo.search(LogQuery(sort_by="level", order="desc")).items
    assert by_level[0].level == "ERROR"
    p1 = repo.search(LogQuery(page=1, page_size=2, order="asc"))
    p3 = repo.search(LogQuery(page=3, page_size=2, order="asc"))
    assert (p1.total, p1.pages, len(p1.items), len(p3.items)) == (5, 3, 2, 1)
    seen = {r.id for pg in (1, 2, 3) for r in repo.search(LogQuery(page=pg, page_size=2)).items}
    assert len(seen) == 5                                                    # сторінки не перетинаються


def test_csv_export_is_utf8_with_filters_and_injection_guard(repo, service):
    load(service)
    rows = repo.iter_all(LogQuery(source="payments", levels=["ERROR"]), 1000)
    data = b"".join(to_csv(rows))
    assert data.startswith(b"\xef\xbb\xbf")
    parsed = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    assert parsed[0] == ["id", "timestamp", "level", "source", "message", "attributes"]
    assert len(parsed) == 2 and parsed[1][4].startswith("'=")                # =cmd... екрановано
    # кирилиця не псується
    full = b"".join(to_csv(repo.iter_all(LogQuery(q="Замовлення"), 10))).decode("utf-8-sig")
    assert "Замовлення створено" in full


def test_json_export_valid_utf8_and_raw_option(repo, service):
    load(service)
    out = b"".join(to_json(repo.iter_all(LogQuery(levels=["INFO"]), 10)))
    data = json.loads(out.decode("utf-8"))
    assert len(data) == 1 and data[0]["message"] == "Замовлення створено" and "raw" not in data[0]
    with_raw = json.loads(b"".join(to_json(repo.iter_all(LogQuery(levels=["INFO"]), 10), include_raw=True)))
    assert "raw" in with_raw[0]
    assert json.loads(b"".join(to_json(iter([])))) == []


def test_export_respects_row_limit(repo, service):
    load(service)
    assert len(list(repo.iter_all(LogQuery(), 2))) == 2


def test_csv_streams_large_exports(repo, service):
    batch = [{"timestamp": "2026-11-28T10:00:00Z", "level": "INFO", "source": "s", "message": f"m{i}"}
             for i in range(100)]
    service.ingest(json.dumps(batch), "json")
    chunks = list(to_csv(repo.iter_all(LogQuery(), 1000)))
    assert len(b"".join(chunks).decode("utf-8-sig").splitlines()) == 101
