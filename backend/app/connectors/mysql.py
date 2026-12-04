"""MySQL / MariaDB connector (aiomysql through a small SQLAlchemy pool)."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pymysql
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlglot.tokens import Tokenizer, TokenType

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

_TABLES_SQL = """
SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_ROWS, TABLE_COMMENT, TABLE_TYPE
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
ORDER BY TABLE_NAME
"""

_COLUMNS_SQL = """
SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY, ORDINAL_POSITION, COLUMN_COMMENT
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
ORDER BY TABLE_NAME, ORDINAL_POSITION
"""

_RELATIONS_SQL = """
SELECT CONSTRAINT_NAME, TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_SCHEMA,
       REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME, ORDINAL_POSITION
FROM information_schema.KEY_COLUMN_USAGE
WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY CONSTRAINT_NAME, ORDINAL_POSITION
"""

# MySQL error codes we translate into friendly messages.
_ACCESS_DENIED = {1044, 1045, 1698}
_UNKNOWN_DB = 1049
_CANT_CONNECT = {2002, 2003, 2005, 2006, 2013}
_TIMEOUT = {3024, 1317}  # max_execution_time exceeded / query interrupted
_READ_ONLY = 1792


class MySQLConnector(BaseConnector):
    dialect = "mysql"

    def __init__(self, params: ConnectionParams, **kwargs: float) -> None:
        super().__init__(params, **kwargs)
        self._engine: AsyncEngine = create_async_engine(
            URL.create(
                "mysql+aiomysql",
                username=params.username,
                password=params.password,
                host=params.host,
                port=params.port,
                database=params.database,
            ),
            pool_size=2,
            max_overflow=3,
            pool_pre_ping=True,
            pool_recycle=1800,
            connect_args={"connect_timeout": int(self.connect_timeout_s), "charset": "utf8mb4"},
        )

    @asynccontextmanager
    async def _read_only(self, timeout_s: float | None = None) -> AsyncIterator[Any]:
        """A cursor inside a READ ONLY transaction with a per-statement time limit."""
        timeout_ms = int((timeout_s or self.statement_timeout_s) * 1000)
        async with self._engine.connect() as sa_conn:
            raw = await sa_conn.get_raw_connection()
            conn = raw.driver_connection
            cur = await conn.cursor()
            try:
                await cur.execute(f"SET SESSION max_execution_time = {timeout_ms}")
                await cur.execute("START TRANSACTION READ ONLY")
                yield cur
            finally:
                try:
                    await conn.rollback()
                finally:
                    await cur.close()

    async def test(self) -> TestResult:
        start = time.perf_counter()
        try:
            async with self._read_only(timeout_s=self.connect_timeout_s) as cur:
                await cur.execute("SELECT VERSION()")
                (version,) = await cur.fetchone()
        except Exception as exc:
            return TestResult(False, self._describe(exc), _ms(start))
        return TestResult(True, f"Connected to MySQL {version}", _ms(start))

    async def introspect(self) -> SchemaSnapshot:
        try:
            async with self._read_only() as cur:
                await cur.execute(_TABLES_SQL)
                table_rows = await cur.fetchall()
                await cur.execute(_COLUMNS_SQL)
                column_rows = await cur.fetchall()
                await cur.execute(_RELATIONS_SQL)
                relation_rows = await cur.fetchall()
        except Exception as exc:
            raise ConnectorError(self._describe(exc)) from exc

        columns: dict[str, list[ColumnInfo]] = {}
        for table, name, ctype, nullable, key, ordinal, comment in column_rows:
            columns.setdefault(table, []).append(
                ColumnInfo(
                    name=name,
                    data_type=ctype,
                    nullable=nullable == "YES",
                    is_primary_key=key == "PRI",
                    ordinal=int(ordinal),
                    description=comment or None,
                )
            )
        tables = [
            TableInfo(
                schema=schema,
                name=name,
                row_estimate=int(rows) if rows is not None and ttype == "BASE TABLE" else None,
                description=comment or None,
                columns=columns.get(name, []),
            )
            for schema, name, rows, comment, ttype in table_rows
        ]
        schema = tables[0].schema if tables else self.params.database
        visible = {t.name for t in tables}
        relations = [
            RelationInfo(cname, schema, table, col, ref_schema, ref_table, ref_col, int(pos))
            for cname, table, col, ref_schema, ref_table, ref_col, pos in relation_rows
            if table in visible and ref_table in visible and ref_schema == schema
        ]
        return SchemaSnapshot(tables=tables, relations=relations)

    async def execute(self, sql: str, *, limit: int, timeout_s: float | None = None) -> QueryRows:
        # The driver accepts several statements per call, and "...; COMMIT; DELETE ..." would
        # escape the read-only transaction. Refuse anything but one statement up front.
        if _statement_count(sql) != 1:
            raise ConnectorError("Exactly one statement is allowed")
        try:
            async with self._read_only(timeout_s) as cur:
                # No args: aiomysql sends the text untouched (no %-formatting).
                await cur.execute(sql)
                columns = [d[0] for d in cur.description] if cur.description else []
                records = await cur.fetchmany(limit + 1) if columns else []
        except Exception as exc:
            raise ConnectorError(self._describe(exc, timeout_s)) from exc
        rows = [list(r) for r in records[:limit]]
        return QueryRows(columns=columns, rows=rows, truncated=len(records) > limit)

    async def close(self) -> None:
        await self._engine.dispose()

    def _describe(self, exc: BaseException, timeout_s: float | None = None) -> str:
        target = f"{self.params.host}:{self.params.port}"
        for e in _chain(exc):
            if isinstance(e, pymysql.err.MySQLError) and e.args and isinstance(e.args[0], int):
                code, message = e.args[0], str(e.args[1]) if len(e.args) > 1 else str(e)
                if code in _ACCESS_DENIED:
                    return f"Authentication failed for user '{self.params.username}'"
                if code == _UNKNOWN_DB:
                    return f"Database '{self.params.database}' does not exist"
                if code in _CANT_CONNECT:
                    return f"Could not reach {target}"
                if code in _TIMEOUT:
                    return f"Query exceeded the {timeout_s or self.statement_timeout_s:g}s time limit"
                if code == _READ_ONLY:
                    return "Cannot modify data in a read-only transaction"
                return message
            if isinstance(e, TimeoutError):
                return f"Timed out after {self.connect_timeout_s:g}s connecting to {target}"
            if isinstance(e, OSError):
                return f"Could not reach {target}: {e.strerror or e}"
        return f"Could not connect to {target}"


def _statement_count(sql: str) -> int:
    """Statements in `sql`, using a real tokenizer (semicolons in strings/comments don't count)."""
    try:
        tokens = Tokenizer(dialect="mysql").tokenize(sql)
    except Exception:
        return 0  # untokenizable: refuse
    count, pending = 0, False
    for token in tokens:
        if token.token_type == TokenType.SEMICOLON:
            count += pending
            pending = False
        else:
            pending = True
    return count + pending


def _chain(exc: BaseException) -> list[BaseException]:
    seen: list[BaseException] = []
    stack: list[BaseException | None] = [exc]
    while stack:
        e = stack.pop()
        if e is None or e in seen:
            continue
        seen.append(e)
        stack += [e.__cause__, e.__context__, getattr(e, "orig", None)]
    return seen


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)
