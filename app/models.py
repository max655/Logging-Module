"""Єдиний (нормалізований) формат запису та моделі відповідей."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
LEVEL_ALIASES = {
    "TRACE": "DEBUG", "DBG": "DEBUG", "DEBUG": "DEBUG",
    "INFO": "INFO", "INFORMATION": "INFO", "NOTICE": "INFO", "I": "INFO",
    "WARN": "WARNING", "WARNING": "WARNING", "W": "WARNING",
    "ERR": "ERROR", "ERROR": "ERROR", "E": "ERROR", "SEVERE": "ERROR",
    "CRIT": "CRITICAL", "CRITICAL": "CRITICAL", "FATAL": "CRITICAL", "EMERG": "CRITICAL",
    "ALERT": "CRITICAL",
}
# числові рівні (syslog-подібні та python logging)
NUMERIC_LEVELS = {10: "DEBUG", 20: "INFO", 30: "WARNING", 40: "ERROR", 50: "CRITICAL"}


class LogEntry(BaseModel):
    """Нормалізований запис журналу."""
    timestamp: datetime
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    source: str = Field(min_length=1, max_length=128)
    message: str
    attributes: dict[str, Any] = Field(default_factory=dict)
    raw: str | None = None
    fingerprint: str = ""


class StoredLog(LogEntry):
    id: int
    ingested_at: datetime | None = None


class ParseIssue(BaseModel):
    """Помилка обробки одного запису; решта партії не страждає."""
    index: int                 # номер запису (JSON) або рядка (текст), з 1
    reason: str
    raw: str | None = None     # усічений фрагмент для діагностики


class IngestResult(BaseModel):
    received: int = 0
    accepted: int = 0
    duplicates: int = 0
    failed: int = 0
    errors: list[ParseIssue] = Field(default_factory=list)


class LogQuery(BaseModel):
    q: str | None = None
    levels: list[str] = Field(default_factory=list)
    source: str | None = None
    time_from: datetime | None = None
    time_to: datetime | None = None
    sort_by: Literal["timestamp", "level", "source", "id"] = "timestamp"
    order: Literal["asc", "desc"] = "desc"
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1)


class Page(BaseModel):
    items: list[StoredLog]
    total: int
    page: int
    page_size: int
    pages: int
