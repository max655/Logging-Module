"""Потоковий експорт у CSV і JSON (UTF-8)."""
from __future__ import annotations

import csv
import io
import json
from typing import Iterable, Iterator

from app.models import StoredLog

CSV_COLUMNS = ["id", "timestamp", "level", "source", "message", "attributes", "raw"]
UTF8_BOM = "﻿"        # щоб Excel правильно відкривав кирилицю


def _safe_cell(v: str) -> str:
    """Захист від CSV-ін'єкції: клітинки, що починаються з = + - @, екрануються."""
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def to_csv(rows: Iterable[StoredLog], include_raw: bool = False, bom: bool = True) -> Iterator[bytes]:
    cols = CSV_COLUMNS if include_raw else CSV_COLUMNS[:-1]
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(cols)
    yield ((UTF8_BOM if bom else "") + buf.getvalue()).encode("utf-8")
    buf.seek(0), buf.truncate()
    for n, r in enumerate(rows, 1):
        row = [r.id, r.timestamp.isoformat(), r.level, _safe_cell(r.source), _safe_cell(r.message),
               _safe_cell(json.dumps(r.attributes, ensure_ascii=False, default=str))]
        if include_raw:
            row.append(_safe_cell(r.raw or ""))
        writer.writerow(row)
        if n % 500 == 0:
            yield buf.getvalue().encode("utf-8")
            buf.seek(0), buf.truncate()
    tail = buf.getvalue()
    if tail:
        yield tail.encode("utf-8")


def to_json(rows: Iterable[StoredLog], include_raw: bool = False) -> Iterator[bytes]:
    """Масив JSON, що формується потоково."""
    yield b"["
    first = True
    for r in rows:
        d = r.model_dump(mode="json", exclude={"fingerprint"} | (set() if include_raw else {"raw"}))
        yield (b"" if first else b",") + b"\n" + json.dumps(d, ensure_ascii=False).encode("utf-8")
        first = False
    yield b"\n]\n"
