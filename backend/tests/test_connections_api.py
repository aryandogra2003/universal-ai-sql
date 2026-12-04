from httpx import AsyncClient
from sqlalchemy import select

from app.core.crypto import decrypt_secret
from app.models import Connection
from tests.conftest import (
    CHINOOK,
    TestSession,
    add_member,
    owner_with_workspace,
    register_and_login,
    requires_chinook,
)

BODY = {"name": "Chinook"} | CHINOOK


async def test_create_list_delete(client: AsyncClient):
    owner, _ws = await owner_with_workspace(client)

    r = await client.post("/api/connections", json=BODY, headers=owner)
    assert r.status_code == 201, r.text
    created = r.json()
    assert "password" not in created and "password_encrypted" not in created
    assert created["schema_synced_at"] is None
    assert created["ssl_mode"] == "prefer"  # Postgres default when none is given

    r = await client.get("/api/connections", headers=owner)
    assert [c["name"] for c in r.json()] == ["Chinook"]

    r = await client.delete(f"/api/connections/{created['id']}", headers=owner)
    assert r.status_code == 204
    assert (await client.get("/api/connections", headers=owner)).json() == []


async def test_password_is_encrypted_at_rest(client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    await client.post("/api/connections", json=BODY, headers=owner)
    async with TestSession() as db:
        stored = (await db.scalars(select(Connection))).one().password_encrypted
    assert stored != CHINOOK["password"]
    assert decrypt_secret(stored) == CHINOOK["password"]


async def test_duplicate_name_is_409(client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    assert (await client.post("/api/connections", json=BODY, headers=owner)).status_code == 201
    r = await client.post("/api/connections", json=BODY, headers=owner)
    assert r.status_code == 409


async def test_unsupported_dialect_is_400(client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    # SQLite is disabled unless SQLITE_ALLOWED_DIR is configured.
    r = await client.post(
        "/api/connections", json={"name": "f", "dialect": "sqlite", "database": "x.db"}, headers=owner
    )
    assert r.status_code == 400
    assert "not available on this server" in r.json()["detail"]


async def test_server_dialects_require_host_and_user(client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    r = await client.post("/api/connections", json=BODY | {"host": "", "port": 0}, headers=owner)
    assert r.status_code == 422 and "host, port required" in r.text


async def test_roles(client: AsyncClient):
    owner, ws = await owner_with_workspace(client)
    viewer = await add_member(client, owner, ws, "viewer@example.com", "viewer")
    analyst = await add_member(client, owner, ws, "analyst@example.com", "analyst")

    assert (await client.post("/api/connections", json=BODY, headers=viewer)).status_code == 403
    r = await client.post("/api/connections", json=BODY, headers=analyst)
    assert r.status_code == 201
    conn_id = r.json()["id"]

    assert (await client.get("/api/connections", headers=viewer)).status_code == 200
    assert (await client.delete(f"/api/connections/{conn_id}", headers=analyst)).status_code == 403
    assert (await client.delete(f"/api/connections/{conn_id}", headers=owner)).status_code == 204


async def test_workspaces_are_isolated(client: AsyncClient):
    ada, _ = await owner_with_workspace(client, "ada@example.com")
    bob, _ = await owner_with_workspace(client, "bob@example.com")
    conn_id = (await client.post("/api/connections", json=BODY, headers=ada)).json()["id"]

    assert (await client.get("/api/connections", headers=bob)).json() == []
    assert (await client.delete(f"/api/connections/{conn_id}", headers=bob)).status_code == 404
    assert (await client.get(f"/api/connections/{conn_id}/schema", headers=bob)).status_code == 404


async def test_requires_auth_and_workspace(client: AsyncClient):
    assert (await client.get("/api/connections")).status_code == 401
    headers = await register_and_login(client, "ada@example.com")
    assert (await client.get("/api/connections", headers=headers)).status_code == 400


@requires_chinook
async def test_test_endpoint(client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    r = await client.post("/api/connections/test", json=BODY, headers=owner)
    assert r.status_code == 200
    assert r.json()["ok"] is True
    r = await client.post("/api/connections/test", json=BODY | {"password": "nope"}, headers=owner)
    assert r.json() == r.json() | {"ok": False, "message": "Authentication failed for user 'chinook'"}


@requires_chinook
async def test_sync_and_read_schema(client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    conn_id = (await client.post("/api/connections", json=BODY, headers=owner)).json()["id"]

    r = await client.post(f"/api/connections/{conn_id}/sync-schema", headers=owner)
    assert r.status_code == 200, r.text
    assert r.json() == {"tables": 11, "columns": 64, "relations": 11, "changed": True, "indexed": False}

    # Same structure again -> no drift.
    r = await client.post(f"/api/connections/{conn_id}/sync-schema", headers=owner)
    assert r.json()["changed"] is False

    schema = (await client.get(f"/api/connections/{conn_id}/schema", headers=owner)).json()
    tables = {t["name"]: t for t in schema["tables"]}
    assert len(tables) == 11
    assert tables["album"]["schema"] == "public"
    assert tables["album"]["columns"][0] == {
        "name": "album_id",
        "type": "integer",
        "nullable": False,
        "is_primary_key": True,
        "description": None,
    }
    assert {
        "constraint_name": "album_artist_id_fkey",
        "from_schema": "public",
        "from_table": "album",
        "from_column": "artist_id",
        "to_schema": "public",
        "to_table": "artist",
        "to_column": "artist_id",
    } in schema["relations"]

    listed = (await client.get("/api/connections", headers=owner)).json()[0]
    assert listed["schema_synced_at"] is not None


@requires_chinook
async def test_sync_failure_is_502(client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    body = BODY | {"password": "wrong"}
    conn_id = (await client.post("/api/connections", json=body, headers=owner)).json()["id"]
    r = await client.post(f"/api/connections/{conn_id}/sync-schema", headers=owner)
    assert r.status_code == 502
    assert r.json()["detail"] == "Authentication failed for user 'chinook'"


async def test_ssl_mode_is_saved_for_postgres_and_dropped_elsewhere(client: AsyncClient):
    owner, _ = await owner_with_workspace(client)
    r = await client.post("/api/connections", json=BODY | {"ssl_mode": "require"}, headers=owner)
    assert r.json()["ssl_mode"] == "require"

    mysql = BODY | {"name": "m", "dialect": "mysql", "port": 3307, "ssl_mode": "require"}
    r = await client.post("/api/connections", json=mysql, headers=owner)
    assert r.status_code == 201, r.text
    assert r.json()["ssl_mode"] is None

    r = await client.post("/api/connections", json=BODY | {"name": "x", "ssl_mode": "allow"}, headers=owner)
    assert r.status_code == 422
