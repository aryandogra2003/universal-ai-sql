"""Integration tests for PostgresConnector against the Chinook container (docker compose)."""

import pytest

from app.connectors import ConnectionParams, ConnectorError, build_connector
from tests.conftest import CHINOOK, requires_chinook

pytestmark = requires_chinook


@pytest.fixture
async def chinook():
    connector = build_connector(ConnectionParams(**CHINOOK))
    yield connector
    await connector.close()


async def test_test_succeeds(chinook):
    result = await chinook.test()
    assert result.ok, result.message
    assert result.message.startswith("Connected to PostgreSQL")


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ({"password": "wrong"}, "Authentication failed for user 'chinook'"),
        ({"database": "nope"}, "Database 'nope' does not exist"),
    ],
)
async def test_test_reports_clear_errors(override, expected):
    connector = build_connector(ConnectionParams(**(CHINOOK | override)))
    try:
        result = await connector.test()
    finally:
        await connector.close()
    assert not result.ok
    assert result.message == expected


async def test_introspect_chinook(chinook):
    snapshot = await chinook.introspect()
    tables = {t.name: t for t in snapshot.tables}
    assert len(tables) == 11
    assert [c.name for c in tables["invoice_line"].columns if c.is_primary_key] == ["invoice_line_id"]
    fks = {(r.from_table, r.from_column, r.to_table, r.to_column) for r in snapshot.relations}
    assert len(fks) == 11
    assert ("track", "album_id", "album", "album_id") in fks
    assert ("employee", "reports_to", "employee", "employee_id") in fks  # self-reference


async def test_fingerprint_is_stable(chinook):
    assert (await chinook.introspect()).fingerprint() == (await chinook.introspect()).fingerprint()


async def test_execute_limits_rows(chinook):
    result = await chinook.execute("SELECT customer_id FROM customer ORDER BY customer_id", limit=5)
    assert result.columns == ["customer_id"]
    assert result.rows == [[1], [2], [3], [4], [5]]
    assert result.truncated


async def test_execute_does_not_parse_colons_as_parameters(chinook):
    result = await chinook.execute("SELECT 'a:b'::text AS x", limit=5)
    assert result.rows == [["a:b"]]
    assert not result.truncated


@pytest.mark.parametrize(
    ("sql", "message"),
    [
        ("DELETE FROM invoice_line", "read-only transaction"),
        ("SELECT 1; SELECT 2", "multiple commands"),
        ("SELECT missing FROM customer", 'column "missing" does not exist'),
        ("SELECT pg_sleep(2)", "time limit"),
    ],
)
async def test_execute_rejects(chinook, sql, message):
    with pytest.raises(ConnectorError, match=message):
        await chinook.execute(sql, limit=5, timeout_s=0.5)


@pytest.mark.parametrize(("ssl_mode", "ok"), [("disable", True), ("prefer", True), ("require", False)])
async def test_ssl_mode_reaches_the_driver(ssl_mode, ok):
    # The local Chinook container has no TLS, so only "require" fails.
    connector = build_connector(ConnectionParams(**(CHINOOK | {"ssl_mode": ssl_mode})))
    try:
        result = await connector.test()
    finally:
        await connector.close()
    assert result.ok is ok, result.message
    if not ok:
        assert "does not accept encrypted connections" in result.message


async def test_queries_work_without_statement_cache():
    # Pooler-safe settings: every statement gets a unique name and nothing is cached.
    connector = build_connector(ConnectionParams(**CHINOOK))
    try:
        for _ in range(3):
            rows = await connector.execute("SELECT 1 AS one", limit=10)
            assert rows.rows == [[1]]
    finally:
        await connector.close()
