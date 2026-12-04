"""SQL validation: parse, enforce read-only, check against the catalog, clamp LIMIT.

This is one layer of defense in depth. The connector also runs every statement in a
read-only transaction with a timeout, and production deployments should connect with a
read-only database role.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import OptimizeError, ParseError
from sqlglot.optimizer.qualify import qualify

from app.connectors.base import SchemaSnapshot

logger = logging.getLogger(__name__)

# Our dialect names -> sqlglot dialect names.
SQLGLOT_DIALECT = {"postgres": "postgres", "mysql": "mysql", "sqlite": "sqlite"}

# Node types that must never appear anywhere in the tree (including inside CTEs).
_FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = tuple(
    t
    for t in (
        getattr(exp, name, None)
        for name in (
            "Insert",
            "Update",
            "Delete",
            "Merge",
            "Create",
            "Drop",
            "Alter",
            "TruncateTable",
            "Command",
            "Copy",
            "Into",
            "Grant",
            "Revoke",
            "Set",
            "Transaction",
            "Commit",
            "Rollback",
            "Use",
            "Pragma",
            "Attach",
            "Detach",
            "LoadData",
            "Kill",
            "Analyze",
        )
    )
    if isinstance(t, type)
)

# Functions with side effects, file/network access, or the ability to run arbitrary SQL.
_FORBIDDEN_FUNCTIONS = {
    "pg_sleep",
    "pg_sleep_for",
    "pg_sleep_until",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "pg_stat_file",
    "pg_terminate_backend",
    "pg_cancel_backend",
    "pg_reload_conf",
    "pg_rotate_logfile",
    "pg_promote",
    "set_config",
    "lo_import",
    "lo_export",
    "lo_get",
    "lo_put",
    "lo_create",
    "lo_unlink",
    "query_to_xml",
    "query_to_xml_and_xmlschema",
    "table_to_xml",
    "cursor_to_xml",
    "database_to_xml",
    "schema_to_xml",
    "pg_advisory_lock",
    "pg_notify",
    "nextval",
    "setval",
    "txid_current",
    "pg_logical_emit_message",
    # MySQL
    "sleep",
    "benchmark",
    "load_file",
    "get_lock",
    "release_lock",
    "sys_exec",
    "sys_eval",
    # SQLite
    "load_extension",
    "randomblob",
    "zeroblob",
    "writefile",
    "readfile",
    "fts3_tokenizer",
}
_FORBIDDEN_PREFIXES = ("dblink", "pg_file", "pg_ls_", "lo_")

_SYSTEM_SCHEMAS = {"pg_catalog", "information_schema", "mysql", "performance_schema", "sys"}
_SYSTEM_TABLES = {"sqlite_master", "sqlite_schema", "sqlite_temp_master", "sqlite_sequence"}


class SQLRejected(Exception):
    """The SQL is unsafe or invalid. The message is safe to show and to feed back to the LLM."""


@dataclass(frozen=True)
class ValidatedSQL:
    sql: str  # normalized, LIMIT-clamped, in the target dialect
    tables: list[str]
    limit: int
    capped: bool  # True when the LIMIT is ours (added or lowered), so hitting it means truncation


def validate_sql(sql: str, *, dialect: str, catalog: SchemaSnapshot, max_rows: int) -> ValidatedSQL:
    read = SQLGLOT_DIALECT.get(dialect, dialect)
    statement = _parse_single(sql, read)

    if not isinstance(statement, exp.Query):
        raise SQLRejected("Only SELECT queries are allowed")
    for node in statement.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise SQLRejected(f"Statements of type {type(node).__name__.upper()} are not allowed")
    if isinstance(statement, exp.Select) and statement.args.get("locks"):
        raise SQLRejected("Row locking (FOR UPDATE/SHARE) is not allowed")

    _check_functions(statement)
    tables = _check_tables(statement, catalog)
    _check_columns(statement, catalog, read)

    limit, capped = _apply_limit(statement, max_rows)
    return ValidatedSQL(
        sql=statement.sql(dialect=read, pretty=True), tables=tables, limit=limit, capped=capped
    )


def _parse_single(sql: str, read: str) -> exp.Expression:
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise SQLRejected("Empty query")
    try:
        statements = [s for s in sqlglot.parse(cleaned, read=read) if s is not None]
    except ParseError as exc:
        err = exc.errors[0] if exc.errors else {}
        where = f" near '{err['highlight']}'" if err.get("highlight") else ""
        pos = f" (line {err['line']}, column {err['col']})" if err.get("line") else ""
        raise SQLRejected(f"Invalid SQL syntax{where}{pos}") from None
    if len(statements) != 1:
        raise SQLRejected("Exactly one statement is allowed")
    return statements[0]


def _check_functions(statement: exp.Expression) -> None:
    for func in statement.find_all(exp.Func):
        name = (func.name if isinstance(func, exp.Anonymous) else func.sql_name()).lower()
        if name in _FORBIDDEN_FUNCTIONS or name.startswith(_FORBIDDEN_PREFIXES):
            raise SQLRejected(f"Function {name}() is not allowed")


def _check_tables(statement: exp.Expression, catalog: SchemaSnapshot) -> list[str]:
    cte_names = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}
    by_name: dict[str, set[str]] = {}
    for t in catalog.tables:
        by_name.setdefault(t.name.lower(), set()).add(t.schema.lower())

    used: list[str] = []
    for table in statement.find_all(exp.Table):
        name, schema = table.name.lower(), table.db.lower()
        if not name or (not schema and name in cte_names):
            continue  # CTE reference or table-valued function
        if schema in _SYSTEM_SCHEMAS or name in _SYSTEM_TABLES:
            raise SQLRejected(f"System catalog '{table.sql()}' is not allowed")
        schemas = by_name.get(name)
        if not schemas or (schema and schema not in schemas):
            raise SQLRejected(f"Unknown table '{table.sql()}'")
        if name not in used:
            used.append(name)
    return used


def _check_columns(statement: exp.Expression, catalog: SchemaSnapshot, read: str) -> None:
    mapping: dict[str, dict[str, dict[str, str]]] = {}
    for t in catalog.tables:
        mapping.setdefault(t.schema, {})[t.name] = {c.name: c.data_type for c in t.columns}
    try:
        qualify(
            statement.copy(),
            schema=mapping,
            dialect=read,
            validate_qualify_columns=True,
            quote_identifiers=False,
        )
    except OptimizeError as exc:
        message = str(exc).split(". Line:")[0]
        if "could not be resolved" in message or "Unknown" in message or "Ambiguous" in message:
            raise SQLRejected(message) from None
        logger.info("Column validation skipped", extra={"reason": message})
    except Exception as exc:  # optimizer limitation on exotic SQL: the DB will still check
        logger.info("Column validation skipped", extra={"reason": repr(exc)})


def _apply_limit(statement: exp.Query, max_rows: int) -> tuple[int, bool]:
    limit_node = statement.args.get("limit")
    count = None
    if isinstance(limit_node, exp.Limit):
        count = limit_node.expression
    elif isinstance(limit_node, exp.Fetch):  # FETCH FIRST n ROWS ONLY
        count = limit_node.args.get("count")
    current: int | None = None
    if isinstance(count, exp.Literal) and not count.is_string:
        try:
            current = int(count.this)
        except ValueError:
            current = None
    effective = min(current, max_rows) if current is not None else max_rows
    capped = current != effective
    if capped:
        statement.limit(effective, copy=False)
    return effective, capped
