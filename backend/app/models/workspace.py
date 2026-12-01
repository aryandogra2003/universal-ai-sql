"""
Workspaces and membership.

A workspace is a team: it owns connections and query history. Users join workspaces
through WorkspaceMember, which also stores their ROLE in that workspace.

    users  1 --- * workspace_members * --- 1  workspaces

This is a MANY-TO-MANY relationship (a user can be in many workspaces, a workspace
has many users) implemented with a "join table" that carries extra data (role).
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPrimaryKey


class Role(enum.StrEnum):
    # Ordered from most to least powerful; see ROLE_RANK.
    owner = "owner"
    admin = "admin"
    analyst = "analyst"
    viewer = "viewer"


# Higher number = more power. require_role(Role.analyst) allows analyst, admin, owner.
ROLE_RANK: dict[Role, int] = {Role.viewer: 0, Role.analyst: 1, Role.admin: 2, Role.owner: 3}


class Workspace(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "workspaces"

    name: Mapped[str] = mapped_column(String(100))

    members: Mapped[list["WorkspaceMember"]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"

    # COMPOSITE primary key (workspace_id, user_id): a user can be a member of a
    # given workspace at most once. No separate id needed.
    # ondelete="CASCADE": deleting a workspace (or user) deletes its membership rows
    # in the DATABASE, so no row ever points at something that no longer exists.
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    # index=True: "which workspaces is this user in?" is asked on every request.
    # The PK index starts with workspace_id, so it can't answer that quickly.
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    # native_enum=False: stored as VARCHAR + a CHECK constraint instead of a Postgres
    # ENUM type. Adding a role later is then a simple migration.
    role: Mapped[Role] = mapped_column(
        Enum(
            Role,
            name="role",
            native_enum=False,
            create_constraint=True,  # CHECK (role IN ('owner', 'admin', ...)) in the DB too
            length=20,
            validate_strings=True,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    workspace: Mapped[Workspace] = relationship(back_populates="members")
    user: Mapped["User"] = relationship(back_populates="memberships")  # noqa: F821
