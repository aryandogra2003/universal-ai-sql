"""Execution-accuracy comparison: do two result sets contain the same answer?

Rows are compared as multisets (order-insensitive). Values are normalized (numbers rounded
to 2 decimals, 12 == 12.0, strings trimmed). A prediction may carry extra columns (e.g. an id
next to a name): each gold column is matched to a predicted column holding the same values,
then rows are compared on those columns only.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

from app.ai.serialize import to_jsonable


def normalize(value: Any) -> Any:
    value = to_jsonable(value)  # raw driver values (Decimal, date...) -> what the API returns
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        if isinstance(value, float) and not math.isfinite(value):
            return str(value)
        return round(float(value), 2)
    if isinstance(value, str):
        s = value.strip()
        try:  # numeric strings (e.g. Decimal rendered as text) compare as numbers
            return round(float(s), 2) if s and s.replace(".", "", 1).lstrip("-").isdigit() else s
        except ValueError:
            return s
    return str(value)


def results_match(gold: list[list[Any]], pred: list[list[Any]]) -> bool:
    gold_n = [tuple(normalize(v) for v in row) for row in gold]
    pred_n = [tuple(normalize(v) for v in row) for row in pred]
    if len(gold_n) != len(pred_n):
        return False
    if Counter(gold_n) == Counter(pred_n):
        return True
    if not gold_n:
        return True
    width_g, width_p = len(gold_n[0]), len(pred_n[0])
    if width_p < width_g:
        return False

    # Map each gold column to an unused predicted column with the same multiset of values.
    pred_cols = [Counter(r[i] for r in pred_n) for i in range(width_p)]
    mapping: list[int] = []
    for j in range(width_g):
        gold_col = Counter(r[j] for r in gold_n)
        match = next((i for i in range(width_p) if i not in mapping and pred_cols[i] == gold_col), None)
        if match is None:
            return False
        mapping.append(match)
    projected = Counter(tuple(r[i] for i in mapping) for r in pred_n)
    return projected == Counter(gold_n)
