"""The individual LLM-backed steps: intent analysis, SQL generation, result interpretation."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Literal

from app.ai import prompts
from app.ai.parsing import extract_sql, parse_json_object
from app.llm import LLMProvider, LLMResponse, Message

logger = logging.getLogger(__name__)


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0
    providers: list[str] = field(default_factory=list)

    def add(self, response: LLMResponse) -> None:
        self.prompt_tokens += response.prompt_tokens
        self.completion_tokens += response.completion_tokens
        self.calls += 1
        if response.provider not in self.providers:
            self.providers.append(response.provider)


@dataclass(frozen=True)
class Intent:
    kind: Literal["data_question", "ambiguous", "chit_chat"]
    message: str | None = None  # clarification question or chit-chat reply


@dataclass(frozen=True)
class Generation:
    sql: str | None
    explanation: str


@dataclass(frozen=True)
class Interpretation:
    summary: str
    chart: dict[str, str] | None


async def analyze_intent(
    llm: LLMProvider, usage: Usage, *, question: str, dialect: str, table_names: list[str]
) -> Intent:
    messages: list[Message] = [
        {
            "role": "system",
            "content": prompts.INTENT_SYSTEM.format(
                dialect=prompts.DIALECT_LABEL.get(dialect, dialect),
                tables=", ".join(table_names[:200]),
            ),
        },
        {"role": "user", "content": question},
    ]
    response = await llm.complete(messages, json_mode=True, max_tokens=200)
    usage.add(response)
    obj = parse_json_object(response.text) or {}
    kind = obj.get("intent")
    if kind == "ambiguous" and obj.get("clarification"):
        return Intent("ambiguous", str(obj["clarification"]))
    if kind == "chit_chat":
        return Intent("chit_chat", str(obj.get("reply") or "I can answer questions about your data."))
    return Intent("data_question")  # default: unparseable output shouldn't block the question


def sql_messages(*, question: str, schema_text: str, dialect: str, max_rows: int) -> list[Message]:
    system = prompts.SQL_SYSTEM.format(
        dialect=prompts.DIALECT_LABEL.get(dialect, dialect),
        dialect_hint=prompts.DIALECT_HINTS.get(dialect, ""),
        max_rows=max_rows,
        schema=schema_text,
    )
    return [
        {"role": "system", "content": system},
        *prompts.sql_few_shot(dialect),
        {"role": "user", "content": f"Question: {question}"},
    ]


async def generate_sql(llm: LLMProvider, usage: Usage, messages: list[Message]) -> Generation:
    """Run one generation turn. `messages` is extended with the assistant reply (for retries)."""
    response = await llm.complete(messages, json_mode=True, max_tokens=1200)
    usage.add(response)
    messages.append({"role": "assistant", "content": response.text})
    sql, explanation = extract_sql(response.text)
    return Generation(sql, explanation)


def add_retry_feedback(messages: list[Message], sql: str, error: str) -> None:
    messages.append({"role": "user", "content": prompts.SQL_RETRY.format(sql=sql, error=error)})


async def interpret(
    llm: LLMProvider,
    usage: Usage,
    *,
    question: str,
    sql: str,
    columns: list[str],
    rows: list[list[Any]],
    truncated: bool,
    send_rows: bool,
    sample_size: int,
) -> Interpretation:
    if not rows:
        return Interpretation("The query ran successfully but returned no rows.", None)

    fallback_chart = heuristic_chart(columns, rows)
    if send_rows:
        sample = rows[:sample_size]
        rows_block = "Rows (first {} shown):\n{}".format(
            len(sample), "\n".join(json.dumps(r, default=str) for r in sample)
        )
    else:
        rows_block = "(Row values are withheld for privacy; describe the result shape only.)"
    messages: list[Message] = [
        {"role": "system", "content": prompts.INTERPRET_SYSTEM},
        {
            "role": "user",
            "content": prompts.INTERPRET_USER.format(
                question=question,
                sql=sql,
                columns=", ".join(columns),
                row_count=len(rows),
                truncated=" (truncated at the row limit)" if truncated else "",
                rows_block=rows_block,
            ),
        },
    ]
    try:
        response = await llm.complete(messages, json_mode=True, max_tokens=400)
    except Exception:
        logger.warning("Interpretation failed; returning results without a summary", exc_info=True)
        return Interpretation(f"Returned {len(rows)} row(s).", fallback_chart)
    usage.add(response)
    obj = parse_json_object(response.text) or {}
    summary = str(obj.get("summary") or f"Returned {len(rows)} row(s).")
    return Interpretation(summary, valid_chart(obj.get("chart"), columns, rows) or fallback_chart)


def _is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _numeric_columns(columns: list[str], rows: list[list[Any]]) -> set[str]:
    numeric = set()
    for i, col in enumerate(columns):
        values = [r[i] for r in rows[:50] if r[i] is not None]
        if values and all(_is_number(v) for v in values):
            numeric.add(col)
    return numeric


def valid_chart(chart: Any, columns: list[str], rows: list[list[Any]]) -> dict[str, str] | None:
    if not isinstance(chart, dict):
        return None
    kind, x, y = chart.get("type"), chart.get("x"), chart.get("y")
    if kind == "none":
        return {"type": "none", "x": "", "y": ""}
    if kind not in ("bar", "line", "pie") or x not in columns or y not in columns or x == y:
        return None
    if y not in _numeric_columns(columns, rows) or len(rows) < 2:
        return None
    if kind == "pie" and len(rows) > 8:
        kind = "bar"
    return {"type": kind, "x": x, "y": y}


def heuristic_chart(columns: list[str], rows: list[list[Any]]) -> dict[str, str] | None:
    """A sensible default when the model gives none: first label column vs first number."""
    if len(rows) < 2 or len(columns) < 2:
        return None
    numeric = _numeric_columns(columns, rows)
    labels = [c for c in columns if c not in numeric]
    values = [c for c in columns if c in numeric]
    if not labels or not values:
        return None
    x = labels[0]
    time_like = any(w in x.lower() for w in ("date", "month", "year", "day", "week", "time", "period"))
    return {"type": "line" if time_like else "bar", "x": x, "y": values[0]}
