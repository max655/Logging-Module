"""Парсер текстових логів за шаблоном (регулярний вираз з іменованими групами)."""
from __future__ import annotations

import re
from typing import Iterable

from app.models import LogEntry
from .base import ParseError, Parser, normalize_level, parse_timestamp

REQUIRED_GROUPS = {"timestamp", "level", "message"}
_KV = re.compile(r"(?<![\w.])([A-Za-z_][\w.\-]{0,40})=(\"[^\"]*\"|'[^']*'|[^\s,;]+)")


class TextParser(Parser):
    name = "text"

    def __init__(self, pattern: str, extract_kv: bool = True):
        try:
            self.regex = re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"некоректний шаблон TEXT_LOG_PATTERN: {exc}") from None
        missing = REQUIRED_GROUPS - set(self.regex.groupindex)
        if missing:
            raise ValueError("у шаблоні немає груп: " + ", ".join(sorted(missing)))
        self.extract_kv = extract_kv

    def split(self, payload: str) -> Iterable[tuple[int, str]]:
        lines = [(i, l.rstrip("\r")) for i, l in enumerate(payload.splitlines(), 1) if l.strip()]
        if not lines:
            raise ParseError("порожній вхід")
        return lines

    def parse_one(self, raw: str, default_source: str | None) -> LogEntry:
        m = self.regex.match(raw.strip())
        if not m:
            raise ParseError("рядок не відповідає шаблону логу")
        g = {k: v for k, v in m.groupdict().items() if v is not None}
        src = g.get("source") or default_source
        if not src:
            raise ParseError("відсутнє джерело (source)")
        message = g["message"]
        attrs: dict = {k: v for k, v in g.items() if k not in ("timestamp", "level", "source", "message")}
        if self.extract_kv:
            for k, v in _KV.findall(message):
                attrs.setdefault(k, v.strip("\"'"))
        return LogEntry(
            timestamp=parse_timestamp(g["timestamp"]), level=normalize_level(g["level"]),
            source=src[:128], message=message, attributes=attrs, raw=raw,
        )
