"""MySQL (docker compose --profile mysql) and SQLite connectors."""

import socket
import sqlite3

import pytest

from app.connectors import ConnectionParams, ConnectorError, build_connector
from app.connectors.sqlite import resolve_sqlite_path
from app.core.config import get_settings


def _reachable(port: int) -> bool:
    try:
        with socket.create_connection(("localhost", port), timeout=1):
            return True
    except OSError:
        return False


MYSQL = {
    "dialect": "mysql",
    "host": "localhost",
    "port": 3307,
    "database": "Chinook",
    "username": "chinook",
    "password": "chinook",
}
requires_mysql = pytest.mark.skipif(
    not _reachable(3307), reason="MySQL Chinook not running (docker compose --profile mysql up -d)"
)


@pytest.fixture
async def mysql():
    c = build_connector(ConnectionParams(**MYSQL))
    yield c
    await c.close()


@requires_mysql
async def test_mysql_test_and_errors(mysql):
    ok = await mysql.test()
    assert ok.ok and ok.message.startswith("Connected to MySQL 8.4")
    bad = build_connector(ConnectionParams(**(MYSQL | {"password": "nope"})))
    result = await bad.test()
    await bad.close()
    assert result.message == "Authentication failed for user 'chinook'"


@requires_mysql
async def test_mysql_introspect(mysql):
    snap = await mysql.introspect()
    tables = {t.name: t for t in snap.tables}
    assert len(tables) == 11 and tables["Album"].schema == "Chinook"
    assert [c.name for c in tables["InvoiceLine"].columns if c.is_primary_key] == ["InvoiceLineId"]
    assert ("Track", "AlbumId", "Album") in {
        (r.from_table, r.from_column, r.to_table) for r in snap.relations
    }
    assert len(snap.relations) == 11


@requires_mysql
async def test_mysql_execute_is_read_only_and_limited(mysql):
    r = await mysql.execute("SELECT CustomerId FROM Customer ORDER BY CustomerId", limit=3)
    assert r.columns == ["CustomerId"] and r.rows == [[1], [2], [3]] and r.truncated
    assert (await mysql.execute("SELECT 'a%s'", limit=1)).rows == [["a%s"]]  # no %-formatting
    with pytest.raises(ConnectorError, match=r"read-only|command denied"):
        await mysql.execute("DELETE FROM InvoiceLine", limit=1)
    with pytest.raises(ConnectorError, match="one statement"):
        await mysql.execute("SELECT 1; COMMIT; DELETE FROM InvoiceLine", limit=1)
    # (SLEEP() isn't usable here: MySQL makes an interrupted SLEEP return 1, not an error.)
    with pytest.raises(ConnectorError, match="time limit"):
        await mysql.execute(
            "SELECT SUM(a.Milliseconds + b.Milliseconds + g.GenreId) FROM Track a, Track b, Genre g",
            limit=1,
            timeout_s=0.5,
        )


@pytest.fixture
def sqlite_dir(tmp_path, monkeypatch):
    db = tmp_path / "shop.db"
    with sqlite3.connect(db) as conn:
        conn.executescript(
            """
            CREATE TABLE customer (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customer(id), total REAL);
            INSERT INTO customer VALUES (1, 'Ada'), (2, 'Bob');
            INSERT INTO orders VALUES (1, 1, 9.5), (2, 1, 3.0), (3, 2, 7.25);
            """
        )
    monkeypatch.setattr(get_settings(), "sqlite_allowed_dir", str(tmp_path))
    return tmp_path


def _sqlite(database: str):
    return build_connector(ConnectionParams("sqlite", "", 0, database, "", ""))


async def test_sqlite_end_to_end(sqlite_dir):
    c = _sqlite("shop.db")
    assert (await c.test()).ok
    snap = await c.introspect()
    assert [t.name for t in snap.tables] == ["customer", "orders"]
    assert [(r.from_table, r.from_column, r.to_table, r.to_column) for r in snap.relations] == [
        ("orders", "customer_id", "customer", "id")
    ]
    r = await c.execute(
        "SELECT c.name, SUM(o.total) FROM orders o JOIN customer c ON c.id = o.customer_id GROUP BY 1 ORDER BY 1",
        limit=10,
    )
    assert r.rows == [["Ada", 12.5], ["Bob", 7.25]]
    with pytest.raises(ConnectorError, match=r"readonly|read-only"):
        await c.execute("DELETE FROM orders", limit=1)
    with pytest.raises(ConnectorError, match="one statement"):
        await c.execute("SELECT 1; SELECT 2", limit=1)
    slow = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT COUNT(*) FROM n"
    with pytest.raises(ConnectorError, match="time limit"):
        await c.execute(slow, limit=1, timeout_s=0.3)


def test_sqlite_paths_are_confined(sqlite_dir):
    assert resolve_sqlite_path("shop.db", str(sqlite_dir)) == (sqlite_dir / "shop.db").resolve()
    with pytest.raises(ConnectorError, match="must be inside"):
        resolve_sqlite_path("../outside.db", str(sqlite_dir))
    with pytest.raises(ConnectorError, match="does not exist"):
        resolve_sqlite_path("missing.db", str(sqlite_dir))
    with pytest.raises(ConnectorError, match="disabled"):
        resolve_sqlite_path("shop.db", "")
