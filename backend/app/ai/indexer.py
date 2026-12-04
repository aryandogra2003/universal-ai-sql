"""Embed schema cards into pgvector, and search them."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.retriever import TableKey, VectorSearch
from app.ai.schema_context import table_card
from app.connectors.base import SchemaSnapshot
from app.llm import EmbeddingProvider
from app.models import SchemaEmbedding

logger = logging.getLogger(__name__)

_BATCH = 32


def _document(model: str, text: str) -> str:
    # nomic-embed-text is trained with task prefixes; other models get the raw text.
    return f"search_document: {text}" if "nomic" in model else text


def _query(model: str, text: str) -> str:
    return f"search_query: {text}" if "nomic" in model else text


async def index_schema(
    db: AsyncSession, connection_id: uuid.UUID, snapshot: SchemaSnapshot, embedder: EmbeddingProvider
) -> int:
    """Replace the connection's embeddings with fresh ones. Caller commits. Raises LLMError."""
    model = getattr(embedder, "model", embedder.name)
    cards = [(t, table_card(snapshot, t)) for t in snapshot.tables]
    vectors: list[list[float]] = []
    for i in range(0, len(cards), _BATCH):
        batch = cards[i : i + _BATCH]
        vectors += await embedder.embed([_document(model, text) for _, text in batch])

    await db.execute(delete(SchemaEmbedding).where(SchemaEmbedding.connection_id == connection_id))
    db.add_all(
        SchemaEmbedding(
            connection_id=connection_id,
            schema_name=t.schema,
            table_name=t.name,
            content=text,
            model=model,
            embedding=vector,
        )
        for (t, text), vector in zip(cards, vectors, strict=True)
    )
    return len(cards)


async def has_embeddings(db: AsyncSession, connection_id: uuid.UUID) -> bool:
    count = await db.scalar(
        select(func.count())
        .select_from(SchemaEmbedding)
        .where(SchemaEmbedding.connection_id == connection_id)
    )
    return bool(count)


def pgvector_search(db: AsyncSession, connection_id: uuid.UUID, embedder: EmbeddingProvider) -> VectorSearch:
    """A VectorSearch backed by the schema_embeddings table (cosine distance)."""
    model = getattr(embedder, "model", embedder.name)

    async def search(question: str, k: int) -> list[TableKey]:
        [vector] = await embedder.embed([_query(model, question)])
        rows = await db.execute(
            select(SchemaEmbedding.schema_name, SchemaEmbedding.table_name)
            .where(SchemaEmbedding.connection_id == connection_id)
            .order_by(SchemaEmbedding.embedding.cosine_distance(vector))
            .limit(k)
        )
        return [(s, t) for s, t in rows]

    return search


def in_memory_search(snapshot: SchemaSnapshot, embedder: EmbeddingProvider) -> VectorSearch:
    """A VectorSearch over embeddings computed on first use (for evaluation without a database)."""
    model = getattr(embedder, "model", embedder.name)
    cache: dict[TableKey, list[float]] = {}

    async def search(question: str, k: int) -> list[TableKey]:
        if not cache:
            keys = [(t.schema, t.name) for t in snapshot.tables]
            texts = [_document(model, table_card(snapshot, t)) for t in snapshot.tables]
            for i in range(0, len(texts), _BATCH):
                for key, vec in zip(
                    keys[i : i + _BATCH], await embedder.embed(texts[i : i + _BATCH]), strict=True
                ):
                    cache[key] = vec
        [q] = await embedder.embed([_query(model, question)])
        ranked = sorted(cache, key=lambda key: -_cosine(q, cache[key]))
        return ranked[:k]

    return search


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0
