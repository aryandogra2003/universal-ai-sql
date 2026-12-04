"""A saved connection to a customer database."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey


class Connection(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "connections"
    # Names are unique per workspace, not globally.
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    # Connections belong to the workspace; deleting the creator keeps them.
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    name: Mapped[str] = mapped_column(String(100))
    dialect: Mapped[str] = mapped_column(String(20))
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int]
    database: Mapped[str] = mapped_column(String(1024))  # SQLite: file path
    username: Mapped[str] = mapped_column(String(255))
    password_encrypted: Mapped[str] = mapped_column(Text)  # Fernet token, see core/crypto.py
    ssl_mode: Mapped[str | None] = mapped_column(String(20))  # Postgres only

    schema_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # SHA-256 of the last synced schema structure; a different hash means drift.
    schema_hash: Mapped[str | None] = mapped_column(String(64))
