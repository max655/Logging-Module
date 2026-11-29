"""Перевірка API-ключів (порівняння за постійний час)."""
from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, Request


def _check(given: str | None, expected: str) -> bool:
    return bool(given) and hmac.compare_digest(given.encode(), expected.encode())


def require_ingest(request: Request, x_api_key: str | None = Header(default=None)) -> None:
    if not _check(x_api_key, request.app.state.settings.ingest_api_key):
        raise HTTPException(401, "Невірний або відсутній API-ключ (заголовок X-API-Key)")


def require_read(request: Request, x_api_key: str | None = Header(default=None)) -> None:
    if not _check(x_api_key, request.app.state.settings.read_api_key):
        raise HTTPException(401, "Невірний або відсутній API-ключ (заголовок X-API-Key)")
