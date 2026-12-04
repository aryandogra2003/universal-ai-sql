import asyncio

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.rate_limit import RateLimiter
from app.models import SchemaEmbedding
from tests.conftest import (
    CHINOOK,
    TestSession,
    _truncate_all,
    add_member,
    owner_with_workspace,
    requires_chinook,
)
from tests.fakes import FakeEmbedder, scripted

pytestmark = requires_chinook

SQL = "SELECT country, COUNT(*) AS customers FROM customer GROUP BY country ORDER BY customers DESC LIMIT 3"


async def synced_connection(client: AsyncClient, headers: dict[str, str]) -> str:
    conn_id = (
        await client.post("/api/connections", json={"name": "Chinook"} | CHINOOK, headers=headers)
    ).json()["id"]
    assert (await client.post(f"/api/connections/{conn_id}/sync-schema", headers=headers)).status_code == 200
    return conn_id


async def test_ask_saves_history_and_audit(app, client: AsyncClient):
    app.state.llm = scripted([SQL], summary="USA leads.")
    owner, _ws = await owner_with_workspace(client)
    conn_id = await synced_connection(client, owner)

    r = await client.post(
        "/api/query", json={"connection_id": conn_id, "question": "top countries?"}, headers=owner
    )
    assert r.status_code == 200, r.text
    result = r.json()
    assert (
        result["status"] == "success"
        and result["rows"][0] == ["USA", 13]
        and result["summary"] == "USA leads."
    )
    assert "x-request-id" in r.headers

    history = (await client.get("/api/history", headers=owner)).json()
    assert [h["id"] for h in history] == [result["id"]]
    assert history[0]["question"] == "top countries?" and history[0]["status"] == "success"
    assert (await client.get(f"/api/history/{result['id']}", headers=owner)).json() == result
    assert (await client.get(f"/api/history?connection_id={conn_id}", headers=owner)).json() == history

    audit = (await client.get("/api/audit", headers=owner)).json()
    assert len(audit) == 1
    assert audit[0]["decision"] == "executed" and audit[0]["row_count"] == 3
    assert audit[0]["user_email"] == "owner@example.com" and audit[0]["request_id"]


async def test_viewers_can_ask_but_not_read_audit(app, client: AsyncClient):
    app.state.llm = scripted([SQL])
    owner, ws = await owner_with_workspace(client)
    viewer = await add_member(client, owner, ws, "viewer@example.com", "viewer")
    conn_id = await synced_connection(client, owner)

    r = await client.post("/api/query", json={"connection_id": conn_id, "question": "q"}, headers=viewer)
    assert r.json()["status"] == "success"
    assert (await client.get("/api/history", headers=viewer)).status_code == 200
    assert (await client.get("/api/audit", headers=viewer)).status_code == 403


async def test_history_is_workspace_scoped(app, client: AsyncClient):
    app.state.llm = scripted([SQL])
    ada, _ = await owner_with_workspace(client, "ada@example.com")
    bob, _ = await owner_with_workspace(client, "bob@example.com")
    conn_id = await synced_connection(client, ada)
    item = (
        await client.post("/api/query", json={"connection_id": conn_id, "question": "q"}, headers=ada)
    ).json()

    assert (await client.get("/api/history", headers=bob)).json() == []
    assert (await client.get(f"/api/history/{item['id']}", headers=bob)).status_code == 404
    r = await client.post("/api/query", json={"connection_id": conn_id, "question": "q"}, headers=bob)
    assert r.status_code == 404


async def test_requires_synced_schema_and_configured_llm(app, client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    conn_id = (await client.post("/api/connections", json={"name": "C"} | CHINOOK, headers=owner)).json()[
        "id"
    ]
    body = {"connection_id": conn_id, "question": "q"}

    r = await client.post("/api/query", json=body, headers=owner)
    assert r.status_code == 503 and "No language model" in r.json()["detail"]

    app.state.llm = scripted([SQL])
    r = await client.post("/api/query", json=body, headers=owner)
    assert r.status_code == 409 and "hasn't been synced" in r.json()["detail"]


async def test_failed_question_is_still_recorded(app, client: AsyncClient):
    app.state.llm = scripted(["DROP TABLE customer"] * 3)
    owner, _ = await owner_with_workspace(client)
    conn_id = await synced_connection(client, owner)
    result = (
        await client.post("/api/query", json={"connection_id": conn_id, "question": "q"}, headers=owner)
    ).json()
    assert result["status"] == "rejected"
    assert (await client.get("/api/history", headers=owner)).json()[0]["status"] == "rejected"
    audit = (await client.get("/api/audit?decision=rejected", headers=owner)).json()
    assert len(audit) == 3 and all("Only SELECT" in a["reason"] for a in audit)


async def test_query_rate_limit(app, client: AsyncClient):
    app.state.llm = scripted([SQL] * 5)
    app.state.query_limiter = RateLimiter(limit=2)
    owner, _ = await owner_with_workspace(client)
    conn_id = await synced_connection(client, owner)
    body = {"connection_id": conn_id, "question": "q"}
    codes = [(await client.post("/api/query", json=body, headers=owner)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_sync_builds_embeddings_when_available(app, client: AsyncClient):
    app.state.embedder = FakeEmbedder()
    owner, _ = await owner_with_workspace(client)
    conn_id = (await client.post("/api/connections", json={"name": "C"} | CHINOOK, headers=owner)).json()[
        "id"
    ]

    first = (await client.post(f"/api/connections/{conn_id}/sync-schema", headers=owner)).json()
    assert first["indexed"] is True
    async with TestSession() as db:
        assert await db.scalar(select(func.count()).select_from(SchemaEmbedding)) == 11
    calls = app.state.embedder.calls
    second = (await client.post(f"/api/connections/{conn_id}/sync-schema", headers=owner)).json()
    assert second == second | {"changed": False, "indexed": True}
    assert app.state.embedder.calls == calls  # unchanged schema: not re-embedded


async def test_sync_survives_embedding_outage(app, client: AsyncClient):
    app.state.embedder = FakeEmbedder(fail=True)
    owner, _ = await owner_with_workspace(client)
    conn_id = (await client.post("/api/connections", json={"name": "C"} | CHINOOK, headers=owner)).json()[
        "id"
    ]
    r = await client.post(f"/api/connections/{conn_id}/sync-schema", headers=owner)
    assert r.status_code == 200 and r.json()["indexed"] is False and r.json()["tables"] == 11


async def test_system_status(app, client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    status = (await client.get("/api/system/status", headers=owner)).json()
    assert status["guardrails"] == {"max_rows": 1000, "statement_timeout_s": 30.0, "send_rows_to_llm": True}
    assert status == status | {"llm_configured": False, "llm_providers": [], "query_mode": "pipeline"}
    assert "postgres" in status["dialects"]
    assert (await client.get("/api/system/status")).status_code == 401


# --- WebSocket streaming (sync TestClient: httpx has no WebSocket support) --------------


@pytest.fixture
def sync_client(app):
    with TestClient(app) as c:
        yield c
    asyncio.run(_truncate_all())


def _setup_sync(c: TestClient) -> tuple[str, str, str]:
    c.post(
        "/api/auth/register", json={"email": "ws@example.com", "password": "correct-horse", "full_name": "W"}
    )
    token = c.post("/api/auth/login", json={"email": "ws@example.com", "password": "correct-horse"}).json()[
        "access_token"
    ]
    auth = {"Authorization": f"Bearer {token}"}
    ws_id = c.get("/api/workspaces", headers=auth).json()[0]["id"]
    headers = auth | {"X-Workspace-Id": ws_id}
    conn_id = c.post("/api/connections", json={"name": "C"} | CHINOOK, headers=headers).json()["id"]
    assert c.post(f"/api/connections/{conn_id}/sync-schema", headers=headers).status_code == 200
    return token, ws_id, conn_id


def test_stream_emits_steps_then_result(app, sync_client: TestClient):
    app.state.llm = scripted(["SELECT nope FROM customer", SQL])
    token, ws_id, conn_id = _setup_sync(sync_client)

    with sync_client.websocket_connect(f"/api/query/stream?token={token}&workspace_id={ws_id}") as ws:
        ws.send_json({"connection_id": conn_id, "question": "top countries?"})
        events = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] in ("result", "error"):
                break

    kinds = [e["type"] for e in events]
    assert kinds[-1] == "result" and "sql" in kinds
    steps = [(e["step"]["name"], e["step"]["status"]) for e in events if e["type"] == "step"]
    assert steps[:2] == [("intent", "running"), ("intent", "done")]
    assert ("retry", "done") in steps and ("execute", "done") in steps
    result = events[-1]["result"]
    assert result["status"] == "success" and result["rows"][0] == ["USA", 13]
    assert (
        sync_client.get(
            "/api/history", headers={"Authorization": f"Bearer {token}", "X-Workspace-Id": ws_id}
        ).json()[0]["id"]
        == result["id"]
    )


def test_stream_rejects_bad_token(app, sync_client: TestClient):
    with sync_client.websocket_connect("/api/query/stream?token=nope&workspace_id=x") as ws:
        assert ws.receive_json() == {"type": "error", "error": "Not authenticated"}


def test_stream_rejects_foreign_workspace(app, sync_client: TestClient):
    token, _, _ = _setup_sync(sync_client)
    url = f"/api/query/stream?token={token}&workspace_id=00000000-0000-0000-0000-000000000000"
    with sync_client.websocket_connect(url) as ws:
        assert ws.receive_json() == {"type": "error", "error": "Workspace not found"}
