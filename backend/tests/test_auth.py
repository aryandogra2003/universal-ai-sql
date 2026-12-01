from httpx import AsyncClient

from tests.conftest import register_and_login


async def test_register_returns_user_without_password(client: AsyncClient):
    r = await client.post(
        "/api/auth/register",
        json={"email": "Ada@Example.com", "password": "correct-horse", "full_name": "Ada"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "ada@example.com"  # normalized to lowercase
    assert set(body) == {"id", "email", "full_name", "created_at"}  # no password_hash!


async def test_register_duplicate_email_is_409(client: AsyncClient):
    payload = {"email": "ada@example.com", "password": "correct-horse", "full_name": "Ada"}
    assert (await client.post("/api/auth/register", json=payload)).status_code == 201
    payload["email"] = "ADA@example.com"  # same email, different case
    r = await client.post("/api/auth/register", json=payload)
    assert r.status_code == 409
    assert r.json()["detail"] == "Email is already registered"


async def test_register_validates_input(client: AsyncClient):
    r = await client.post(
        "/api/auth/register", json={"email": "not-an-email", "password": "short", "full_name": "X"}
    )
    assert r.status_code == 422
    fields = {e["loc"][-1] for e in r.json()["detail"]}
    assert fields == {"email", "password"}


async def test_login_and_me(client: AsyncClient):
    headers = await register_and_login(client, "ada@example.com", name="Ada")
    r = await client.get("/api/auth/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["full_name"] == "Ada"


async def test_login_wrong_password_and_unknown_email_look_the_same(client: AsyncClient):
    await register_and_login(client, "ada@example.com")
    wrong_pw = await client.post(
        "/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password"}
    )
    no_user = await client.post(
        "/api/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"}
    )
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json()


async def test_me_requires_valid_token(client: AsyncClient):
    assert (await client.get("/api/auth/me")).status_code == 401

    headers = await register_and_login(client, "ada@example.com")
    token = headers["Authorization"].removeprefix("Bearer ")
    # Flip one character in the signature: the token must be rejected.
    tampered = token[:-2] + ("A" if token[-2] != "A" else "B") + token[-1]
    r = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"})
    assert r.status_code == 401
