"""
Test setup.

- Tests use a SEPARATE database (appdb_test) on the same Postgres server, created
  automatically, so running tests never touches your dev data.
- Tables are created straight from the models (create_all) once per run, and
  emptied after every test, so each test starts from a clean slate.
- The app is exercised over real HTTP semantics with httpx + ASGITransport
  (no server process needed): requests go straight into the ASGI app.
- NullPool: every session opens a fresh connection. pytest-asyncio gives each test its
  own event loop, and pooled asyncpg connections can't be shared across loops.
"""

import asyncio
import os
from collections.abc import AsyncIterator

# Must be set BEFORE anything imports app settings (env vars beat .env values).
TEST_DB = "appdb_test"
os.environ["APP_DATABASE_URL"] = f"postgresql+asyncpg://app:app@localhost:5432/{TEST_DB}"
os.environ["JWT_SECRET"] = "test-secret-not-for-production-0123456789abcdef"

import asyncpg  # noqa: E402
import pytest  # noqa: E402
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
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    asyncio.run(_prepare_database())


async def _override_get_db() -> AsyncIterator[AsyncSession]:
    async with TestSession() as session:
        yield session


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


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
