from fastapi import Depends
from httpx import ASGITransport, AsyncClient

from app.api.deps import require_role
from app.core.db import get_db
from app.main import create_app
from app.models import Role
from tests.conftest import _override_get_db, register_and_login


async def _first_workspace(client: AsyncClient, headers: dict[str, str]) -> dict:
    r = await client.get("/api/workspaces", headers=headers)
    assert r.status_code == 200
    return r.json()[0]


async def test_register_creates_owned_personal_workspace(client: AsyncClient):
    headers = await register_and_login(client, "ada@example.com", name="Ada")
    r = await client.get("/api/workspaces", headers=headers)
    assert r.json() == [{"id": r.json()[0]["id"], "name": "Ada's workspace", "role": "owner"}]


async def test_create_workspace(client: AsyncClient):
    headers = await register_and_login(client, "ada@example.com")
    r = await client.post("/api/workspaces", json={"name": "Analytics"}, headers=headers)
    assert r.status_code == 201
    assert r.json()["role"] == "owner"
    names = [w["name"] for w in (await client.get("/api/workspaces", headers=headers)).json()]
    assert "Analytics" in names


async def test_users_only_see_their_own_workspaces(client: AsyncClient):
    ada = await register_and_login(client, "ada@example.com")
    bob = await register_and_login(client, "bob@example.com")
    ada_ws = await _first_workspace(client, ada)
    bob_ids = [w["id"] for w in (await client.get("/api/workspaces", headers=bob)).json()]
    assert ada_ws["id"] not in bob_ids


async def test_add_member_and_role_rules(client: AsyncClient):
    owner = await register_and_login(client, "owner@example.com")
    viewer = await register_and_login(client, "viewer@example.com")
    outsider = await register_and_login(client, "outsider@example.com")
    ws = await _first_workspace(client, owner)
    url = f"/api/workspaces/{ws['id']}/members"
    in_ws = {"X-Workspace-Id": ws["id"]}

    # Owner adds a viewer.
    r = await client.post(url, json={"email": "viewer@example.com", "role": "viewer"}, headers=owner | in_ws)
    assert r.status_code == 201
    roles = {w["id"]: w["role"] for w in (await client.get("/api/workspaces", headers=viewer)).json()}
    assert roles[ws["id"]] == "viewer"

    # Adding twice -> 409.
    r = await client.post(url, json={"email": "viewer@example.com", "role": "viewer"}, headers=owner | in_ws)
    assert r.status_code == 409

    # A viewer can't add members -> 403.
    r = await client.post(url, json={"email": "outsider@example.com", "role": "viewer"}, headers=viewer | in_ws)
    assert r.status_code == 403

    # A non-member gets 404 (we don't confirm the workspace exists).
    r = await client.post(url, json={"email": "viewer@example.com", "role": "viewer"}, headers=outsider | in_ws)
    assert r.status_code == 404

    # Missing header -> 400.
    r = await client.post(url, json={"email": "outsider@example.com", "role": "viewer"}, headers=owner)
    assert r.status_code == 400


async def test_admin_cannot_grant_owner(client: AsyncClient):
    owner = await register_and_login(client, "owner@example.com")
    admin = await register_and_login(client, "admin@example.com")
    await register_and_login(client, "carol@example.com")
    ws = await _first_workspace(client, owner)
    url = f"/api/workspaces/{ws['id']}/members"
    in_ws = {"X-Workspace-Id": ws["id"]}

    await client.post(url, json={"email": "admin@example.com", "role": "admin"}, headers=owner | in_ws)
    r = await client.post(url, json={"email": "carol@example.com", "role": "owner"}, headers=admin | in_ws)
    assert r.status_code == 403
    r = await client.post(url, json={"email": "carol@example.com", "role": "analyst"}, headers=admin | in_ws)
    assert r.status_code == 201


async def test_viewer_cannot_use_an_analyst_route(client: AsyncClient):
    """Module 2 'done when': a viewer gets 403 on a route that creates things.

    Module 3's POST /api/connections doesn't exist yet, so we mount a stand-in route
    protected exactly the way it will be: Depends(require_role(Role.analyst)).
    """
    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db

    @app.post("/test/create-connection")
    async def fake_create(member=Depends(require_role(Role.analyst))):
        return {"ok": True}

    owner = await register_and_login(client, "owner@example.com")
    viewer = await register_and_login(client, "viewer@example.com")
    ws = await _first_workspace(client, owner)
    in_ws = {"X-Workspace-Id": ws["id"]}
    await client.post(
        f"/api/workspaces/{ws['id']}/members",
        json={"email": "viewer@example.com", "role": "viewer"},
        headers=owner | in_ws,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.post("/test/create-connection", headers=viewer | in_ws)).status_code == 403
        assert (await c.post("/test/create-connection", headers=owner | in_ws)).status_code == 200
