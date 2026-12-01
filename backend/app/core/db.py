"""
Database access.

ENGINE: knows how to reach the DB and keeps a pool of open connections
(opening one is slow). One engine per database for the whole app -> cached.

SESSION (Module 1): a short-lived "unit of work" on top of the engine. You load and
change ORM objects through it, then `commit()` writes everything in one transaction.
One session per request: `get_db` opens it, FastAPI injects it, and it is closed
when the request ends (even if the route raised).

ASYNC: `await` an async function to actually run it; `async with` for
async context managers (auto-cleanup). `+asyncpg` in the URL = async driver.

text("..."): marks a raw string as SQL on purpose. `SELECT 1` is the cheapest
"are you there?" query.
"""

import logging
from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@lru_cache
def get_engine() -> AsyncEngine:
    settings = get_settings()
    return create_async_engine(
        settings.app_database_url,  # first positional arg = the URL
        pool_pre_ping=True,  # test a pooled connection before handing it out
        connect_args={"timeout": 3},  # give up connecting after 3s
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: after commit(), objects keep their loaded values,
    # so we can still return them from the route without another DB round trip
    # (in async code, an accidental lazy reload would raise an error).
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request.

    `yield` makes this a generator dependency: code before yield runs before the
    route, code after (here: closing the session via `async with`) runs after it.
    """
    async with get_sessionmaker()() as session:
        yield session


async def ping_db() -> bool:
    """Return True if the app DB answers, False otherwise. Never raises."""
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        # A health check must REPORT problems, not crash because of them.
        # But a broad except also swallows OUR bugs, so always log what was caught.
        logger.exception("DB ping failed")
        return False
