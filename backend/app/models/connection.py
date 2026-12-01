"""
A saved connection to a CUSTOMER database (filled in by Module 3).

The table is created now (Module 1) so the schema is complete; the API, the
connector layer and the password encryption are yours to build in Module 3.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey


class Connection(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "connections"
    # Names only need to be unique WITHIN a workspace: two teams can both have "prod".
    __table_args__ = (UniqueConstraint("workspace_id", "name"),)

    # CASCADE: a workspace's connections die with it.
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    # SET NULL: if the user who added it is deleted, the connection stays (it belongs
    # to the team), we just forget who created it. Hence `| None`.
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    name: Mapped[str] = mapped_column(String(100))
    dialect: Mapped[str] = mapped_column(String(20))  # "postgres" | "mysql" | "sqlite"
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int]
    database: Mapped[str] = mapped_column(String(255))
    username: Mapped[str] = mapped_column(String(255))
    # Module 3: store the customer's DB password ENCRYPTED (Fernet), never plaintext.
    # Text because the encrypted token is longer than the password.
    password_encrypted: Mapped[str] = mapped_column(Text)

    # Set by Module 4 after a successful schema sync; null = never synced.
    schema_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
