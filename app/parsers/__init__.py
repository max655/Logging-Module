"""Реєстр парсерів. Щоб додати формат: реалізувати Parser і зареєструвати тут."""
from __future__ import annotations

from app.config import Settings
from .base import ParseError, Parser
from .json_parser import JsonParser
from .text_parser import TextParser

__all__ = ["ParseError", "Parser", "JsonParser", "TextParser", "build_registry", "detect_format"]


def build_registry(settings: Settings) -> dict[str, Parser]:
    return {"json": JsonParser(), "text": TextParser(settings.text_pattern)}


def detect_format(filename: str | None, content: str) -> str:
    name = (filename or "").lower()
    if name.endswith((".json", ".jsonl", ".ndjson")):
        return "json"
    if name.endswith((".txt", ".log")):
        return "text"
    return "json" if content.lstrip().startswith(("{", "[")) else "text"
