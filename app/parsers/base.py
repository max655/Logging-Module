"""Спільні утиліти парсерів і базовий інтерфейс."""
from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Iterable

from app.models import LEVEL_ALIASES, NUMERIC_LEVELS, LogEntry, ParseIssue


class ParseError(ValueError):
    """Запис некоректний; текст помилки показується користувачу."""


def parse_timestamp(value: Any) -> datetime:
    if value is None or value == "":
        raise ParseError("відсутній час події (timestamp)")
    if isinstance(value, bool):
        raise ParseError(f"некоректний час події: {value!r}")
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().replace(".", "", 1).isdigit()):
        num = float(value)
        if num > 1e11:      # мілісекунди
            num /= 1000.0
        try:
            return datetime.fromtimestamp(num, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            raise ParseError(f"некоректний час події: {value!r}") from None
    if not isinstance(value, str):
        raise ParseError(f"некоректний тип часу події: {type(value).__name__}")
    s = value.strip().replace(",", ".")
    if " " in s and "T" not in s:
        s = s.replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        raise ParseError(f"не вдалося розпізнати час події: {value!r}") from None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def normalize_level(value: Any) -> str:
    if value is None or value == "":
        raise ParseError("відсутній рівень (level)")
    if isinstance(value, bool):
        raise ParseError(f"невідомий рівень: {value!r}")
    if isinstance(value, (int, float)):
        n = int(value)
        for limit, name in ((10, "DEBUG"), (20, "INFO"), (30, "WARNING"), (40, "ERROR"), (50, "CRITICAL")):
            if n <= limit:
                return name
        return "CRITICAL"
    level = LEVEL_ALIASES.get(str(value).strip().upper())
    if level is None:
        raise ParseError(f"невідомий рівень: {value!r}")
    return level


def make_fingerprint(entry: LogEntry) -> str:
    """Відбиток для виявлення дублікатів (повторне надсилання тієї самої партії)."""
    payload = json.dumps(
        [entry.timestamp.isoformat(), entry.level, entry.source, entry.message,
         entry.attributes, entry.raw],
        sort_keys=True, ensure_ascii=False, default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def clip(text: str | None, n: int = 300) -> str | None:
    if text is None:
        return None
    return text if len(text) <= n else text[:n] + "…"


class Parser(ABC):
    """Контракт парсера. Новий формат = новий клас + реєстрація в registry."""
    name: str

    @abstractmethod
    def split(self, payload: str) -> Iterable[tuple[int, str]]:
        """Розбиває вхід на окремі записи: (номер, сирий текст)."""

    @abstractmethod
    def parse_one(self, raw: str, default_source: str | None) -> LogEntry:
        """Розбирає один запис або кидає ParseError."""

    def parse(self, payload: str, default_source: str | None = None
              ) -> tuple[list[tuple[int, LogEntry]], list[ParseIssue]]:
        ok: list[tuple[int, LogEntry]] = []
        bad: list[ParseIssue] = []
        try:
            chunks = list(self.split(payload))
        except ParseError as exc:
            return [], [ParseIssue(index=1, reason=str(exc), raw=clip(payload))]
        for idx, raw in chunks:
            try:
                ok.append((idx, self.parse_one(raw, default_source)))
            except ParseError as exc:
                bad.append(ParseIssue(index=idx, reason=str(exc), raw=clip(raw)))
            except Exception as exc:  # непередбачена помилка не має зупиняти партію
                bad.append(ParseIssue(index=idx, reason=f"внутрішня помилка розбору: {exc}", raw=clip(raw)))
        return ok, bad
