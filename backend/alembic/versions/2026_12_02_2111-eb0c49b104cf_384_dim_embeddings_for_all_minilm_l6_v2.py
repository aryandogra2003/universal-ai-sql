"""384-dim embeddings for all-MiniLM-L6-v2

Revision ID: eb0c49b104cf
Revises: 5db6f5d09f33
Create Date: 2026-12-02 21:11:40.270785

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'eb0c49b104cf'
down_revision: Union[str, Sequence[str], None] = '5db6f5d09f33'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _resize(dim: int) -> None:
    # Vectors from another model are meaningless at the new size: drop them. The next schema
    # sync re-embeds (sync re-indexes whenever a connection has no embeddings).
    op.execute("DELETE FROM schema_embeddings")
    op.drop_index("ix_schema_embeddings_embedding", table_name="schema_embeddings")
    op.execute(f"ALTER TABLE schema_embeddings ALTER COLUMN embedding TYPE vector({dim})")
    op.create_index(
        "ix_schema_embeddings_embedding",
        "schema_embeddings",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def upgrade() -> None:
    """all-MiniLM-L6-v2 produces 384-dim vectors (was 768 for nomic-embed-text)."""
    _resize(384)


def downgrade() -> None:
    _resize(768)
