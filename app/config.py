"""Налаштування модуля. Усе береться зі змінних середовища (див. .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

DEFAULT_TEXT_PATTERN = (
    r"^(?P<timestamp>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
    r"\s+\[?(?P<level>[A-Za-z]+)\]?"
    r"\s+(?P<source>[\w.\-/]+):?"
    r"\s+(?P<message>.*)$"
)


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    database_url: str = ""
    ingest_api_key: str = ""   # ключ для сервісів, що надсилають логи
    read_api_key: str = ""     # ключ для перегляду та експорту
    text_pattern: str = DEFAULT_TEXT_PATTERN
    max_batch_size: int = 5000          # записів в одному запиті
    max_body_bytes: int = 10 * 1024 * 1024
    max_message_len: int = 8000
    store_raw: bool = True              # зберігати оригінальне повідомлення
    retention_days: int = 30            # 0 = не видаляти
    export_max_rows: int = 200_000
    page_size_max: int = 500
    cors_origins: tuple[str, ...] = field(default_factory=tuple)

    @staticmethod
    def from_env() -> "Settings":
        e = os.environ
        s = Settings(
            database_url=e.get("DATABASE_URL", ""),
            ingest_api_key=e.get("INGEST_API_KEY", ""),
            read_api_key=e.get("READ_API_KEY", ""),
            text_pattern=e.get("TEXT_LOG_PATTERN", DEFAULT_TEXT_PATTERN),
            max_batch_size=int(e.get("MAX_BATCH_SIZE", 5000)),
            max_body_bytes=int(e.get("MAX_BODY_BYTES", 10 * 1024 * 1024)),
            max_message_len=int(e.get("MAX_MESSAGE_LEN", 8000)),
            store_raw=e.get("STORE_RAW", "true").lower() in ("1", "true", "yes"),
            retention_days=int(e.get("RETENTION_DAYS", 30)),
            export_max_rows=int(e.get("EXPORT_MAX_ROWS", 200_000)),
            cors_origins=tuple(x for x in e.get("CORS_ORIGINS", "").split(",") if x),
        )
        s.validate()
        return s

    def validate(self) -> None:
        missing = [n for n, v in (("DATABASE_URL", self.database_url),
                                  ("INGEST_API_KEY", self.ingest_api_key),
                                  ("READ_API_KEY", self.read_api_key)) if not v]
        if missing:
            raise ConfigError("Не задано обов'язкові змінні: " + ", ".join(missing))
