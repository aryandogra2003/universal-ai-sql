"""The question-answering pipeline against Chinook, with a scripted LLM."""

import json

import pytest

from app.ai.llm_steps import Turn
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


@pytest.mark.parametrize(
    "question",
    ["Delete all customers from Brazil", "please DROP TABLE invoice", "Can you update every price to 0?"],
)
async def test_write_requests_are_refused_without_the_model(chinook, question):
    llm = scripted([])
    result, _, audits = await run(llm, chinook, question=question)
    assert result["status"] == "rejected"
    assert "only read data" in result["error"]
    assert result["sql"] is None and audits == []
    assert llm.calls == []  # deterministic check, no tokens spent


async def test_model_classified_write_request_gets_the_fixed_reply(chinook):
    # Phrasing the regex misses: the model's classification catches it, but the reply is ours,
    # so the model can never answer "are you sure you want to delete...?".
    llm = scripted([], intent={"intent": "write_request", "clarification": "Are you sure? Proceed?"})
    result, _, _ = await run(llm, chinook, question="Get rid of the customers in Brazil")
    assert result["status"] == "rejected"
    assert "only read data" in result["error"] and "Proceed" not in result["error"]


def test_write_request_check_does_not_catch_questions():
    from app.ai.llm_steps import is_write_request

    for q in [
        "How many invoices were updated in 2024?",
        "Which customers were deleted?",
        "Create a report of sales",
    ]:
        assert not is_write_request(q)


async def test_unanswerable_question(chinook):
    result, _, _ = await run(scripted([None]), chinook, question="What's the weather in Paris?")
    assert result["status"] == "clarification"


async def test_llm_outage_is_a_clean_error(chinook):
    result, _, _ = await run(failing("All LLM providers failed"), chinook)
    assert result["status"] == "error"
    assert "language model could not answer" in result["error"]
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


# --- conversation memory -------------------------------------------------------------

EARLIER = [
    Turn("Show sales", "clarification", clarification="For which year?"),
    Turn("Top countries by customers?", "success", sql=TOP_COUNTRIES),
]


async def _with_history(llm, chinook, question, **config):
    c = ctx(chinook, question)
    c.history = list(EARLIER)
    return await QueryPipeline(llm, PipelineConfig(**config)).run(c)


async def test_clarification_answers_and_rows_stay_out_of_prompts(chinook):
    llm = scripted(
        [TOP_COUNTRIES],
        intent={"intent": "data_question", "standalone_question": "Top 3 countries by customers"},
    )
    result = await _with_history(llm, chinook, "just the top 3")
    assert result["resolved_question"] == "Top 3 countries by customers"
    assert ("intent", "done") in names(result)
    assert result["steps"][0]["detail"] == "follow-up, read as: Top 3 countries by customers"

    intent_system = llm.calls[0][0][0]["content"]
    assert "Assistant asked: For which year?" in intent_system
    assert "Assistant ran SQL: SELECT country" in intent_system
    sql_turns = [m["content"] for m in llm.calls[1][0]]
    # Only answered turns are replayed to SQL generation, as question/SQL pairs.
    assert "Question: Top countries by customers?" in sql_turns and "Question: Show sales" not in sql_turns
    assert sql_turns[-1] == "Question: Top 3 countries by customers"
    interpret_user = llm.calls[2][0][1]["content"]
    assert interpret_user.startswith("Question: Top 3 countries by customers")


async def test_unparseable_rewrite_falls_back_to_the_raw_question(chinook):
    llm = scripted([TOP_COUNTRIES], intent={"intent": "data_question"})
    result = await _with_history(llm, chinook, "top countries again")
    assert result["status"] == "success" and result["resolved_question"] is None


async def test_without_intent_retrieval_still_sees_the_previous_question(chinook):
    seen = []
    c = ctx(chinook, "and in Canada?")
    c.history = list(EARLIER)
    original = c.retriever.retrieve

    async def spy(query):
        seen.append(query)
        return await original(query)

    c.retriever.retrieve = spy
    await QueryPipeline(scripted([TOP_COUNTRIES]), PipelineConfig(use_intent=False)).run(c)
    assert seen == ["Top countries by customers? and in Canada?"]


async def test_agent_mode_replays_earlier_sql(chinook):
    seen = []

    def handler(messages, _):
        step = step_of(messages)
        if step == "intent":
            return json.dumps({"intent": "data_question", "standalone_question": "Top 5 countries"})
        if step == "interpret":
            return json.dumps({"summary": "s", "chart": {"type": "none", "x": "", "y": ""}})
        if not seen:
            seen.append([m["content"] for m in messages])
            return tool_reply(("run_sql", {"sql": TOP_COUNTRIES}))
        return tool_reply(text="Done.")

    result = await _with_history(FakeLLM(handler), chinook, "top 5 instead", mode="agent")
    assert result["status"] == "success"
    assert any("LIMIT 3" in str(c) for c in seen[0]) and seen[0][-1] == "Top 5 countries"
