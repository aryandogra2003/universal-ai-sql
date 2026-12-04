"""Append-only record of every SQL statement that reached the validator."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKey


class AuditLog(UUIDPrimaryKey, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_workspace_created", "workspace_id", "created_at"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    # SET NULL: audit entries outlive the connection and user they mention.
    connection_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("connections.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    connection_name: Mapped[str] = mapped_column(String(100))
    user_email: Mapped[str | None] = mapped_column(String(320))

    question: Mapped[str] = mapped_column(Text)
    sql: Mapped[str] = mapped_column(Text)
    decision: Mapped[str] = mapped_column(String(20))  # executed | rejected | failed
    reason: Mapped[str | None] = mapped_column(Text)
    row_count: Mapped[int | None]
    duration_ms: Mapped[int | None]
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
