"""The question-answering pipeline against Chinook, with a scripted LLM."""

import json

import pytest

from app.ai.pipeline import PipelineConfig, QueryContext, QueryPipeline
from app.ai.retriever import SchemaRetriever
from app.connectors import ConnectionParams, build_connector
from tests.conftest import CHINOOK, requires_chinook
from tests.fakes import FakeLLM, failing, scripted, step_of, tool_reply

pytestmark = requires_chinook

TOP_COUNTRIES = (
    "SELECT country, COUNT(*) AS customers FROM customer GROUP BY country ORDER BY customers DESC LIMIT 3"
)


@pytest.fixture
async def chinook():
    connector = build_connector(ConnectionParams(**CHINOOK))
    snapshot = await connector.introspect()
    yield connector, snapshot
    await connector.close()


def ctx(chinook, question="Top countries by customers?") -> QueryContext:
    connector, snapshot = chinook
    return QueryContext(
        question,
        "postgres",
        snapshot,
        connector,
        SchemaRetriever(snapshot, top_k=6, full_schema_max_tables=50),
    )


async def run(llm, chinook, *, question="Top countries by customers?", **config):
    events, audits = [], []

    async def emit(e):
        events.append(e)

    async def audit(a):
        audits.append(a)

    result = await QueryPipeline(llm, PipelineConfig(**config)).run(
        ctx(chinook, question), emit=emit, audit=audit
    )
    return result, events, audits


def names(result):
    return [(s["name"], s["status"]) for s in result["steps"]]


async def test_success(chinook):
    llm = scripted(
        [TOP_COUNTRIES], summary="USA leads.", chart={"type": "bar", "x": "country", "y": "customers"}
    )
    result, events, audits = await run(llm, chinook)

    assert result["status"] == "success"
    assert result["columns"] == ["country", "customers"]
    assert result["rows"][0] == ["USA", 13]
    assert result["summary"] == "USA leads."
    assert result["chart"] == {"type": "bar", "x": "country", "y": "customers"}
    assert names(result) == [
        ("intent", "done"),
        ("retrieve_schema", "done"),
        ("generate_sql", "done"),
        ("validate_sql", "done"),
        ("execute", "done"),
        ("interpret", "done"),
    ]
    assert result["usage"]["prompt_tokens"] == 300  # 3 LLM calls x 100
    # Every step is streamed twice (running, then done), plus the SQL as generated and as validated.
    assert [e["type"] for e in events].count("step") == 12
    assert [e["type"] for e in events].count("sql") == 2
    assert [a.decision for a in audits] == ["executed"]


async def test_self_corrects_a_bad_column(chinook):
    """Module 10 'done when': a failing first query is fixed automatically, visibly in the steps."""
    llm = scripted(["SELECT country_name FROM customer", TOP_COUNTRIES])
    result, _, audits = await run(llm, chinook)

    assert result["status"] == "success"
    assert ("retry", "done") in names(result)
    assert names(result).count(("validate_sql", "error")) == 1
    retry_prompt = [m for m in llm.calls if step_of(m[0]) == "sql"][1][0][-1]["content"]
    assert "country_name" in retry_prompt and "could not be resolved" in retry_prompt
    assert [a.decision for a in audits] == ["rejected", "executed"]


async def test_database_errors_are_fed_back(chinook):
    llm = scripted(["SELECT country::int FROM customer", TOP_COUNTRIES])
    result, _, audits = await run(llm, chinook)
    assert result["status"] == "success"
    assert [a.decision for a in audits] == ["failed", "executed"]


async def test_gives_up_after_max_retries(chinook):
    llm = scripted(["DELETE FROM customer"] * 5)
    result, _, audits = await run(llm, chinook, max_retries=1)
    assert result["status"] == "rejected"
    assert "Only SELECT" in result["error"]
    assert len(audits) == 2  # first try + one retry, nothing executed


async def test_ambiguous_question_asks_for_clarification(chinook):
    llm = scripted([], intent={"intent": "ambiguous", "clarification": "Which year?"})
    result, _, _ = await run(llm, chinook, question="Show me the best ones")
    assert result["status"] == "clarification"
    assert result["clarification"] == "Which year?"
    assert names(result) == [("intent", "done")]


async def test_unanswerable_question(chinook):
    result, _, _ = await run(scripted([None]), chinook, question="What's the weather in Paris?")
    assert result["status"] == "clarification"


async def test_llm_outage_is_a_clean_error(chinook):
    result, _, _ = await run(failing("All LLM providers failed"), chinook)
    assert result["status"] == "error"
    assert "language model is unavailable" in result["error"]
    assert result["steps"][0]["status"] == "error"


async def test_privacy_mode_withholds_rows_from_the_llm(chinook):
    llm = scripted([TOP_COUNTRIES])
    await run(llm, chinook, send_rows_to_llm=False)
    interpret_prompt = next(m for m in llm.calls if step_of(m[0]) == "interpret")[0][-1]["content"]
    assert "USA" not in interpret_prompt and "withheld" in interpret_prompt


async def test_agent_mode_uses_tools_and_recovers(chinook):
    replies = iter(
        [
            tool_reply(("get_table_details", {"table": "customer"})),
            tool_reply(("run_sql", {"sql": "SELECT nope FROM customer"})),
            tool_reply(("run_sql", {"sql": TOP_COUNTRIES})),
            tool_reply(text="The USA has the most customers."),
        ]
    )

    def handler(messages, kwargs):
        step = step_of(messages)
        if step == "intent":
            return json.dumps({"intent": "data_question"})
        if step == "interpret":
            return json.dumps(
                {"summary": "ignored", "chart": {"type": "bar", "x": "country", "y": "customers"}}
            )
        if messages[-1]["role"] == "tool":
            assert (
                "ERROR" in messages[-1]["content"]
                or "columns" in messages[-1]["content"]
                or "TABLE" in messages[-1]["content"]
            )
        return next(replies)

    result, _, audits = await run(FakeLLM(handler), chinook, mode="agent")
    assert result["status"] == "success"
    assert result["summary"] == "The USA has the most customers."
    assert result["rows"][0] == ["USA", 13]
    assert ("retry", "done") in names(result)
    assert [a.decision for a in audits] == ["rejected", "executed"]


async def test_agent_stops_at_step_limit(chinook):
    llm = FakeLLM(
        lambda m, k: (
            json.dumps({"intent": "data_question"})
            if step_of(m) == "intent"
            else tool_reply(("search_schema", {"query": "customers"}))
        )
    )
    result, _, _ = await run(llm, chinook, mode="agent", agent_max_steps=3)
    assert result["status"] == "error"
    assert "Stopped after 3 steps" in result["error"]
