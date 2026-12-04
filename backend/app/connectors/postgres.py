"""PostgreSQL connector (asyncpg through a small SQLAlchemy pool)."""

from __future__ import annotations

import socket
import ssl
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.connectors.base import (
    BaseConnector,
    ColumnInfo,
    ConnectionParams,
    ConnectorError,
    QueryRows,
    RelationInfo,
    SchemaSnapshot,
    TableInfo,
    TestResult,
)

# Shared filter: user-visible tables/views, no system schemas, no partition children.
_RELATION_FILTER = """
    c.relkind IN ('r', 'p', 'v', 'm', 'f')
    AND NOT c.relispartition
    AND n.nspname NOT IN ('pg_catalog', 'information_schema')
    AND n.nspname NOT LIKE 'pg\\_toast%'
    AND n.nspname NOT LIKE 'pg\\_temp%'
    AND has_table_privilege(c.oid, 'SELECT')
"""

_TABLES_SQL = f"""
SELECT n.nspname AS schema, c.relname AS name,
       CASE WHEN c.reltuples < 0 THEN NULL ELSE c.reltuples::bigint END AS row_estimate,
       obj_description(c.oid, 'pg_class') AS description
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE {_RELATION_FILTER}
ORDER BY 1, 2
"""

_COLUMNS_SQL = f"""
SELECT n.nspname AS schema, c.relname AS table_name, a.attname AS name,
       format_type(a.atttypid, a.atttypmod) AS data_type,
       NOT a.attnotnull AS nullable,
       a.attnum AS ordinal,
       col_description(c.oid, a.attnum) AS description,
       COALESCE(a.attnum = ANY (pk.conkey), false) AS is_primary_key
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_constraint pk ON pk.conrelid = c.oid AND pk.contype = 'p'
WHERE a.attnum > 0 AND NOT a.attisdropped AND {_RELATION_FILTER}
ORDER BY 1, 2, a.attnum
"""

_RELATIONS_SQL = """
SELECT con.conname AS constraint_name,
       fn.nspname AS from_schema, fc.relname AS from_table, fa.attname AS from_column,
       tn.nspname AS to_schema, tc.relname AS to_table, ta.attname AS to_column,
       k.position::int AS position
FROM pg_constraint con
JOIN pg_class fc ON fc.oid = con.conrelid
JOIN pg_namespace fn ON fn.oid = fc.relnamespace
JOIN pg_class tc ON tc.oid = con.confrelid
JOIN pg_namespace tn ON tn.oid = tc.relnamespace
CROSS JOIN LATERAL unnest(con.conkey, con.confkey) WITH ORDINALITY AS k(from_attnum, to_attnum, position)
JOIN pg_attribute fa ON fa.attrelid = con.conrelid AND fa.attnum = k.from_attnum
JOIN pg_attribute ta ON ta.attrelid = con.confrelid AND ta.attnum = k.to_attnum
WHERE con.contype = 'f'
  AND fn.nspname NOT IN ('pg_catalog', 'information_schema')
ORDER BY con.conname, k.position
"""


class PostgresConnector(BaseConnector):
    dialect = "postgres"

    def __init__(self, params: ConnectionParams, **kwargs: float) -> None:
        super().__init__(params, **kwargs)
        self._engine: AsyncEngine = create_async_engine(
            # URL.create escapes special characters in the password (e.g. "@", "/").
            URL.create(
                "postgresql+asyncpg",
                username=params.username,
                password=params.password,
                host=params.host,
                port=params.port,
                database=params.database,
                # Hosted Postgres often sits behind a transaction-mode pooler (Supabase
                # port 6543, Neon "-pooler" hosts). Consecutive transactions can land on
                # different server connections there, so cached prepared statements break.
                query={"prepared_statement_cache_size": "0"},
            ),
            pool_size=2,
            max_overflow=3,
            pool_pre_ping=True,
            pool_recycle=1800,
            connect_args={
                "timeout": self.connect_timeout_s,
                "ssl": params.ssl_mode or "prefer",
                "statement_cache_size": 0,
                # Unique names: a pooler can hand our session a server connection that
                # another client already prepared "__asyncpg_stmt_1__" on.
                "prepared_statement_name_func": _statement_name,
                "server_settings": {"application_name": "universal-ai-sql"},
            },
        )

    @asynccontextmanager
    async def _read_only(self, timeout_s: float | None = None) -> AsyncIterator[asyncpg.Connection]:
        """A pooled asyncpg connection inside a READ ONLY transaction with a statement timeout.

        Read-only is enforced by Postgres itself: even if a write slips past validation,
        the server rejects it.
        """
        timeout_ms = int((timeout_s or self.statement_timeout_s) * 1000)
        async with self._engine.connect() as sa_conn:
            raw = await sa_conn.get_raw_connection()
            conn: asyncpg.Connection = raw.driver_connection  # type: ignore[assignment]
            async with conn.transaction(readonly=True):
                await conn.execute(f"SET LOCAL statement_timeout = {timeout_ms}")
                yield conn

    async def test(self) -> TestResult:
        start = time.perf_counter()
        try:
            async with self._read_only(timeout_s=self.connect_timeout_s) as conn:
                version = await conn.fetchval("SHOW server_version")
        except Exception as exc:  # report, never raise
            return TestResult(False, describe_error(exc, self.params, self.connect_timeout_s), _ms(start))
        return TestResult(True, f"Connected to PostgreSQL {version}", _ms(start))

    async def introspect(self) -> SchemaSnapshot:
        try:
            async with self._read_only() as conn:
                table_rows = await conn.fetch(_TABLES_SQL)
                column_rows = await conn.fetch(_COLUMNS_SQL)
                relation_rows = await conn.fetch(_RELATIONS_SQL)
        except Exception as exc:
            raise ConnectorError(describe_error(exc, self.params, self.connect_timeout_s)) from exc

        columns: dict[tuple[str, str], list[ColumnInfo]] = {}
        for r in column_rows:
            columns.setdefault((r["schema"], r["table_name"]), []).append(
                ColumnInfo(
                    name=r["name"],
                    data_type=r["data_type"],
                    nullable=r["nullable"],
                    is_primary_key=r["is_primary_key"],
                    ordinal=r["ordinal"],
                    description=r["description"],
                )
            )
        tables = [
            TableInfo(
                schema=r["schema"],
                name=r["name"],
                row_estimate=r["row_estimate"],
                description=r["description"],
                columns=columns.get((r["schema"], r["name"]), []),
            )
            for r in table_rows
        ]
        visible = {(t.schema, t.name) for t in tables}
        relations = [
            RelationInfo(**dict(r))
            for r in relation_rows
            if (r["from_schema"], r["from_table"]) in visible and (r["to_schema"], r["to_table"]) in visible
        ]
        return SchemaSnapshot(tables=tables, relations=relations)

    async def execute(self, sql: str, *, limit: int, timeout_s: float | None = None) -> QueryRows:
        try:
            async with self._read_only(timeout_s) as conn:
                # prepare() rejects multiple statements, and a cursor fetches only what we need.
                stmt = await conn.prepare(sql, name=_statement_name())
                columns = [a.name for a in stmt.get_attributes()]
                if columns:
                    cursor = await stmt.cursor()
                    records = await cursor.fetch(limit + 1)
                else:  # statement returns no rows
                    await stmt.fetch()
                    records = []
        except asyncpg.QueryCanceledError as exc:
            raise ConnectorError(
                f"Query exceeded the {timeout_s or self.statement_timeout_s:g}s time limit"
            ) from exc
        except asyncpg.PostgresError as exc:
            raise ConnectorError(_pg_message(exc)) from exc
        except Exception as exc:
            raise ConnectorError(describe_error(exc, self.params, self.connect_timeout_s)) from exc

        rows = [list(r.values()) for r in records[:limit]]
        return QueryRows(columns=columns, rows=rows, truncated=len(records) > limit)

    async def close(self) -> None:
        await self._engine.dispose()


def _statement_name() -> str:
    return f"__uaisql_{uuid.uuid4().hex}__"


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def _pg_message(exc: asyncpg.PostgresError) -> str:
    msg = getattr(exc, "message", None) or str(exc)
    detail = getattr(exc, "detail", None)
    return f"{msg} ({detail})" if detail else msg


def _root_causes(exc: BaseException) -> list[BaseException]:
    """The exception plus everything it wraps (SQLAlchemy wraps driver errors)."""
    seen: list[BaseException] = []
    stack: list[BaseException | None] = [exc]
    while stack:
        e = stack.pop()
        if e is None or e in seen:
            continue
        seen.append(e)
        stack += [e.__cause__, e.__context__, getattr(e, "orig", None)]
    return seen


def describe_error(exc: BaseException, params: ConnectionParams, timeout_s: float) -> str:
    """Turn driver/network errors into short, user-facing messages (never includes the password)."""
    target = f"{params.host}:{params.port}"
    for e in _root_causes(exc):
        if isinstance(e, asyncpg.InvalidPasswordError):
            return f"Authentication failed for user '{params.username}'"
        if isinstance(e, asyncpg.InvalidCatalogNameError):
            return f"Database '{params.database}' does not exist"
        if isinstance(e, asyncpg.InvalidAuthorizationSpecificationError):
            return f"User '{params.username}' is not allowed to connect"
        if isinstance(e, asyncpg.PostgresError):
            return _pg_message(e)
        if isinstance(e, ssl.SSLCertVerificationError):
            return (
                f"The server certificate for {params.host} could not be verified "
                f"({e.verify_message}). Use SSL mode 'require' to encrypt without verifying."
            )
        if "rejected SSL upgrade" in str(e):
            return f"{target} does not accept encrypted connections. Choose a weaker SSL mode."
        if isinstance(e, socket.gaierror):
            if params.host.endswith(".supabase.co"):
                return (
                    f"Could not resolve {params.host}. Supabase direct connections are IPv6 only; "
                    "use the Session pooler host from Connect in the Supabase dashboard instead."
                )
            return f"Could not resolve host {params.host}"
        # Order matters: TimeoutError and ConnectionRefusedError are both OSError subclasses.
        if isinstance(e, TimeoutError):
            return f"Timed out after {timeout_s:g}s connecting to {target}"
        if isinstance(e, ConnectionRefusedError):
            return f"Connection refused by {target} (is the database running and the port right?)"
        if isinstance(e, OSError):
            return f"Could not reach {target}: {e.strerror or e}"
    return f"Could not connect to {target}"
