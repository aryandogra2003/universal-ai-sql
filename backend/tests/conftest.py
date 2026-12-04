"""Test fixtures.

Tests run against a separate `appdb_test` database (created on demand, tables built from
the models, truncated after each test). NullPool is used because pytest-asyncio gives each
test its own event loop and pooled asyncpg connections can't cross loops.
"""

import asyncio
import os
import socket
from collections.abc import AsyncIterator

# Must be set BEFORE anything imports app settings (env vars beat .env values).
TEST_DB = "appdb_test"
os.environ["APP_DATABASE_URL"] = f"postgresql+asyncpg://app:app@localhost:5432/{TEST_DB}"
os.environ["JWT_SECRET"] = "test-secret-not-for-production-0123456789abcdef"
os.environ["ENCRYPTION_KEY"] = "q2Vw0f3kq8b6m8a2l1x0YkqH0vV3t1sW9yJ8b2Nn4Zc="  # test-only Fernet key
# No real LLM/embedding providers in tests: each test installs a scripted fake when needed.
os.environ["GROQ_API_KEY"] = ""
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["OLLAMA_ENABLED"] = "false"
os.environ["EMBEDDINGS_ENABLED"] = "false"
os.environ["RATE_LIMIT_LOGIN_PER_MIN"] = "1000"
os.environ["RATE_LIMIT_QUERY_PER_MIN"] = "1000"
os.environ["LOG_LEVEL"] = "WARNING"

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.core.db import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402

engine = create_async_engine(os.environ["APP_DATABASE_URL"], poolclass=NullPool)
TestSession = async_sessionmaker(engine, expire_on_commit=False)


async def _prepare_database() -> None:
    admin = await asyncpg.connect("postgresql://app:app@localhost:5432/appdb", timeout=5)
    try:
        exists = await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB)
        if not exists:
            await admin.execute(f'CREATE DATABASE "{TEST_DB}"')
    finally:
        await admin.close()
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    asyncio.run(_prepare_database())


async def _override_get_db() -> AsyncIterator[AsyncSession]:
    async with TestSession() as session:
        yield session


async def _truncate_all() -> None:
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def app() -> FastAPI:
    """A fresh app wired to the test database. Set `app.state.llm` to a FakeLLM as needed."""
    application = create_app()
    application.dependency_overrides[get_db] = _override_get_db
    return application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    # ASGITransport doesn't run lifespan events, so close cached customer-DB pools here.
    await app.state.connection_manager.close_all()
    await _truncate_all()


# --- helpers -------------------------------------------------------------------


async def register_and_login(
    client: AsyncClient, email: str, password: str = "correct-horse", name: str = "Test User"
) -> dict[str, str]:
    """Create a user and return auth headers for them."""
    r = await client.post(
        "/api/auth/register", json={"email": email, "password": password, "full_name": name}
    )
    assert r.status_code == 201, r.text
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def owner_with_workspace(
    client: AsyncClient, email: str = "owner@example.com"
) -> tuple[dict[str, str], str]:
    """Register a user; return headers scoped to their personal workspace, and its id."""
    headers = await register_and_login(client, email)
    ws_id = (await client.get("/api/workspaces", headers=headers)).json()[0]["id"]
    return headers | {"X-Workspace-Id": ws_id}, ws_id


async def add_member(
    client: AsyncClient, owner: dict[str, str], ws_id: str, email: str, role: str
) -> dict[str, str]:
    """Register `email`, add them to the workspace with `role`, return their scoped headers."""
    headers = await register_and_login(client, email)
    r = await client.post(
        f"/api/workspaces/{ws_id}/members", json={"email": email, "role": role}, headers=owner
    )
    assert r.status_code == 201, r.text
    return headers | {"X-Workspace-Id": ws_id}


# --- Chinook sample database (docker compose service `customerdb`) -------------------

CHINOOK = {
    "dialect": "postgres",
    "host": "localhost",
    "port": 5433,
    "database": "chinook",
    "username": "chinook",
    "password": "chinook",
}


def _chinook_reachable() -> bool:
    try:
        with socket.create_connection((CHINOOK["host"], CHINOOK["port"]), timeout=1):
            return True
    except OSError:
        return False


requires_chinook = pytest.mark.skipif(
    not _chinook_reachable(), reason="Chinook container not running (docker compose up -d)"
)
