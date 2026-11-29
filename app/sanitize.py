"""Маскування секретів: паролі й токени не потрапляють до бази у відкритому вигляді."""
from __future__ import annotations

import json
import re
from typing import Any

MASK = "***"
SENSITIVE_KEY = re.compile(
    r"(pass(word|wd)?|pwd|secret|token|api[_-]?key|authorization|auth|credential|private[_-]?key|cookie|session)",
    re.I,
)
# key=value / key: value у вільному тексті
_KV = re.compile(
    r"(?P<k>\b[\w.\-]*(?:pass(?:word|wd)?|pwd|secret|token|api[_-]?key|authorization)[\w.\-]*)"
    r"(?P<q>[\"']?)(?P<sep>\s*[=:]\s*)(?P<v>\"[^\"]*\"|'[^']*'|\S+)",
    re.I,
)
_BEARER = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=\-]{8,}")
_URL_CRED = re.compile(r"(?P<scheme>[a-z][a-z0-9+.\-]*://)(?P<user>[^:/\s@]+):(?P<pw>[^@\s]+)@", re.I)


def redact_text(text: str) -> str:
    text = _URL_CRED.sub(lambda m: f"{m['scheme']}{m['user']}:{MASK}@", text)
    text = _BEARER.sub(lambda m: f"{m.group(1)} {MASK}", text)
    return _KV.sub(lambda m: f"{m['k']}{m['q']}{m['sep']}{MASK}", text)


def redact_value(value: Any, key: str | None = None) -> Any:
    if key is not None and SENSITIVE_KEY.search(key):
        return MASK
    if isinstance(value, dict):
        return {k: redact_value(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def redact_raw(raw: str) -> str:
    """Оригінальний запис: якщо це JSON — маскуємо структурно, інакше як текст."""
    if raw.lstrip().startswith(("{", "[")):
        try:
            return json.dumps(redact_value(json.loads(raw)), ensure_ascii=False)
        except ValueError:
            pass
    return redact_text(raw)
