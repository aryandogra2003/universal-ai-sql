"""Introspect a customer database and store the result in the catalog tables."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.ai.indexer import has_embeddings, index_schema
from app.ai.schema_context import load_snapshot
from app.connectors import BaseConnector
from app.llm import EmbeddingProvider, LLMError
from app.models import Connection, SchemaColumn, SchemaRelation, SchemaTable
from app.schemas.schema_catalog import ColumnOut, RelationOut, SchemaOut, SyncResultOut, TableOut

logger = logging.getLogger(__name__)


async def sync_schema(db: AsyncSession, conn: Connection, connector: BaseConnector) -> SyncResultOut:
    """Replace the stored catalog with a fresh snapshot, in one transaction.

    Raises ConnectorError if the customer database can't be introspected; the
    previous catalog is then left untouched.
    """
    snapshot = await connector.introspect()
    fingerprint = snapshot.fingerprint()
    changed = conn.schema_hash != fingerprint

    await db.execute(delete(SchemaRelation).where(SchemaRelation.connection_id == conn.id))
    await db.execute(delete(SchemaTable).where(SchemaTable.connection_id == conn.id))

    table_ids: dict[tuple[str, str], uuid.UUID] = {}
    column_count = 0
    for t in snapshot.tables:
        table = SchemaTable(
            id=uuid.uuid4(),
            connection_id=conn.id,
            schema_name=t.schema,
            name=t.name,
            row_estimate=t.row_estimate,
            description=t.description,
            columns=[
                SchemaColumn(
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
        table_ids[(t.schema, t.name)] = table.id
        column_count += len(t.columns)
        db.add(table)

    relations = [
        SchemaRelation(
            connection_id=conn.id,
            constraint_name=r.constraint_name,
            from_table_id=table_ids[(r.from_schema, r.from_table)],
            from_column=r.from_column,
            to_table_id=table_ids[(r.to_schema, r.to_table)],
            to_column=r.to_column,
            position=r.position,
        )
        for r in snapshot.relations
    ]
    db.add_all(relations)

    conn.schema_synced_at = datetime.now(UTC)
    conn.schema_hash = fingerprint
    await db.commit()

    return SyncResultOut(
        tables=len(snapshot.tables),
        columns=column_count,
        relations=len(relations),
        changed=changed,
    )


async def refresh_embeddings(
    db: AsyncSession, conn: Connection, embedder: EmbeddingProvider | None, *, force: bool
) -> bool:
    """(Re)embed the catalog when it changed or has never been embedded. Failures are logged,
    not raised: retrieval falls back to lexical matching without embeddings."""
    if embedder is None:
        return False
    connection_id = conn.id  # read before rollback() can expire `conn`
    if not force and await has_embeddings(db, connection_id):
        return True
    try:
        snapshot = await load_snapshot(db, connection_id)
        count = await index_schema(db, connection_id, snapshot, embedder)
        await db.commit()
    except LLMError as exc:
        await db.rollback()
        logger.warning(
            "Schema embedding failed", extra={"connection_id": str(connection_id), "error": str(exc)}
        )
        return False
    logger.info("Schema embedded", extra={"connection_id": str(connection_id), "tables": count})
    return True


async def load_schema(db: AsyncSession, connection_id: uuid.UUID) -> SchemaOut:
    tables = (
        await db.scalars(
            select(SchemaTable)
            .where(SchemaTable.connection_id == connection_id)
            .options(selectinload(SchemaTable.columns))
            .order_by(SchemaTable.schema_name, SchemaTable.name)
        )
    ).all()

    from_t, to_t = aliased(SchemaTable), aliased(SchemaTable)
    relation_rows = await db.execute(
        select(SchemaRelation, from_t.schema_name, from_t.name, to_t.schema_name, to_t.name)
        .join(from_t, SchemaRelation.from_table_id == from_t.id)
        .join(to_t, SchemaRelation.to_table_id == to_t.id)
        .where(SchemaRelation.connection_id == connection_id)
        .order_by(from_t.name, SchemaRelation.constraint_name, SchemaRelation.position)
    )

    return SchemaOut(
        tables=[
            TableOut(
                name=t.name,
                schema_name=t.schema_name,
                row_estimate=t.row_estimate,
                description=t.description,
                columns=[
                    ColumnOut(
                        name=c.name,
                        type=c.data_type,
                        nullable=c.nullable,
                        is_primary_key=c.is_primary_key,
                        description=c.description,
                    )
                    for c in t.columns
                ],
            )
            for t in tables
        ],
        relations=[
            RelationOut(
                constraint_name=rel.constraint_name,
                from_schema=fs,
                from_table=ft,
                from_column=rel.from_column,
                to_schema=ts,
                to_table=tt,
                to_column=rel.to_column,
            )
            for rel, fs, ft, ts, tt in relation_rows
        ],
    )
