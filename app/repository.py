"""Інтерфейс сховища та in-memory реалізація (для тестів і розробки)."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Iterator, Protocol

from app.models import LEVELS, LogEntry, LogQuery, Page, StoredLog


class StorageUnavailable(RuntimeError):
    """База даних недоступна."""


class LogRepository(Protocol):
    def add_many(self, entries: list[LogEntry]) -> int: ...          # повертає кількість нових
    def search(self, query: LogQuery) -> Page: ...
    def iter_all(self, query: LogQuery, limit: int) -> Iterator[StoredLog]: ...
    def sources(self) -> list[str]: ...
    def purge_older_than(self, days: int) -> int: ...
    def ping(self) -> None: ...                                      # кидає StorageUnavailable
    def close(self) -> None: ...


def matches(e: LogEntry, q: LogQuery) -> bool:
    if q.q:
        needle = q.q.lower()
        if needle not in e.message.lower() and needle not in str(e.attributes).lower():
            return False
    if q.levels and e.level not in {l.upper() for l in q.levels}:
        return False
    if q.source and e.source != q.source:
        return False
    if q.time_from and e.timestamp < q.time_from:
        return False
    if q.time_to and e.timestamp > q.time_to:
        return False
    return True


class InMemoryRepository:
    def __init__(self) -> None:
        self._rows: list[StoredLog] = []
        self._seen: set[str] = set()
        self._next_id = 1
        self.available = True       # тести можуть «вимкнути» базу

    def _check(self) -> None:
        if not self.available:
            raise StorageUnavailable("база даних недоступна")

    def add_many(self, entries: list[LogEntry]) -> int:
        self._check()
        added = 0
        for e in entries:
            if e.fingerprint in self._seen:
                continue
            self._seen.add(e.fingerprint)
            self._rows.append(StoredLog(**e.model_dump(), id=self._next_id,
                                        ingested_at=datetime.now(timezone.utc)))
            self._next_id += 1
            added += 1
        return added

    def _filtered(self, q: LogQuery) -> list[StoredLog]:
        rows = [r for r in self._rows if matches(r, q)]
        key = {"timestamp": lambda r: r.timestamp, "id": lambda r: r.id,
               "source": lambda r: r.source, "level": lambda r: LEVELS.index(r.level)}[q.sort_by]
        rows.sort(key=lambda r: (key(r), r.id), reverse=q.order == "desc")
        return rows

    def search(self, query: LogQuery) -> Page:
        self._check()
        rows = self._filtered(query)
        start = (query.page - 1) * query.page_size
        return Page(items=rows[start:start + query.page_size], total=len(rows), page=query.page,
                    page_size=query.page_size, pages=max(1, math.ceil(len(rows) / query.page_size)))

    def iter_all(self, query: LogQuery, limit: int) -> Iterator[StoredLog]:
        self._check()
        yield from self._filtered(query)[:limit]

    def sources(self) -> list[str]:
        self._check()
        return sorted({r.source for r in self._rows})

    def purge_older_than(self, days: int) -> int:
        self._check()
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        before = len(self._rows)
        self._rows = [r for r in self._rows if r.timestamp >= cutoff]
        return before - len(self._rows)

    def ping(self) -> None:
        self._check()

    def close(self) -> None:
        pass
