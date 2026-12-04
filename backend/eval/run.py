"""Evaluate text-to-SQL strategies against a golden question set.

    uv run python -m eval.run                       # all strategies, configured LLM providers
    uv run python -m eval.run --modes v1,pipeline --limit 5
    uv run python -m eval.run --oracle              # harness self-check: should score 100%

Strategies:
    v1        whole schema in the prompt, single attempt
    rag       retrieved tables only (vector if embeddings are available, else lexical), single attempt
    pipeline  retrieval + self-correction retries (the production default)
    agent     tool-calling agent

Prints a table of execution accuracy, latency and tokens, and writes a JSON report to
eval/reports/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.ai.indexer import in_memory_search
from app.ai.pipeline import PipelineConfig, QueryContext, QueryPipeline
from app.ai.retriever import SchemaRetriever
from app.connectors import BaseConnector, ConnectionParams, ConnectorError, SchemaSnapshot, build_connector
from app.llm import EmbeddingProvider, LLMProvider, LLMResponse, Message
from eval.compare import results_match

HERE = Path(__file__).parent
MODES = ("v1", "rag", "pipeline", "agent")


@dataclass
class Outcome:
    id: str
    mode: str
    correct: bool
    status: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    sql: str | None
    error: str | None


def config_for(mode: str, max_rows: int) -> tuple[PipelineConfig, bool]:
    """(pipeline config, whether to force retrieval instead of sending the whole schema)."""
    if mode == "v1":
        return PipelineConfig(use_intent=False, max_retries=0, max_rows=max_rows), False
    if mode == "rag":
        return PipelineConfig(use_intent=False, max_retries=0, max_rows=max_rows), True
    if mode == "pipeline":
        return PipelineConfig(use_intent=False, max_retries=2, max_rows=max_rows), True
    if mode == "agent":
        return PipelineConfig(mode="agent", use_intent=False, max_rows=max_rows), True
    raise ValueError(f"unknown mode {mode!r}")


async def evaluate(
    *,
    questions: list[dict[str, str]],
    modes: list[str],
    connector: BaseConnector,
    snapshot: SchemaSnapshot,
    dialect: str,
    llm: LLMProvider,
    embedder: EmbeddingProvider | None,
    top_k: int = 6,
    max_rows: int = 1000,
) -> list[Outcome]:
    vector = in_memory_search(snapshot, embedder) if embedder else None
    outcomes: list[Outcome] = []
    for mode in modes:
        config, force_retrieval = config_for(mode, max_rows)
        pipeline = QueryPipeline(llm, config)
        for q in questions:
            gold = await connector.execute(q["sql"], limit=max_rows)
            retriever = SchemaRetriever(
                snapshot,
                top_k=top_k,
                full_schema_max_tables=0 if force_retrieval else 10**6,
                vector_search=vector,
            )
            started = time.perf_counter()
            result = await pipeline.run(QueryContext(q["question"], dialect, snapshot, connector, retriever))
            latency = (time.perf_counter() - started) * 1000
            correct = result["status"] == "success" and results_match(gold.rows, result["rows"])
            outcomes.append(
                Outcome(
                    id=q["id"],
                    mode=mode,
                    correct=correct,
                    status=result["status"],
                    latency_ms=round(latency, 1),
                    prompt_tokens=result["usage"]["prompt_tokens"],
                    completion_tokens=result["usage"]["completion_tokens"],
                    sql=result["sql"],
                    error=result["error"],
                )
            )
            mark = "PASS" if correct else "FAIL"
            print(
                f"  [{mode:8}] {mark} {q['id']}" + (f"  ({result['error']})" if result["error"] else ""),
                flush=True,
            )
    return outcomes


def summarize(outcomes: list[Outcome], modes: list[str]) -> list[dict[str, Any]]:
    rows = []
    for mode in modes:
        items = [o for o in outcomes if o.mode == mode]
        if not items:
            continue
        rows.append(
            {
                "mode": mode,
                "accuracy": round(100 * sum(o.correct for o in items) / len(items), 1),
                "correct": sum(o.correct for o in items),
                "total": len(items),
                "p50_latency_ms": round(statistics.median(o.latency_ms for o in items)),
                "avg_prompt_tokens": round(statistics.mean(o.prompt_tokens for o in items)),
                "avg_completion_tokens": round(statistics.mean(o.completion_tokens for o in items)),
                "errors": sum(o.status != "success" for o in items),
            }
        )
    return rows


def print_table(rows: list[dict[str, Any]]) -> None:
    headers = [
        "mode",
        "accuracy",
        "correct",
        "p50_latency_ms",
        "avg_prompt_tokens",
        "avg_completion_tokens",
        "errors",
    ]
    widths = [max(len(h), *(len(str(r[h])) for r in rows)) for h in headers]
    line = "  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True))
    print("\n" + line + "\n" + "-" * len(line))
    for r in rows:
        values = {**r, "accuracy": f"{r['accuracy']}%", "correct": f"{r['correct']}/{r['total']}"}
        print("  ".join(str(values[h]).ljust(w) for h, w in zip(headers, widths, strict=True)))


class OracleLLM(LLMProvider):
    """Answers every SQL request with the gold query: a perfect model, to validate the harness."""

    name = "oracle"

    def __init__(self, questions: list[dict[str, str]]) -> None:
        self.gold = {q["question"]: q["sql"] for q in questions}

    async def complete(self, messages: list[Message], **_: Any) -> LLMResponse:
        system = str(messages[0]["content"])
        if system.startswith("You explain SQL"):
            text = json.dumps({"summary": "ok", "chart": {"type": "none", "x": "", "y": ""}})
        else:
            question = next(
                str(m["content"]).removeprefix("Question: ")
                for m in reversed(messages)
                if m["role"] == "user" and str(m["content"]).startswith("Question: ")
            )
            text = json.dumps({"sql": self.gold[question], "explanation": "gold"})
        return LLMResponse(text=text, provider="oracle", model="oracle")


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--questions", default=str(HERE / "questions_v1.json"))
    parser.add_argument("--modes", default=",".join(MODES))
    parser.add_argument("--limit", type=int, default=0, help="only the first N questions")
    parser.add_argument("--oracle", action="store_true", help="use gold SQL as the model output")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=5433)
    parser.add_argument("--database", default="chinook")
    parser.add_argument("--user", default="chinook")
    parser.add_argument("--password", default="chinook")
    args = parser.parse_args(argv)

    spec = json.loads(Path(args.questions).read_text(encoding="utf-8"))  # noqa: ASYNC240  (CLI startup)
    questions = spec["questions"][: args.limit or None]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    dialect = spec.get("dialect", "postgres")

    from app.core.config import get_settings
    from app.llm import build_embedder, build_llm

    settings = get_settings()
    if args.oracle:
        llm: LLMProvider | None = OracleLLM(questions)
        modes = [m for m in modes if m != "agent"]  # the oracle doesn't call tools
        embedder = None
    else:
        llm = build_llm(settings)
        embedder = build_embedder(settings)
        if llm is None:
            print("No LLM provider configured (set GROQ_API_KEY / OPENROUTER_API_KEY or enable Ollama).")
            return 2

    connector = build_connector(
        ConnectionParams(dialect, args.host, args.port, args.database, args.user, args.password)
    )
    try:
        snapshot = await connector.introspect()
    except ConnectorError as exc:
        print(f"Cannot reach the evaluation database: {exc}")
        return 2

    print(f"Evaluating {len(questions)} questions x {len(modes)} modes with {llm.name}")
    try:
        outcomes = await evaluate(
            questions=questions,
            modes=modes,
            connector=connector,
            snapshot=snapshot,
            dialect=dialect,
            llm=llm,
            embedder=embedder,
            top_k=settings.retrieval_top_k,
        )
    finally:
        await connector.close()
        await llm.aclose()
        if embedder:
            await embedder.aclose()

    rows = summarize(outcomes, modes)
    print_table(rows)
    reports = HERE / "reports"
    reports.mkdir(exist_ok=True)
    path = reports / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    path.write_text(
        json.dumps(
            {"provider": llm.name, "summary": rows, "results": [o.__dict__ for o in outcomes]}, indent=2
        ),
        encoding="utf-8",
    )
    print(f"\nReport: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
