"""The individual LLM-backed steps: intent analysis, SQL generation, result interpretation."""

from __future__ import annotations

import json
import logging
import re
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
class Turn:
    """One earlier exchange in a chat, as the model is allowed to see it.

    Only the user's words, the SQL and our clarifying questions are replayed. Result rows
    and summaries are not: they come from customer data, which could carry injected
    instructions, and the SQL already says what was computed.
    """

    question: str
    status: str
    sql: str | None = None
    clarification: str | None = None


@dataclass(frozen=True)
class Intent:
    kind: Literal["data_question", "ambiguous", "chit_chat", "write_request"]
    message: str | None = None  # clarification question or chit-chat reply
    standalone: str | None = None  # the question rewritten without the conversation


@dataclass(frozen=True)
class Generation:
    sql: str | None
    explanation: str


@dataclass(frozen=True)
class Interpretation:
    summary: str
    chart: dict[str, str] | None


READ_ONLY_REPLY = (
    "I can only read data, so I can't delete, add or change anything. "
    "Ask me a question about the data instead, for example how many rows would match."
)

# Imperative write verbs at the start of a request. A cheap, deterministic first check that
# runs before (and without) the model; the SQL validator is still the real guarantee.
_WRITE_REQUEST = re.compile(
    r"^\s*(?:please\s+|can you\s+|could you\s+)?"
    r"(?:delete|drop|truncate|insert|update|alter|grant|revoke|"
    r"create\s+(?:a\s+)?(?:table|index|view|database|schema|user|role))\b",
    re.IGNORECASE,
)


def is_write_request(question: str) -> bool:
    return bool(_WRITE_REQUEST.match(question))


_SQL_IN_PROMPT_MAX = 1500  # characters of earlier SQL replayed per turn


def render_conversation(turns: list[Turn]) -> str:
    lines = []
    for t in turns:
        lines.append(f"User: {t.question}")
        if t.status == "clarification" and t.clarification:
            lines.append(f"Assistant asked: {t.clarification}")
        elif t.sql:
            lines.append(f"Assistant ran SQL: {t.sql[:_SQL_IN_PROMPT_MAX]}")
        else:
            lines.append(f"Assistant: (no answer, {t.status})")
    return "\n".join(lines)


async def analyze_intent(
    llm: LLMProvider,
    usage: Usage,
    *,
    question: str,
    dialect: str,
    table_names: list[str],
    history: list[Turn] | None = None,
) -> Intent:
    system = prompts.INTENT_SYSTEM.format(
        dialect=prompts.DIALECT_LABEL.get(dialect, dialect),
        tables=", ".join(table_names[:200]),
    )
    if history:
        system += prompts.INTENT_CONVERSATION.format(conversation=render_conversation(history))
    messages: list[Message] = [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]
    response = await llm.complete(messages, json_mode=True, max_tokens=300 if history else 200)
    usage.add(response)
    obj = parse_json_object(response.text) or {}
    kind = obj.get("intent")
    standalone = str(obj.get("standalone_question") or "").strip()[:2000] or None if history else None
    if kind == "ambiguous" and obj.get("clarification"):
        return Intent("ambiguous", str(obj["clarification"]))
    if kind == "write_request":
        return Intent("write_request", READ_ONLY_REPLY)  # fixed text: never let the model offer to do it
    if kind == "chit_chat":
        return Intent("chit_chat", str(obj.get("reply") or "I can answer questions about your data."))
    # Default: unparseable output shouldn't block the question.
    return Intent("data_question", standalone=standalone)


def history_messages(history: list[Turn] | None) -> list[Message]:
    """Earlier answered turns as question/SQL pairs, in the same JSON shape the model answers in."""
    answered = [t for t in history or [] if t.sql and t.status == "success"]
    if not answered:
        return []
    messages: list[Message] = [{"role": "user", "content": prompts.SQL_HISTORY_NOTE}]
    messages.append({"role": "assistant", "content": "Understood."})
    for t in answered:
        messages.append({"role": "user", "content": f"Question: {t.question}"})
        answer = {"sql": t.sql[:_SQL_IN_PROMPT_MAX] if t.sql else None, "explanation": "Earlier answer."}
        messages.append({"role": "assistant", "content": json.dumps(answer)})
    return messages


def sql_messages(
    *,
    question: str,
    schema_text: str,
    dialect: str,
    max_rows: int,
    history: list[Turn] | None = None,
) -> list[Message]:
    system = prompts.SQL_SYSTEM.format(
        dialect=prompts.DIALECT_LABEL.get(dialect, dialect),
        dialect_hint=prompts.DIALECT_HINTS.get(dialect, ""),
        max_rows=max_rows,
        schema=schema_text,
    )
    return [
        {"role": "system", "content": system},
        *prompts.sql_few_shot(dialect),
        *history_messages(history),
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
