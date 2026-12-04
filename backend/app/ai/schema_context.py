"""Load the stored catalog and render it as text for prompts and embeddings."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.connectors.base import ColumnInfo, RelationInfo, SchemaSnapshot, TableInfo
from app.models import SchemaRelation, SchemaTable


async def load_snapshot(db: AsyncSession, connection_id: uuid.UUID) -> SchemaSnapshot:
    tables = (
        await db.scalars(
            select(SchemaTable)
            .where(SchemaTable.connection_id == connection_id)
            .options(selectinload(SchemaTable.columns))
            .order_by(SchemaTable.schema_name, SchemaTable.name)
        )
    ).all()
    from_t, to_t = aliased(SchemaTable), aliased(SchemaTable)
    rows = await db.execute(
        select(SchemaRelation, from_t.schema_name, from_t.name, to_t.schema_name, to_t.name)
        .join(from_t, SchemaRelation.from_table_id == from_t.id)
        .join(to_t, SchemaRelation.to_table_id == to_t.id)
        .where(SchemaRelation.connection_id == connection_id)
    )
    return SchemaSnapshot(
        tables=[
            TableInfo(
                schema=t.schema_name,
                name=t.name,
                row_estimate=t.row_estimate,
                description=t.description,
                columns=[
                    ColumnInfo(
                        name=c.name,
                        data_type=c.data_type,
                        nullable=c.nullable,
                        is_primary_key=c.is_primary_key,
                        ordinal=c.ordinal,
                        description=c.description,
                    )
                    for c in t.columns
                ],
            )
            for t in tables
        ],
        relations=[
            RelationInfo(
                constraint_name=r.constraint_name,
                from_schema=fs,
                from_table=ft,
                from_column=r.from_column,
                to_schema=ts,
                to_table=tt,
                to_column=r.to_column,
                position=r.position,
            )
            for r, fs, ft, ts, tt in rows
        ],
    )


def qualified(schema: str, name: str, default_schemas: frozenset[str] = frozenset({"public", "main"})) -> str:
    return name if schema in default_schemas else f"{schema}.{name}"


def render_tables(snapshot: SchemaSnapshot, tables: list[TableInfo] | None = None) -> str:
    """Compact, DDL-like description of `tables` (default: all), including foreign keys."""
    selected = snapshot.tables if tables is None else tables
    keys = {(t.schema, t.name) for t in selected}
    fks: dict[tuple[str, str, str], RelationInfo] = {
        (r.from_schema, r.from_table, r.from_column): r for r in snapshot.relations
    }
    blocks = []
    for t in selected:
        header = f"TABLE {qualified(t.schema, t.name)}"
        if t.row_estimate is not None:
            header += f"  (~{t.row_estimate} rows)"
        if t.description:
            header += f"  -- {t.description}"
        lines = [header]
        for c in t.columns:
            parts = [f"  {c.name} {c.data_type}"]
            if c.is_primary_key:
                parts.append("PRIMARY KEY")
            if not c.nullable and not c.is_primary_key:
                parts.append("NOT NULL")
            fk = fks.get((t.schema, t.name, c.name))
            if fk:
                target = qualified(fk.to_schema, fk.to_table)
                note = "" if (fk.to_schema, fk.to_table) in keys else " (table not shown)"
                parts.append(f"REFERENCES {target}({fk.to_column}){note}")
            if c.description:
                parts.append(f"-- {c.description}")
            lines.append(" ".join(parts))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def table_card(snapshot: SchemaSnapshot, table: TableInfo) -> str:
    """Natural-language description of one table, used as the text to embed."""
    cols = ", ".join(
        f"{c.name} ({c.data_type}{', primary key' if c.is_primary_key else ''})" for c in table.columns
    )
    outgoing = [
        f"{r.from_column} references {qualified(r.to_schema, r.to_table)}.{r.to_column}"
        for r in snapshot.relations
        if (r.from_schema, r.from_table) == (table.schema, table.name)
    ]
    incoming = sorted(
        {
            qualified(r.from_schema, r.from_table)
            for r in snapshot.relations
            if (r.to_schema, r.to_table) == (table.schema, table.name)
        }
    )
    parts = [f"Table {qualified(table.schema, table.name)}."]
    if table.description:
        parts.append(table.description)
    parts.append(f"Columns: {cols}.")
    if outgoing:
        parts.append("Foreign keys: " + "; ".join(outgoing) + ".")
    if incoming:
        parts.append("Referenced by: " + ", ".join(incoming) + ".")
    return " ".join(parts)


def find_table(snapshot: SchemaSnapshot, ref: str) -> TableInfo | None:
    """Look up `name` or `schema.name`, case-insensitively."""
    ref = ref.strip().strip('"`').lower()
    schema, _, name = ref.rpartition(".")
    for t in snapshot.tables:
        if t.name.lower() == name and (not schema or t.schema.lower() == schema):
            return t
    return None
