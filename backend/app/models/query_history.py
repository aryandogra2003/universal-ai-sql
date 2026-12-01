"""
One row per question asked (written by Module 8).

Some columns are copied out of `result` (status, sql, tokens...) so the history
list and later analytics can filter/sort on them with plain SQL. `result` keeps the
full QueryResult JSON so GET /api/history/{id} can return it exactly as it was.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKey


class QueryHistory(UUIDPrimaryKey, Base):
    __tablename__ = "query_history"
    # The history page asks: "latest N queries in this workspace" -> composite index
    # on (workspace_id, created_at) lets Postgres read them already in order.
    __table_args__ = (Index("ix_query_history_workspace_created", "workspace_id", "created_at"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))  # success | error | rejected | clarification
    sql: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    row_count: Mapped[int | None]
    prompt_tokens: Mapped[int | None]
    completion_tokens: Mapped[int | None]
    latency_ms: Mapped[int | None]
    # JSONB: binary JSON in Postgres; can be indexed and queried with ->, ->> operators.
    result: Mapped[dict | None] = mapped_column(JSONB)

    # History rows are never edited, so no updated_at.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
