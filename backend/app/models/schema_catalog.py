"""Discovered structure of a customer database (the "catalog").

Rebuilt on every schema sync. The AI layer reads from here instead of querying the
customer database's system catalogs on every question.
"""

import uuid

from sqlalchemy import BigInteger, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, UUIDPrimaryKey


class SchemaTable(UUIDPrimaryKey, Base):
    __tablename__ = "schema_tables"
    __table_args__ = (UniqueConstraint("connection_id", "schema_name", "name"),)

    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    schema_name: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    row_estimate: Mapped[int | None] = mapped_column(BigInteger)
    description: Mapped[str | None] = mapped_column(Text)

    columns: Mapped[list["SchemaColumn"]] = relationship(
        back_populates="table",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="SchemaColumn.ordinal",
    )


class SchemaColumn(UUIDPrimaryKey, Base):
    __tablename__ = "schema_columns"
    __table_args__ = (UniqueConstraint("table_id", "name"),)

    table_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("schema_tables.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    data_type: Mapped[str] = mapped_column(Text)
    nullable: Mapped[bool]
    is_primary_key: Mapped[bool]
    ordinal: Mapped[int]
    description: Mapped[str | None] = mapped_column(Text)

    table: Mapped[SchemaTable] = relationship(back_populates="columns")


class SchemaRelation(UUIDPrimaryKey, Base):
    """One column pair of a foreign key. Composite keys share `constraint_name`."""

    __tablename__ = "schema_relations"

    connection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), index=True
    )
    constraint_name: Mapped[str] = mapped_column(String(255))
    from_table_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schema_tables.id", ondelete="CASCADE"))
    from_column: Mapped[str] = mapped_column(String(255))
    to_table_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schema_tables.id", ondelete="CASCADE"))
    to_column: Mapped[str] = mapped_column(String(255))
    position: Mapped[int]

    from_table: Mapped[SchemaTable] = relationship(foreign_keys=[from_table_id])
    to_table: Mapped[SchemaTable] = relationship(foreign_keys=[to_table_id])
