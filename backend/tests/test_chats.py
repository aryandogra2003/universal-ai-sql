"""Chat sessions: follow-ups carry context, chats are private, deleting keeps the audit log."""

import json

from httpx import AsyncClient

from app.services.chats import title_from
from tests.conftest import CHINOOK, add_member, owner_with_workspace, requires_chinook
from tests.fakes import FakeLLM, step_of
from tests.test_query_api import synced_connection

pytestmark = requires_chinook

FIRST = "SELECT country, COUNT(*) AS customers FROM customer GROUP BY country ORDER BY customers DESC LIMIT 3"
FOLLOW = (
    "SELECT country, COUNT(*) AS customers FROM customer GROUP BY country ORDER BY customers DESC LIMIT 5"
)


def chat_llm() -> FakeLLM:
    """Rewrites any follow-up to a fixed standalone question and answers with FIRST, then FOLLOW."""
    queue = [FIRST, FOLLOW, FOLLOW]

    def handler(messages, _):
        step = step_of(messages)
        if step == "intent":
            has_history = "continues this conversation" in messages[0]["content"]
            out = {"intent": "data_question"}
            if has_history:
                out["standalone_question"] = "Top 5 countries by number of customers"
            return json.dumps(out)
        if step == "interpret":
            return json.dumps({"summary": "USA leads.", "chart": {"type": "none", "x": "", "y": ""}})
        return json.dumps({"sql": queue.pop(0), "explanation": "test"})

    return FakeLLM(handler)


async def ask(client, headers, conn_id, question, session_id=None):
    body = {"connection_id": conn_id, "question": question}
    if session_id:
        body["session_id"] = session_id
    r = await client.post("/api/query", json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_follow_up_uses_the_conversation(app, client: AsyncClient):
    llm = app.state.llm = chat_llm()
    owner, _ = await owner_with_workspace(client)
    conn_id = await synced_connection(client, owner)

    first = await ask(client, owner, conn_id, "Top 3 countries by customers?")
    assert first["session_id"] and first["resolved_question"] is None
    llm.calls.clear()

    second = await ask(client, owner, conn_id, "make it 5", first["session_id"])
    assert second["session_id"] == first["session_id"]
    assert second["resolved_question"] == "Top 5 countries by number of customers"
    assert len(second["rows"]) == 5

    intent_prompt = llm.calls[0][0][0]["content"]
    # Earlier SQL is replayed as stored, i.e. the validator's formatted version.
    assert "User: Top 3 countries by customers?" in intent_prompt
    assert "Assistant ran SQL: SELECT" in intent_prompt and "LIMIT 3" in intent_prompt
    sql_messages = next(m for m, _ in llm.calls if step_of(m) == "sql")
    contents = [m["content"] for m in sql_messages]
    assert "Question: Top 3 countries by customers?" in contents
    assert any('"sql": "SELECT' in c and "LIMIT 3" in c for c in contents)  # the earlier SQL is replayed
    assert contents[-1] == "Question: Top 5 countries by number of customers"
    # Earlier results never go back to the model: no summary, no row values.
    assert not any("USA leads" in str(c) for m, _ in llm.calls for c in [x["content"] for x in m])

    chats = (await client.get(f"/api/chats?connection_id={conn_id}", headers=owner)).json()
    assert [c["title"] for c in chats] == ["Top 3 countries by customers?"]
    detail = (await client.get(f"/api/chats/{first['session_id']}", headers=owner)).json()
    assert [m["question"] for m in detail["messages"]] == ["Top 3 countries by customers?", "make it 5"]
    history = (await client.get("/api/history", headers=owner)).json()
    assert {h["session_id"] for h in history} == {first["session_id"]}


async def test_new_question_without_session_starts_a_new_chat(app, client: AsyncClient):
    app.state.llm = chat_llm()
    owner, _ = await owner_with_workspace(client)
    conn_id = await synced_connection(client, owner)
    a = await ask(client, owner, conn_id, "first")
    b = await ask(client, owner, conn_id, "second")
    assert a["session_id"] != b["session_id"]
    chats = (await client.get("/api/chats", headers=owner)).json()
    assert [c["title"] for c in chats] == ["second", "first"]  # most recently used first


async def test_chats_are_private_and_tied_to_their_connection(app, client: AsyncClient):
    app.state.llm = chat_llm()
    owner, ws = await owner_with_workspace(client)
    conn_id = await synced_connection(client, owner)
    chat_id = (await ask(client, owner, conn_id, "first"))["session_id"]

    analyst = await add_member(client, owner, ws, "analyst@example.com", "analyst")
    assert (await client.get(f"/api/chats/{chat_id}", headers=analyst)).status_code == 404
    assert (await client.get("/api/chats", headers=analyst)).json() == []
    r = await client.post(
        "/api/query",
        json={"connection_id": conn_id, "question": "hijack", "session_id": chat_id},
        headers=analyst,
    )
    assert r.status_code == 404

    other = (await client.post("/api/connections", json={"name": "Other"} | CHINOOK, headers=owner)).json()[
        "id"
    ]
    await client.post(f"/api/connections/{other}/sync-schema", headers=owner)
    r = await client.post(
        "/api/query", json={"connection_id": other, "question": "x", "session_id": chat_id}, headers=owner
    )
    assert r.status_code == 409


async def test_rename_and_delete_keep_the_audit_log(app, client: AsyncClient):
    app.state.llm = chat_llm()
    owner, _ = await owner_with_workspace(client)
    conn_id = await synced_connection(client, owner)
    chat_id = (await ask(client, owner, conn_id, "first"))["session_id"]

    r = await client.patch(f"/api/chats/{chat_id}", json={"title": "  Customers  "}, headers=owner)
    assert r.json()["title"] == "Customers"

    assert (await client.delete(f"/api/chats/{chat_id}", headers=owner)).status_code == 204
    assert (await client.get(f"/api/chats/{chat_id}", headers=owner)).status_code == 404
    assert (await client.get("/api/history", headers=owner)).json() == []
    assert len((await client.get("/api/audit", headers=owner)).json()) == 1


def test_title_is_cut_at_a_word_boundary():
    assert title_from("  short   question ") == "short question"
    long = "word " * 40
    title = title_from(long)
    assert len(title) <= 81 and title.endswith("word…")
