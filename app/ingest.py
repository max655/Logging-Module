"""Сервіс приймання: парсинг -> валідація -> маскування -> запис. Помилки окремих записів не зупиняють партію."""
from __future__ import annotations

from pydantic import ValidationError

from app.config import Settings
from app.models import IngestResult, LogEntry, ParseIssue
from app.parsers import Parser, build_registry, detect_format
from app.parsers.base import clip, make_fingerprint
from app.repository import LogRepository
from app.sanitize import redact_raw, redact_text, redact_value


class BatchTooLarge(ValueError):
    pass


class UnknownFormat(ValueError):
    pass


class IngestService:
    def __init__(self, repo: LogRepository, settings: Settings, parsers: dict[str, Parser] | None = None):
        self.repo = repo
        self.settings = settings
        self.parsers = parsers or build_registry(settings)

    def ingest(self, payload: str, fmt: str | None = None, source: str | None = None,
               filename: str | None = None) -> IngestResult:
        fmt = fmt or detect_format(filename, payload)
        parser = self.parsers.get(fmt)
        if parser is None:
            raise UnknownFormat(f"невідомий формат '{fmt}', доступні: {', '.join(self.parsers)}")

        parsed, issues = parser.parse(payload, source)
        total = len(parsed) + len(issues)
        if total > self.settings.max_batch_size:
            raise BatchTooLarge(f"у партії {total} записів, ліміт {self.settings.max_batch_size}")

        entries: list[LogEntry] = []
        for idx, entry in parsed:
            try:
                entries.append(self._finalize(entry))
            except (ValidationError, ValueError) as exc:
                issues.append(ParseIssue(index=idx, reason=f"помилка валідації: {exc}", raw=clip(entry.raw)))

        inserted = self.repo.add_many(entries) if entries else 0   # StorageUnavailable йде нагору
        issues.sort(key=lambda i: i.index)
        return IngestResult(received=total, accepted=inserted, duplicates=len(entries) - inserted,
                            failed=len(issues), errors=issues[:100])

    def _finalize(self, e: LogEntry) -> LogEntry:
        msg = redact_text(e.message.strip())
        if not msg:
            raise ValueError("порожнє повідомлення")
        limit = self.settings.max_message_len
        attrs = redact_value(e.attributes)
        if len(msg) > limit:
            msg, attrs["truncated"] = msg[:limit], True
        raw = redact_raw(e.raw) if (self.settings.store_raw and e.raw) else None
        out = e.model_copy(update={"message": msg, "attributes": attrs, "raw": raw,
                                   "source": e.source.strip()})
        if not out.source:
            raise ValueError("порожнє джерело")
        out.fingerprint = make_fingerprint(out)
        return out
