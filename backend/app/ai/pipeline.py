"""Answer a natural-language question: intent -> schema retrieval -> SQL -> validate ->
execute -> interpret, with self-correction. Two strategies:

- "pipeline": a fixed chain; failed SQL (validator or database error) is fed back to the
  model for another attempt, up to `max_retries` times.
- "agent": the model drives, calling search_schema / get_table_details / run_sql tools
  until it has an answer, bounded by `agent_max_steps`.

Progress is reported through `emit` as the step events defined in the API contract.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from app.ai import prompts
from app.ai.llm_steps import (
    READ_ONLY_REPLY,
    Turn,
    Usage,
    add_retry_feedback,
    analyze_intent,
    generate_sql,
    history_messages,
    interpret,
    is_write_request,
    sql_messages,
)
from app.ai.retriever import SchemaRetriever
from app.ai.schema_context import find_table, qualified, render_tables
from app.ai.serialize import rows_to_jsonable
from app.ai.validator import SQLRejected, ValidatedSQL, validate_sql
from app.connectors.base import BaseConnector, ConnectorError, SchemaSnapshot
from app.llm import LLMError, LLMProvider, Message, ToolCall

logger = logging.getLogger(__name__)

EventSink = Callable[[dict[str, Any]], Awaitable[None]]
StepName = Literal[
    "intent", "retrieve_schema", "generate_sql", "validate_sql", "execute", "interpret", "retry"
]
AuditSink = Callable[["AuditEvent"], Awaitable[None]]


@dataclass(frozen=True)
class AuditEvent:
    sql: str
    decision: Literal["executed", "rejected", "failed"]
    reason: str | None = None
    row_count: int | None = None
    duration_ms: int | None = None


@dataclass(frozen=True)
class PipelineConfig:
    mode: Literal["pipeline", "agent"] = "pipeline"
    use_intent: bool = True
    max_retries: int = 2
    agent_max_steps: int = 8
    max_rows: int = 1000
    send_rows_to_llm: bool = True
    llm_rows_sample: int = 20


@dataclass
class QueryContext:
    question: str
    dialect: str
    snapshot: SchemaSnapshot
    connector: BaseConnector
    retriever: SchemaRetriever
    history: list[Turn] = field(default_factory=list)  # earlier turns of the chat, oldest first
    # The question as answered: a follow-up rewritten to stand alone. Set during the run.
    resolved: str = ""

    def __post_init__(self) -> None:
        self.resolved = self.resolved or self.question


async def _noop_emit(_: dict[str, Any]) -> None:
    return None


async def _noop_audit(_: AuditEvent) -> None:
    return None


class _Steps:
    def __init__(self, emit: EventSink) -> None:
        self.emit = emit
        self.items: list[dict[str, Any]] = []

    async def start(self, name: StepName) -> dict[str, Any]:
        step = {
            "name": name,
            "status": "running",
            "detail": None,
            "duration_ms": None,
            "_t": time.perf_counter(),
        }
        self.items.append(step)
        await self.emit({"type": "step", "step": _public(step)})
        return step

    async def finish(self, step: dict[str, Any], status: str = "done", detail: str | None = None) -> None:
        step["status"] = status
        step["detail"] = detail
        step["duration_ms"] = round((time.perf_counter() - step["_t"]) * 1000, 1)
        await self.emit({"type": "step", "step": _public(step)})

    def public(self) -> list[dict[str, Any]]:
        return [_public(s) for s in self.items]


def _public(step: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in step.items() if not k.startswith("_")}


@dataclass
class _Outcome:
    status: Literal["success", "error", "rejected", "clarification"] = "error"
    sql: str | None = None
    columns: list[str] | None = None
    rows: list[list[Any]] | None = None
    truncated: bool = False
    summary: str | None = None
    chart: dict[str, str] | None = None
    clarification: str | None = None
    error: str | None = None


class QueryPipeline:
    def __init__(self, llm: LLMProvider, config: PipelineConfig) -> None:
        self.llm = llm
        self.config = config

    async def run(
        self, ctx: QueryContext, *, emit: EventSink = _noop_emit, audit: AuditSink = _noop_audit
    ) -> dict[str, Any]:
        """Return a QueryResult dict (without `id`). Never raises for expected failures."""
        start = time.perf_counter()
        steps = _Steps(emit)
        usage = Usage()
        try:
            outcome = await self._run(ctx, steps, usage, audit)
        except LLMError as exc:
            logger.warning("LLM failure while answering", extra={"error": str(exc)})
            for s in steps.items:
                if s["status"] == "running":
                    await steps.finish(s, "error", "Language model unavailable")
            # Provider details stay in the logs (with the request id); users get a plain message.
            outcome = _Outcome(
                error="The language model could not answer right now. Try again in a moment; "
                "if it keeps failing, an admin can find the details in the server logs."
            )
        return {
            "question": ctx.question,
            "resolved_question": ctx.resolved if ctx.resolved != ctx.question else None,
            "status": outcome.status,
            "sql": outcome.sql,
            "columns": outcome.columns or [],
            "rows": outcome.rows or [],
            "row_count": len(outcome.rows or []),
            "truncated": outcome.truncated,
            "summary": outcome.summary,
            "chart": outcome.chart,
            "clarification": outcome.clarification,
            "error": outcome.error,
            "steps": steps.public(),
            "usage": {
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
                "latency_ms": round((time.perf_counter() - start) * 1000, 1),
            },
        }

    async def _run(self, ctx: QueryContext, steps: _Steps, usage: Usage, audit: AuditSink) -> _Outcome:
        if is_write_request(ctx.question):
            step = await steps.start("intent")
            await steps.finish(step, "done", "write request: refused")
            return _Outcome(status="rejected", error=READ_ONLY_REPLY)
        retrieval_query = ctx.question
        if self.config.use_intent:
            step = await steps.start("intent")
            intent = await analyze_intent(
                self.llm,
                usage,
                question=ctx.question,
                dialect=ctx.dialect,
                table_names=[qualified(t.schema, t.name) for t in ctx.snapshot.tables],
                history=ctx.history,
            )
            if intent.kind == "write_request":
                await steps.finish(step, "done", "write request: refused")
                return _Outcome(status="rejected", error=intent.message)
            if intent.kind != "data_question":
                await steps.finish(step, "done", intent.kind.replace("_", " "))
                return _Outcome(status="clarification", clarification=intent.message)
            if intent.standalone:
                ctx.resolved = retrieval_query = intent.standalone
            await steps.finish(
                step, "done", f"follow-up, read as: {ctx.resolved}" if ctx.history else "data question"
            )
        elif ctx.history:
            # No rewrite available: give retrieval the previous question's words too.
            retrieval_query = f"{ctx.history[-1].question} {ctx.question}"

        step = await steps.start("retrieve_schema")
        retrieval = await ctx.retriever.retrieve(retrieval_query)
        total = len(ctx.snapshot.tables)
        await steps.finish(step, "done", f"{len(retrieval.tables)} of {total} tables ({retrieval.method})")
        schema_text = render_tables(ctx.snapshot, retrieval.tables)

        if self.config.mode == "agent":
            return await self._agent(ctx, steps, usage, audit, schema_text)
        return await self._chain(ctx, steps, usage, audit, schema_text)

    # --- pipeline mode -----------------------------------------------------------------

    async def _chain(
        self, ctx: QueryContext, steps: _Steps, usage: Usage, audit: AuditSink, schema_text: str
    ) -> _Outcome:
        messages = sql_messages(
            question=ctx.resolved,
            schema_text=schema_text,
            dialect=ctx.dialect,
            max_rows=self.config.max_rows,
            history=ctx.history,
        )
        failure = _Outcome()
        for attempt in range(self.config.max_retries + 1):
            if attempt:
                retry = await steps.start("retry")
                await steps.finish(retry, "done", f"Attempt {attempt + 1}: {failure.error}")

            step = await steps.start("generate_sql")
            gen = await generate_sql(self.llm, usage, messages)
            if gen.sql is None:
                await steps.finish(step, "done", "The schema can't answer this question")
                return _Outcome(
                    status="clarification",
                    clarification=gen.explanation or "I couldn't find data that answers this question.",
                )
            await steps.finish(step, "done", gen.explanation or None)
            await steps.emit({"type": "sql", "sql": gen.sql})

            result = await self._validate_and_execute(ctx, steps, audit, gen.sql)
            if result.status == "success":
                return await self._interpret(ctx, steps, usage, result)
            failure = result
            add_retry_feedback(messages, gen.sql, result.error or "unknown error")
        return failure

    # --- agent mode --------------------------------------------------------------------

    async def _agent(
        self, ctx: QueryContext, steps: _Steps, usage: Usage, audit: AuditSink, schema_text: str
    ) -> _Outcome:
        system = prompts.AGENT_SYSTEM.format(
            dialect=prompts.DIALECT_LABEL.get(ctx.dialect, ctx.dialect),
            dialect_hint=prompts.DIALECT_HINTS.get(ctx.dialect, ""),
            max_rows=self.config.max_rows,
            tables=", ".join(qualified(t.schema, t.name) for t in ctx.snapshot.tables[:300]),
            schema=schema_text,
        )
        messages: list[Message] = [
            {"role": "system", "content": system},
            *history_messages(ctx.history),
            {"role": "user", "content": ctx.resolved},
        ]
        best: _Outcome | None = None
        last_failure = _Outcome(error="The assistant did not run a query")
        sql_attempts = 0

        for _ in range(self.config.agent_max_steps):
            response = await self.llm.complete(messages, tools=prompts.AGENT_TOOLS, max_tokens=1200)
            usage.add(response)
            calls = [
                ToolCall(id=c.id or f"call_{len(messages)}_{i}", name=c.name, arguments=c.arguments)
                for i, c in enumerate(response.tool_calls)
            ]
            if not calls:
                if best is not None:
                    outcome = await self._interpret(ctx, steps, usage, best)
                    if response.text.strip():
                        outcome.summary = response.text.strip()
                    return outcome
                if sql_attempts == 0 and response.text.strip():
                    # Answered without data: usually a clarifying question.
                    return _Outcome(status="clarification", clarification=response.text.strip())
                messages.append({"role": "assistant", "content": response.text})
                messages.append(
                    {"role": "user", "content": "Call run_sql with a query that answers the question."}
                )
                continue

            messages.append(
                {
                    "role": "assistant",
                    "content": response.text or None,
                    "tool_calls": [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {"name": c.name, "arguments": json.dumps(c.arguments)},
                        }
                        for c in calls
                    ],
                }
            )
            for call in calls:
                if call.name == "run_sql":
                    sql = str(call.arguments.get("sql") or "").strip()
                    if sql_attempts:
                        retry = await steps.start("retry")
                        await steps.finish(retry, "done", f"Attempt {sql_attempts + 1}: {last_failure.error}")
                    sql_attempts += 1
                    gen = await steps.start("generate_sql")
                    await steps.finish(gen, "done", "Written by the agent")
                    await steps.emit({"type": "sql", "sql": sql})
                    result = await self._validate_and_execute(ctx, steps, audit, sql)
                    if result.status == "success":
                        best = result
                        content = _tool_rows_preview(result)
                    else:
                        last_failure = result
                        content = f"ERROR: {result.error}"
                else:
                    content = await self._schema_tool(ctx, steps, call)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": content})

        if best is not None:
            return await self._interpret(ctx, steps, usage, best)
        last_failure.error = f"Stopped after {self.config.agent_max_steps} steps: {last_failure.error}"
        return last_failure

    async def _schema_tool(self, ctx: QueryContext, steps: _Steps, call: ToolCall) -> str:
        step = await steps.start("retrieve_schema")
        if call.name == "search_schema":
            query = str(call.arguments.get("query") or ctx.resolved)
            found = await ctx.retriever.retrieve(query)
            await steps.finish(step, "done", f"search_schema('{query}'): {len(found.tables)} tables")
            return render_tables(ctx.snapshot, found.tables)
        if call.name == "get_table_details":
            name = str(call.arguments.get("table") or "")
            table = find_table(ctx.snapshot, name)
            await steps.finish(step, "done" if table else "error", f"get_table_details('{name}')")
            return render_tables(ctx.snapshot, [table]) if table else f"ERROR: no table named '{name}'"
        await steps.finish(step, "error", f"Unknown tool {call.name}")
        return f"ERROR: unknown tool '{call.name}'"

    # --- shared ------------------------------------------------------------------------

    async def _validate_and_execute(
        self, ctx: QueryContext, steps: _Steps, audit: AuditSink, sql: str
    ) -> _Outcome:
        step = await steps.start("validate_sql")
        try:
            validated: ValidatedSQL = validate_sql(
                sql, dialect=ctx.dialect, catalog=ctx.snapshot, max_rows=self.config.max_rows
            )
        except SQLRejected as exc:
            await steps.finish(step, "error", str(exc))
            await audit(AuditEvent(sql=sql, decision="rejected", reason=str(exc)))
            return _Outcome(status="rejected", sql=sql, error=f"Query rejected: {exc}")
        await steps.finish(step, "done", f"Read-only, tables: {', '.join(validated.tables) or '-'}")
        await steps.emit({"type": "sql", "sql": validated.sql})

        step = await steps.start("execute")
        started = time.perf_counter()
        try:
            rows = await ctx.connector.execute(validated.sql, limit=validated.limit)
        except ConnectorError as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            await steps.finish(step, "error", str(exc))
            await audit(
                AuditEvent(sql=validated.sql, decision="failed", reason=str(exc), duration_ms=elapsed)
            )
            return _Outcome(status="error", sql=validated.sql, error=f"Database error: {exc}")
        elapsed = int((time.perf_counter() - started) * 1000)
        truncated = rows.truncated or (validated.capped and len(rows.rows) >= validated.limit)
        await steps.finish(step, "done", f"{len(rows.rows)} rows{' (truncated)' if truncated else ''}")
        await audit(
            AuditEvent(sql=validated.sql, decision="executed", row_count=len(rows.rows), duration_ms=elapsed)
        )
        return _Outcome(
            status="success",
            sql=validated.sql,
            columns=rows.columns,
            rows=rows_to_jsonable(rows.rows),
            truncated=truncated,
        )

    async def _interpret(self, ctx: QueryContext, steps: _Steps, usage: Usage, result: _Outcome) -> _Outcome:
        step = await steps.start("interpret")
        interpretation = await interpret(
            self.llm,
            usage,
            question=ctx.resolved,
            sql=result.sql or "",
            columns=result.columns or [],
            rows=result.rows or [],
            truncated=result.truncated,
            send_rows=self.config.send_rows_to_llm,
            sample_size=self.config.llm_rows_sample,
        )
        await steps.finish(step, "done", None)
        result.summary = interpretation.summary
        result.chart = interpretation.chart
        return result


def _tool_rows_preview(result: _Outcome, limit: int = 20) -> str:
    rows = (result.rows or [])[:limit]
    return json.dumps(
        {
            "columns": result.columns,
            "row_count": len(result.rows or []),
            "truncated": result.truncated,
            "rows": rows,
        },
        default=str,
    )
