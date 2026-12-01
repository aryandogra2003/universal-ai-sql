"""
ORM base classes (Module 1).

SQLAlchemy 2.0 "declarative" style: a Python class = a table, and each
`Mapped[...] = mapped_column(...)` attribute = a column.
  Mapped[str]         -> NOT NULL column
  Mapped[str | None]  -> nullable column
The Python type picks a sensible SQL type; mapped_column(...) adds details
(length, default, index, foreign key...).

Every model inherits from `Base`. `Base.metadata` collects all tables, which is
what Alembic compares against the real DB to generate migrations.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Predictable names for constraints/indexes (e.g. "fk_connections_workspace_id_workspaces").
# Without this, Postgres invents names, and later migrations can't reliably drop them.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKey:
    """Mixin: a random UUID primary key.

    Why UUIDs instead of 1, 2, 3...? IDs appear in URLs and API responses.
    Sequential ids leak information (how many users you have) and are guessable
    (/connections/42 -> try 43). UUIDs can also be generated without asking the DB.
    """

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, sort_order=-100  # list id first in the table
    )


class Timestamps:
    """Mixin: created_at / updated_at, filled in by the DATABASE (server_default=now()).

    timezone=True -> Postgres `timestamptz`: stored in UTC, no "which timezone was this?" bugs.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=100
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), sort_order=101
    )
