"""A conversation: a sequence of questions about one connection, owned by one user.

Each turn is a QueryHistory row pointing back here. Earlier turns are given to the model
as context, so follow-ups like "now only for 2023" work.
"""

import uuid

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey


class ChatSession(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "chat_sessions"
    # Serves "my recent chats in this workspace" in index order.
    __table_args__ = (
        Index("ix_chat_sessions_user_workspace_updated", "user_id", "workspace_id", "updated_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    # Chats are private to the person who started them.
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
