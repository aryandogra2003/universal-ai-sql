"""Convert database values into JSON-safe values for the API and the LLM."""

from __future__ import annotations

import base64
import datetime as dt
import decimal
import math
import uuid
from typing import Any

_MAX_BINARY_PREVIEW = 32


def to_jsonable(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, decimal.Decimal):
        if not value.is_finite():
            return str(value)
        # Integral decimals become ints; others floats (adequate for display and charts).
        return int(value) if value == value.to_integral_value() and abs(value) < 2**53 else float(value)
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return str(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, bytes | bytearray | memoryview):
        raw = bytes(value)
        preview = base64.b64encode(raw[:_MAX_BINARY_PREVIEW]).decode()
        return f"<{len(raw)} bytes: {preview}{'…' if len(raw) > _MAX_BINARY_PREVIEW else ''}>"
    if isinstance(value, list | tuple | set):
        return [to_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    return str(value)


def rows_to_jsonable(rows: list[list[Any]]) -> list[list[Any]]:
    return [[to_jsonable(v) for v in row] for row in rows]
