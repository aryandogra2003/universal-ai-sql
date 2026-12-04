"""Robustly pull JSON and SQL out of model output."""

from __future__ import annotations

import json
import re
from typing import Any

_FENCE = re.compile(r"```(?:json|sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_SQL_START = re.compile(r"\b(WITH|SELECT)\b", re.IGNORECASE)


def parse_json_object(text: str) -> dict[str, Any] | None:
    """The first JSON object in `text` (bare, fenced, or embedded in prose), or None."""
    candidates = [text.strip()]
    candidates += [m.group(1).strip() for m in _FENCE.finditer(text)]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(value, dict):
            return value
    return None


def extract_sql(text: str) -> tuple[str | None, str]:
    """(sql, explanation) from a generation. sql is None when the model declined."""
    obj = parse_json_object(text)
    if obj is not None and "sql" in obj:
        sql = obj.get("sql")
        explanation = str(obj.get("explanation") or "")
        return (sql.strip() if isinstance(sql, str) and sql.strip() else None), explanation

    for match in _FENCE.finditer(text):
        body = match.group(1).strip()
        if _SQL_START.match(body):
            return body, ""
    found = _SQL_START.search(text)
    if found:
        return text[found.start() :].strip().rstrip("`").strip(), ""
    return None, text.strip()[:300]
