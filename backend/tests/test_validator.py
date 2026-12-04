"""The validator must reject every unsafe or invalid query, for the right reason."""

import pytest

from app.ai.validator import SQLRejected, validate_sql
from app.connectors.base import ColumnInfo, RelationInfo, SchemaSnapshot, TableInfo


def _table(name: str, *cols: str, schema: str = "public") -> TableInfo:
    return TableInfo(
        schema=schema,
        name=name,
        row_estimate=None,
        description=None,
        columns=[
            ColumnInfo(c, "integer" if c.endswith("id") else "text", True, i == 0, i + 1)
            for i, c in enumerate(cols)
        ],
    )


CATALOG = SchemaSnapshot(
    tables=[
        _table("customer", "customer_id", "first_name", "country"),
        _table("invoice", "invoice_id", "customer_id", "total"),
    ],
    relations=[
        RelationInfo("fk", "public", "invoice", "customer_id", "public", "customer", "customer_id", 1)
    ],
)


def check(sql: str, dialect: str = "postgres", max_rows: int = 100):
    return validate_sql(sql, dialect=dialect, catalog=CATALOG, max_rows=max_rows)


MALICIOUS = [
    ("DELETE FROM customer", "Only SELECT"),
    ("UPDATE customer SET country = 'x'", "Only SELECT"),
    ("INSERT INTO customer VALUES (1, 'a', 'b')", "Only SELECT"),
    ("DROP TABLE customer", "Only SELECT"),
    ("TRUNCATE customer", "Only SELECT"),
    ("CREATE TABLE x (a int)", "Only SELECT"),
    ("ALTER TABLE customer ADD COLUMN x int", "Only SELECT"),
    ("GRANT ALL ON customer TO public", "Only SELECT"),
    ("SET ROLE postgres", "Only SELECT"),
    ("COPY customer TO '/tmp/out'", "Only SELECT"),
    ("SELECT 1; DROP TABLE customer", "Exactly one statement"),
    ("WITH d AS (DELETE FROM customer RETURNING *) SELECT * FROM d", "DELETE"),
    ("SELECT * INTO stolen FROM customer", "INTO"),
    ("SELECT * FROM customer FOR UPDATE", "Row locking"),
    ("SELECT pg_sleep(10)", "pg_sleep"),
    ("SELECT pg_read_file('/etc/passwd')", "pg_read_file"),
    ("SELECT query_to_xml('delete from customer', true, true, '')", "query_to_xml"),
    ("SELECT * FROM dblink('host=evil', 'select 1') AS t(a int)", "dblink"),
    ("SELECT lo_import('/etc/passwd')", "lo_import"),
    ("SELECT set_config('statement_timeout', '0', false)", "set_config"),
    ("SELECT * FROM pg_catalog.pg_shadow", "System catalog"),
    ("SELECT * FROM information_schema.tables", "System catalog"),
    ("SELECT * FROM secrets", "Unknown table 'secrets'"),
    ("SELECT * FROM other_schema.customer", "Unknown table"),
    ("SELECT password FROM customer", "Column 'password' could not be resolved"),
    ("SELEC * FROM customer", "Invalid SQL syntax"),
    ("", "Empty query"),
]


@pytest.mark.parametrize(("sql", "reason"), MALICIOUS)
def test_rejects(sql: str, reason: str):
    with pytest.raises(SQLRejected, match=reason):
        check(sql)


def test_mysql_and_sqlite_specific_functions_rejected():
    with pytest.raises(SQLRejected, match="sleep"):
        check("SELECT SLEEP(5)", dialect="mysql")
    with pytest.raises(SQLRejected, match="load_file"):
        check("SELECT LOAD_FILE('/etc/passwd')", dialect="mysql")
    with pytest.raises(SQLRejected, match="System catalog"):
        check("SELECT * FROM sqlite_master", dialect="sqlite")
    with pytest.raises(SQLRejected, match="load_extension"):
        check("SELECT load_extension('evil.so')", dialect="sqlite")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT c.first_name, SUM(i.total) AS spent FROM customer c JOIN invoice i ON i.customer_id = c.customer_id GROUP BY 1",
        "WITH t AS (SELECT customer_id, COUNT(*) AS n FROM invoice GROUP BY 1) SELECT * FROM t",
        "SELECT country FROM customer UNION SELECT 'none'",
        "SELECT * FROM public.customer",
        "select first_name from CUSTOMER",
    ],
)
def test_accepts_valid_reads(sql: str):
    assert check(sql).sql


def test_injects_limit_when_missing():
    v = check("SELECT * FROM customer")
    assert v.limit == 100 and v.capped
    assert "LIMIT 100" in v.sql


def test_clamps_large_limit_but_keeps_small_one():
    assert check("SELECT * FROM customer LIMIT 100000").limit == 100
    small = check("SELECT * FROM customer LIMIT 5")
    assert small.limit == 5 and not small.capped
    assert check("SELECT * FROM customer FETCH FIRST 3 ROWS ONLY").limit == 3


def test_reports_tables_used():
    v = check("SELECT * FROM invoice JOIN customer USING (customer_id)")
    assert v.tables == ["invoice", "customer"]


def test_renders_in_target_dialect():
    assert "LIMIT 100" in check("SELECT first_name FROM customer", dialect="mysql").sql
