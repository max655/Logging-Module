"""Сховище на PostgreSQL (psycopg 3 + пул з'єднань)."""
from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from app.models import LEVELS, LogEntry, LogQuery, Page, StoredLog
from app.repository import StorageUnavailable

SORT_COLUMNS = {"timestamp": "ts", "level": "level_rank", "source": "source", "id": "id"}
SELECT = "SELECT id, ts AS timestamp, level, source, message, attributes, raw, fingerprint, ingested_at FROM logs"


def _like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class PostgresRepository:
    def __init__(self, dsn: str, min_size: int = 1, max_size: int = 10):
        # open=False: застосунок стартує, навіть якщо БД ще піднімається
        self.pool = ConnectionPool(dsn, min_size=min_size, max_size=max_size, open=False,
                                   timeout=5, kwargs={"row_factory": dict_row})
        self._opened = False
        self._ready = False
        self._lock = threading.Lock()

    # --- життєвий цикл -----------------------------------------------------
    def _ensure(self) -> None:
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            try:
                if not self._opened:
                    self.pool.open(wait=False)
                    self._opened = True
                schema = (Path(__file__).parent / "schema.sql").read_text(encoding="utf-8")
                with self.pool.connection() as conn:
                    conn.execute(schema)
                self._ready = True
            except Exception as exc:
                raise StorageUnavailable(f"база даних недоступна: {exc}") from exc

    def _run(self, fn):
        self._ensure()
        try:
            return fn()
        except (psycopg.OperationalError, psycopg.InterfaceError, PoolTimeout) as exc:
            raise StorageUnavailable(f"база даних недоступна: {exc}") from exc

    def ping(self) -> None:
        def go():
            with self.pool.connection() as conn:
                conn.execute("SELECT 1")
        self._run(go)

    def close(self) -> None:
        if self._opened:
            self.pool.close()

    # --- запис -------------------------------------------------------------
    def add_many(self, entries: list[LogEntry]) -> int:
        if not entries:
            return 0
        cols = list(zip(*[(e.timestamp, e.level, LEVELS.index(e.level), e.source, e.message,
                           json.dumps(e.attributes, ensure_ascii=False, default=str), e.raw, e.fingerprint)
                          for e in entries]))
        sql = """
            INSERT INTO logs (ts, level, level_rank, source, message, attributes, raw, fingerprint)
            SELECT t, l, r, s, m, a::jsonb, w, f
            FROM unnest(%s::timestamptz[], %s::text[], %s::smallint[], %s::text[], %s::text[],
                        %s::text[], %s::text[], %s::text[]) AS x(t, l, r, s, m, a, w, f)
            ON CONFLICT (fingerprint) DO NOTHING
        """

        def go() -> int:
            with self.pool.connection() as conn:          # одна транзакція на партію
                cur = conn.execute(sql, [list(c) for c in cols])
                return cur.rowcount
        return self._run(go)

    # --- вибірка -----------------------------------------------------------
    @staticmethod
    def _where(q: LogQuery) -> tuple[str, list[Any]]:
        conds: list[str] = []
        params: list[Any] = []
        if q.q:
            like = f"%{_like_escape(q.q)}%"
            conds.append("(message ILIKE %s OR attributes::text ILIKE %s)")
            params += [like, like]
        if q.levels:
            conds.append("level = ANY(%s)")
            params.append([l.upper() for l in q.levels])
        if q.source:
            conds.append("source = %s")
            params.append(q.source)
        if q.time_from:
            conds.append("ts >= %s")
            params.append(q.time_from)
        if q.time_to:
            conds.append("ts <= %s")
            params.append(q.time_to)
        return (" WHERE " + " AND ".join(conds)) if conds else "", params

    @staticmethod
    def _order(q: LogQuery) -> str:
        col = SORT_COLUMNS[q.sort_by]            # білий список -> безпечно для SQL
        d = "ASC" if q.order == "asc" else "DESC"
        return f" ORDER BY {col} {d}, id {d}"

    def search(self, query: LogQuery) -> Page:
        where, params = self._where(query)

        def go() -> Page:
            with self.pool.connection() as conn:
                total = conn.execute("SELECT count(*) AS n FROM logs" + where, params).fetchone()["n"]
                rows = conn.execute(
                    SELECT + where + self._order(query) + " LIMIT %s OFFSET %s",
                    params + [query.page_size, (query.page - 1) * query.page_size]).fetchall()
            return Page(items=[StoredLog(**r) for r in rows], total=total, page=query.page,
                        page_size=query.page_size, pages=max(1, math.ceil(total / query.page_size)))
        return self._run(go)

    def iter_all(self, query: LogQuery, limit: int) -> Iterator[StoredLog]:
        """Потокова вибірка серверним курсором: не завантажує все в пам'ять."""
        self._ensure()
        where, params = self._where(query)
        try:
            with self.pool.connection() as conn:
                with conn.cursor(name="export_cur") as cur:
                    cur.itersize = 1000
                    cur.execute(SELECT + where + self._order(query) + " LIMIT %s", params + [limit])
                    for row in cur:
                        yield StoredLog(**row)
        except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
            raise StorageUnavailable(f"база даних недоступна: {exc}") from exc

    def sources(self) -> list[str]:
        def go():
            with self.pool.connection() as conn:
                return [r["source"] for r in conn.execute("SELECT DISTINCT source FROM logs ORDER BY 1")]
        return self._run(go)

    def purge_older_than(self, days: int) -> int:
        def go() -> int:
            with self.pool.connection() as conn:
                return conn.execute("DELETE FROM logs WHERE ts < now() - make_interval(days => %s)",
                                    [days]).rowcount
        return self._run(go)

