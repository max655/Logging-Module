import json

import pytest

from app.ingest import BatchTooLarge, UnknownFormat
from app.models import LogQuery
from app.repository import StorageUnavailable


def rec(i, **kw):
    return {"timestamp": f"2026-11-28T10:00:{i % 60:02d}Z", "level": "INFO", "source": "svc",
            "message": f"message {i}", **kw}


def test_valid_and_invalid_records_in_one_batch(service, repo):
    batch = [rec(1), {"level": "INFO", "source": "s", "message": "no ts"}, rec(2)]
    res = service.ingest(json.dumps(batch), "json")
    assert (res.received, res.accepted, res.failed, res.duplicates) == (3, 2, 1, 0)
    assert res.errors[0].index == 2
    assert repo.search(LogQuery()).total == 2          # коректні записи не втрачені


def test_resending_same_batch_does_not_duplicate(service, repo):
    payload = json.dumps([rec(1), rec(2)])
    service.ingest(payload, "json")
    res = service.ingest(payload, "json")
    assert (res.accepted, res.duplicates) == (0, 2)
    assert repo.search(LogQuery()).total == 2


def test_duplicates_inside_one_batch(service, repo):
    res = service.ingest(json.dumps([rec(1), rec(1)]), "json")
    assert (res.accepted, res.duplicates) == (1, 1)


def test_secrets_are_masked_before_storage(service, repo):
    service.ingest(json.dumps([rec(1, password="p1", message="login password=p2 ok", api_key="k")]), "json")
    row = repo.search(LogQuery()).items[0]
    blob = json.dumps(row.model_dump(mode="json"), ensure_ascii=False)
    assert "p1" not in blob and "p2" not in blob and '"k"' not in blob


def test_raw_can_be_disabled(repo, settings):
    from dataclasses import replace
    from app.ingest import IngestService
    svc = IngestService(repo, replace(settings, store_raw=False))
    svc.ingest(json.dumps([rec(1)]), "json")
    assert repo.search(LogQuery()).items[0].raw is None


def test_long_message_truncated(repo, settings):
    from dataclasses import replace
    from app.ingest import IngestService
    svc = IngestService(repo, replace(settings, max_message_len=10))
    svc.ingest(json.dumps([rec(1, message="x" * 50)]), "json")
    row = repo.search(LogQuery()).items[0]
    assert len(row.message) == 10 and row.attributes["truncated"] is True


def test_text_ingest_with_errors(service, repo):
    text = ("2026-11-28 10:00:01,120 [INFO] a: ok one\nbroken\n"
            "2026-11-28 10:00:02,000 [ERROR] a: ok two\n")
    res = service.ingest(text, "text")
    assert (res.accepted, res.failed) == (2, 1)


def test_file_import_autodetects_format(service):
    res = service.ingest(json.dumps([rec(1)]), None, filename="data.json")
    assert res.accepted == 1
    res = service.ingest("2026-11-28 10:00:01,120 [INFO] a: hi", None, filename="x.txt")
    assert res.accepted == 1


def test_all_invalid_batch_reports_everything(service):
    res = service.ingest("garbage\nmore garbage", "text")
    assert (res.accepted, res.failed, res.received) == (0, 2, 2)


def test_batch_limit_and_unknown_format(service):
    with pytest.raises(BatchTooLarge):
        service.ingest(json.dumps([rec(i) for i in range(101)]), "json")
    with pytest.raises(UnknownFormat):
        service.ingest("x", "xml")


def test_database_down_raises_and_nothing_is_lost_silently(service, repo):
    repo.available = False
    with pytest.raises(StorageUnavailable):
        service.ingest(json.dumps([rec(1)]), "json")
    repo.available = True
    assert service.ingest(json.dumps([rec(1)]), "json").accepted == 1      # повторна відправка проходить
