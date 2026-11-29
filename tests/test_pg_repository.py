"""Інтеграційні тести з реальним PostgreSQL. Запуск:
   TEST_DATABASE_URL=postgresql://logs:pw@localhost:5432/logs pytest tests/test_pg_repository.py"""
import json
import os

import pytest

from app.models import LogQuery

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL не задано")


@pytest.fixture
def pg(settings):
    pytest.importorskip("psycopg_pool")
    from app.pg_repository import PostgresRepository
    r = PostgresRepository(os.environ["TEST_DATABASE_URL"])
    r.ping()
    with r.pool.connection() as c:
        c.execute("TRUNCATE logs RESTART IDENTITY")
    yield r
    r.close()


def test_roundtrip_dedup_search_and_export(pg, settings):
    from app.ingest import IngestService
    svc = IngestService(pg, settings)
    batch = [{"timestamp": f"2026-11-28T10:00:{i:02d}Z", "level": "ERROR" if i % 2 else "INFO",
              "source": "s", "message": f"Подія 100% _{i}"} for i in range(10)]
    assert svc.ingest(json.dumps(batch), "json").accepted == 10
    assert svc.ingest(json.dumps(batch), "json").duplicates == 10
    assert pg.search(LogQuery(q="100% _3")).total == 1               # спецсимволи LIKE екрановано
    page = pg.search(LogQuery(levels=["ERROR"], sort_by="timestamp", order="asc", page_size=2, page=2))
    assert page.total == 5 and len(page.items) == 2
    assert len(list(pg.iter_all(LogQuery(), 1000))) == 10
    assert pg.sources() == ["s"]
    assert pg.purge_older_than(1) == 10
