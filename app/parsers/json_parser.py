"""Парсер структурованих JSON-логів: об'єкт, масив об'єктів або NDJSON (по рядку)."""
from __future__ import annotations

import json
from typing import Any, Iterable

from app.models import LogEntry
from .base import ParseError, Parser, normalize_level, parse_timestamp

ALIASES = {
    "timestamp": ("timestamp", "time", "ts", "@timestamp", "datetime", "date"),
    "level": ("level", "severity", "lvl", "levelname", "log_level"),
    "source": ("source", "service", "logger", "app", "application", "name"),
    "message": ("message", "msg", "text", "event"),
}


def _pick(obj: dict, field: str) -> tuple[Any, str | None]:
    for key in ALIASES[field]:
        if key in obj and obj[key] not in (None, ""):
            return obj[key], key
    return None, None


class JsonParser(Parser):
    name = "json"

    def split(self, payload: str) -> Iterable[tuple[int, str]]:
        text = payload.strip().lstrip("﻿")
        if not text:
            raise ParseError("порожній вхід")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as whole_err:
            # можливо, це NDJSON: по одному об'єкту в рядку
            lines = [(i, l) for i, l in enumerate(text.splitlines(), 1) if l.strip()]
            if len(lines) <= 1:
                raise ParseError(f"некоректний JSON: {whole_err.msg} (рядок {whole_err.lineno})") from None
            return lines
        items = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("logs"), list):   # {"logs": [...]}
            items = data["logs"]
        return [(i, json.dumps(it, ensure_ascii=False)) for i, it in enumerate(items, 1)]

    def parse_one(self, raw: str, default_source: str | None) -> LogEntry:
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ParseError(f"некоректний JSON: {exc.msg}") from None
        if not isinstance(obj, dict):
            raise ParseError("запис має бути JSON-об'єктом")

        ts, ts_key = _pick(obj, "timestamp")
        lvl, lvl_key = _pick(obj, "level")
        src, src_key = _pick(obj, "source")
        msg, msg_key = _pick(obj, "message")
        src = src if src is not None else default_source
        if src is None:
            raise ParseError("відсутнє джерело (source)")
        if msg is None:
            raise ParseError("відсутнє повідомлення (message)")
        if not isinstance(msg, str):
            msg = json.dumps(msg, ensure_ascii=False)
        used = {ts_key, lvl_key, src_key, msg_key}
        attrs = {k: v for k, v in obj.items() if k not in used}
        if isinstance(obj.get("attributes"), dict):         # явний блок attributes розгортаємо
            attrs = {**{k: v for k, v in attrs.items() if k != "attributes"}, **obj["attributes"]}
        return LogEntry(
            timestamp=parse_timestamp(ts), level=normalize_level(lvl),
            source=str(src)[:128], message=msg, attributes=attrs, raw=raw,
        )
