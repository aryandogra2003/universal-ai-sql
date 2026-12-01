"""Import every model here so that importing `app.models` registers ALL tables on
Base.metadata. Alembic relies on this: a model that is never imported is invisible to
autogenerate, which would then try to DROP its table."""

from app.models.base import Base
from app.models.connection import Connection
from app.models.query_history import QueryHistory
from app.models.user import User
from app.models.workspace import ROLE_RANK, Role, Workspace, WorkspaceMember

__all__ = [
    "Base",
    "Connection",
    "QueryHistory",
    "ROLE_RANK",
    "Role",
    "User",
    "Workspace",
    "WorkspaceMember",
]
