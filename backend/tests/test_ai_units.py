"""Unit tests for the pure parts of the AI layer: parsing, retrieval, charts, serialization."""

import datetime as dt
import decimal
import uuid

import pytest

from app.ai.indexer import in_memory_search
from app.ai.llm_steps import heuristic_chart, valid_chart
from app.ai.parsing import extract_sql, parse_json_object
from app.ai.retriever import SchemaRetriever
from app.ai.schema_context import find_table, render_tables, table_card
from app.ai.serialize import to_jsonable
from app.connectors.base import ColumnInfo, RelationInfo, SchemaSnapshot, TableInfo
from tests.fakes import FakeEmbedder

# --- parsing -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "sql"),
    [
        ('{"sql": "SELECT 1", "explanation": "x"}', "SELECT 1"),
        ('```json\n{"sql": "SELECT 2"}\n```', "SELECT 2"),
        ('Sure! {"sql": "SELECT 3", "explanation": "y"} Hope that helps.', "SELECT 3"),
        ("```sql\nSELECT 4 FROM t\n```", "SELECT 4 FROM t"),
        ("The query is: WITH a AS (SELECT 1) SELECT * FROM a", "WITH a AS (SELECT 1) SELECT * FROM a"),
        ('{"sql": null, "explanation": "no data"}', None),
        ("I cannot answer that.", None),
    ],
)
def test_extract_sql(text, sql):
    assert extract_sql(text)[0] == sql


def test_parse_json_object_ignores_non_objects():
    assert parse_json_object("[1, 2]") is None
    assert parse_json_object('noise {"a": 1} noise') == {"a": 1}


# --- retrieval -----------------------------------------------------------------------


def _t(name: str, *cols: str) -> TableInfo:
    return TableInfo(
        "public", name, 10, None, [ColumnInfo(c, "integer", True, i == 0, i + 1) for i, c in enumerate(cols)]
    )


def _rel(a: str, col: str, b: str) -> RelationInfo:
    return RelationInfo(f"{a}_{col}_fkey", "public", a, col, "public", b, col, 1)


# A chain customer <- invoice <- invoice_line -> track -> album -> artist, plus noise tables.
BIG = SchemaSnapshot(
    tables=[
        _t("customer", "customer_id", "country"),
        _t("invoice", "invoice_id", "customer_id", "total"),
        _t("invoice_line", "invoice_line_id", "invoice_id", "track_id"),
        _t("track", "track_id", "album_id", "name"),
        _t("album", "album_id", "artist_id", "title"),
        _t("artist", "artist_id", "name"),
        *[_t(f"noise_{i}", f"noise_{i}_id", "value") for i in range(12)],
    ],
    relations=[
        _rel("invoice", "customer_id", "customer"),
        _rel("invoice_line", "invoice_id", "invoice"),
        _rel("invoice_line", "track_id", "track"),
        _rel("track", "album_id", "album"),
        _rel("album", "artist_id", "artist"),
    ],
)


async def test_small_schema_is_sent_whole():
    r = await SchemaRetriever(BIG, top_k=3, full_schema_max_tables=50).retrieve("anything")
    assert r.method == "full" and len(r.tables) == len(BIG.tables)


async def test_lexical_retrieval_adds_join_path_tables():
    r = await SchemaRetriever(BIG, top_k=3, full_schema_max_tables=5).retrieve(
        "Which customers bought tracks by each artist?"
    )
    names = [t.name for t in r.tables]
    assert r.method == "lexical"
    assert {"customer", "artist", "track"} <= set(names)
    # Intermediate join tables come from FK-path expansion, not from the question words.
    assert {"invoice", "invoice_line", "album"} <= set(names)
    assert not any(n.startswith("noise") for n in names)


async def test_vector_retrieval_and_fallback_on_failure():
    good = in_memory_search(BIG, FakeEmbedder())
    r = await SchemaRetriever(BIG, top_k=2, full_schema_max_tables=5, vector_search=good).retrieve(
        "artist name"
    )
    assert r.method == "vector" and "artist" in [t.name for t in r.tables]

    broken = in_memory_search(BIG, FakeEmbedder(fail=True))
    r = await SchemaRetriever(BIG, top_k=2, full_schema_max_tables=5, vector_search=broken).retrieve("artist")
    assert r.method == "lexical" and "artist" in [t.name for t in r.tables]


def test_render_and_cards_include_foreign_keys():
    text = render_tables(BIG, [find_table(BIG, "track")])
    assert "TABLE track" in text and "REFERENCES album(album_id) (table not shown)" in text
    card = table_card(BIG, find_table(BIG, "invoice"))
    assert "customer_id references customer.customer_id" in card and "Referenced by: invoice_line" in card
    assert find_table(BIG, "PUBLIC.Album").name == "album"
    assert find_table(BIG, "missing") is None


# --- charts --------------------------------------------------------------------------


def test_chart_validation():
    cols, rows = ["country", "n"], [["USA", 13], ["Canada", 8]]
    assert valid_chart({"type": "bar", "x": "country", "y": "n"}, cols, rows) == {
        "type": "bar",
        "x": "country",
        "y": "n",
    }
    assert valid_chart({"type": "bar", "x": "n", "y": "country"}, cols, rows) is None  # y not numeric
    assert valid_chart({"type": "bar", "x": "nope", "y": "n"}, cols, rows) is None
    many = [[str(i), i] for i in range(12)]
    assert valid_chart({"type": "pie", "x": "country", "y": "n"}, cols, many)["type"] == "bar"
    assert heuristic_chart(["month", "revenue"], [["2024-01", 1.5], ["2024-02", 2.0]])["type"] == "line"
    assert heuristic_chart(["a"], [[1], [2]]) is None


# --- serialization -------------------------------------------------------------------


def test_to_jsonable():
    assert to_jsonable(decimal.Decimal("12.00")) == 12
    assert to_jsonable(decimal.Decimal("0.99")) == 0.99
    assert to_jsonable(dt.datetime(2024, 1, 2, 3, 4, 5)) == "2024-01-02T03:04:05"
    assert to_jsonable(dt.date(2024, 1, 2)) == "2024-01-02"
    assert to_jsonable(uuid.UUID(int=1)) == "00000000-0000-0000-0000-000000000001"
    assert to_jsonable(b"\x00\x01").startswith("<2 bytes")
    assert to_jsonable(float("nan")) == "nan"
    assert to_jsonable([decimal.Decimal("1"), {"a": dt.time(1, 2)}]) == [1, {"a": "01:02:00"}]
