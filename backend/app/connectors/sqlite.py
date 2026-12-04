"""SQLite connector. The `database` field is a file path, confined to SQLITE_ALLOWED_DIR."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

import aiosqlite

from app.connectors.base import (
    BaseConnector,
    ColumnInfo,
    ConnectorError,
    QueryRows,
    RelationInfo,
    SchemaSnapshot,
    TableInfo,
    TestResult,
)
from app.core.config import get_settings

_SCHEMA = "main"


def resolve_sqlite_path(database: str, allowed_dir: str) -> Path:
    """The real path of `database`, which must be an existing file inside `allowed_dir`.

    Prevents users from opening arbitrary files on the server (e.g. the app's own data).
    """
    if not allowed_dir:
        raise ConnectorError("SQLite connections are disabled on this server (SQLITE_ALLOWED_DIR is not set)")
    root = Path(allowed_dir).resolve()
    candidate = Path(database)
    path = (candidate if candidate.is_absolute() else root / candidate).resolve()
    if not path.is_relative_to(root):
        raise ConnectorError(f"SQLite files must be inside {root}")
    if not path.is_file():
        raise ConnectorError(f"SQLite file '{database}' does not exist")
    return path


class SQLiteConnector(BaseConnector):
    dialect = "sqlite"

    @asynccontextmanager
    async def _open(self, timeout_s: float | None = None) -> AsyncIterator[aiosqlite.Connection]:
        path = resolve_sqlite_path(self.params.database, get_settings().sqlite_allowed_dir)
        # mode=ro: the OS-level file handle is read-only; query_only blocks writes at the SQL level.
        uri = f"file:{quote(path.as_posix())}?mode=ro"
        deadline = time.monotonic() + (timeout_s or self.statement_timeout_s)
        try:
            conn = await aiosqlite.connect(uri, uri=True, timeout=self.connect_timeout_s)
        except sqlite3.Error as exc:
            raise ConnectorError(f"Could not open SQLite file: {exc}") from exc
        try:
            await conn.execute("PRAGMA query_only = 1")
            # Abort long-running statements: SQLite calls this every N VM instructions.
            await conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
            yield conn
        finally:
            await conn.close()

    async def test(self) -> TestResult:
        start = time.perf_counter()
        try:
            async with (
                self._open(self.connect_timeout_s) as conn,
                conn.execute("SELECT sqlite_version()") as cur,
            ):
                (version,) = await cur.fetchone()  # type: ignore[misc]
        except ConnectorError as exc:
            return TestResult(False, str(exc), _ms(start))
        except sqlite3.Error as exc:
            return TestResult(False, f"SQLite error: {exc}", _ms(start))
        return TestResult(True, f"Opened SQLite {version} database", _ms(start))

    async def introspect(self) -> SchemaSnapshot:
        try:
            async with self._open() as conn:
                async with conn.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ) as cur:
                    names = [r[0] for r in await cur.fetchall()]
                tables, relations = [], []
                for name in names:
                    async with conn.execute(f"PRAGMA table_info({_quote(name)})") as cur:
                        cols = await cur.fetchall()
                    async with conn.execute(f"PRAGMA foreign_key_list({_quote(name)})") as cur:
                        fks = await cur.fetchall()
                    tables.append(
                        TableInfo(
                            schema=_SCHEMA,
                            name=name,
                            row_estimate=None,
                            description=None,
                            columns=[
                                # cid, name, type, notnull, default, pk
                                ColumnInfo(
                                    c[1], c[2] or "ANY", not c[3] and not c[5], bool(c[5]), int(c[0]) + 1
                                )
                                for c in cols
                            ],
                        )
                    )
                    # id, seq, table, from, to, on_update, on_delete, match
                    for fk in fks:
                        relations.append(
                            RelationInfo(
                                f"{name}_fk_{fk[0]}",
                                _SCHEMA,
                                name,
                                fk[3],
                                _SCHEMA,
                                fk[2],
                                fk[4] or "rowid",
                                int(fk[1]) + 1,
                            )
                        )
        except sqlite3.Error as exc:
            raise ConnectorError(f"SQLite error: {exc}") from exc
        visible = {t.name for t in tables}
        return SchemaSnapshot(tables=tables, relations=[r for r in relations if r.to_table in visible])

    async def execute(self, sql: str, *, limit: int, timeout_s: float | None = None) -> QueryRows:
        try:
            # execute() runs exactly one statement; more raise "You can only execute one statement".
            async with self._open(timeout_s) as conn, conn.execute(sql) as cur:
                columns = [d[0] for d in cur.description] if cur.description else []
                records = await cur.fetchmany(limit + 1) if columns else []
        except sqlite3.OperationalError as exc:
            if "interrupted" in str(exc):
                raise ConnectorError(
                    f"Query exceeded the {timeout_s or self.statement_timeout_s:g}s time limit"
                ) from exc
            raise ConnectorError(str(exc)) from exc
        except (sqlite3.Error, sqlite3.Warning) as exc:
            raise ConnectorError(str(exc)) from exc
        rows = [list(r) for r in records[:limit]]
        return QueryRows(columns=columns, rows=rows, truncated=len(records) > limit)

    async def close(self) -> None:
        return None  # a connection is opened per call


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)
