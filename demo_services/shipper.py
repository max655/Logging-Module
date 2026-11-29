"""Мінімальний клієнт для надсилання логів у Logging Module (лише stdlib).
Буферизує записи й повторює відправку з затримкою, якщо модуль недоступний."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections import deque


class Shipper:
    def __init__(self, base_url: str, api_key: str, kind: str = "json", source: str | None = None,
                 max_buffer: int = 10_000):
        self.url = base_url.rstrip("/") + ("/api/v1/logs" if kind == "json" else "/api/v1/logs/text")
        if source:
            self.url += f"?source={source}"
        self.kind, self.api_key = kind, api_key
        self.buffer: deque = deque(maxlen=max_buffer)

    def emit(self, record) -> None:
        self.buffer.append(record)

    def flush(self) -> bool:
        if not self.buffer:
            return True
        batch = list(self.buffer)
        if self.kind == "json":
            body, ctype = json.dumps(batch, ensure_ascii=False).encode(), "application/json"
        else:
            body, ctype = "\n".join(batch).encode(), "text/plain; charset=utf-8"
        req = urllib.request.Request(self.url, data=body, method="POST",
                                     headers={"Content-Type": ctype, "X-API-Key": self.api_key})
        try:
            with urllib.request.urlopen(req, timeout=5):
                pass
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 413, 422):          # повторна відправка не допоможе
                self.buffer.clear()
                return False
            return False                              # 5xx/401 — лишаємо в буфері
        except (urllib.error.URLError, OSError):
            return False
        for _ in batch:
            self.buffer.popleft()
        return True

    def flush_with_retry(self, attempts: int = 5) -> bool:
        for n in range(attempts):
            if self.flush():
                return True
            time.sleep(min(2 ** n, 15))
        return False
