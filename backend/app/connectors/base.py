"""Dialect-agnostic interface for customer databases.

The rest of the app (API, schema sync, the AI pipeline) talks only to BaseConnector.
Each supported database implements it once (Adapter pattern), and the registry picks
the implementation by dialect (Strategy pattern).
"""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, ClassVar


class ConnectorError(Exception):
    """A customer-database failure with a message that is safe to show to the user."""


class UnsupportedDialectError(ConnectorError):
    pass


@dataclass(frozen=True)
class ConnectionParams:
    dialect: str
    host: str
    port: int
    database: str
    username: str
    password: str = field(repr=False)  # never printed in logs or tracebacks
    ssl_mode: str | None = None  # Postgres only: disable | prefer | require | verify-full

    def fingerprint(self) -> str:
        """Changes whenever any setting changes; used to invalidate cached connectors."""
        raw = json.dumps(asdict(self), sort_keys=True).encode()
        return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class TestResult:
    ok: bool
    message: str
    latency_ms: float


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    data_type: str
    nullable: bool
    is_primary_key: bool
    ordinal: int
    description: str | None = None


@dataclass(frozen=True)
class TableInfo:
    schema: str
    name: str
    row_estimate: int | None
    description: str | None
    columns: list[ColumnInfo]


@dataclass(frozen=True)
class RelationInfo:
    """One column pair of a foreign key (composite keys produce several, same constraint_name)."""

    constraint_name: str
    from_schema: str
    from_table: str
    from_column: str
    to_schema: str
    to_table: str
    to_column: str
    position: int


@dataclass(frozen=True)
class SchemaSnapshot:
    tables: list[TableInfo]
    relations: list[RelationInfo]

    def fingerprint(self) -> str:
        """Hash of the schema's STRUCTURE. Row estimates are excluded: they change with
        every insert and are not drift."""
        structure = {
            "tables": [
                {
                    "schema": t.schema,
                    "name": t.name,
                    "description": t.description,
                    "columns": [
                        [c.name, c.data_type, c.nullable, c.is_primary_key, c.description] for c in t.columns
                    ],
                }
                for t in sorted(self.tables, key=lambda t: (t.schema, t.name))
            ],
            "relations": sorted(
                [
                    r.constraint_name,
                    r.from_schema,
                    r.from_table,
                    r.from_column,
                    r.to_schema,
                    r.to_table,
                    r.to_column,
                    r.position,
                ]
                for r in self.relations
            ),
        }
        return hashlib.sha256(json.dumps(structure, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class QueryRows:
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool  # True when more rows existed than `limit`


class BaseConnector(ABC):
    dialect: ClassVar[str]

    def __init__(
        self, params: ConnectionParams, *, connect_timeout_s: float, statement_timeout_s: float
    ) -> None:
        self.params = params
        self.connect_timeout_s = connect_timeout_s
        self.statement_timeout_s = statement_timeout_s

    @abstractmethod
    async def test(self) -> TestResult:
        """Try to connect and run a trivial query. Never raises."""

    @abstractmethod
    async def introspect(self) -> SchemaSnapshot:
        """Tables, columns, keys and relations visible to this user."""

    @abstractmethod
    async def execute(self, sql: str, *, limit: int, timeout_s: float | None = None) -> QueryRows:
        """Run one read-only statement, returning at most `limit` rows."""

    @abstractmethod
    async def close(self) -> None:
        """Release pooled connections."""
