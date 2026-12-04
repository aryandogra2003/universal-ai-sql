"""All models, imported here so Base.metadata (and Alembic autogenerate) sees every table."""

from app.models.audit_log import AuditLog
from app.models.base import Base
from app.models.connection import Connection
from app.models.query_history import QueryHistory
from app.models.schema_catalog import SchemaColumn, SchemaRelation, SchemaTable
from app.models.schema_embedding import EMBEDDING_DIM, SchemaEmbedding
from app.models.user import User
from app.models.workspace import ROLE_RANK, Role, Workspace, WorkspaceMember

__all__ = [
    "EMBEDDING_DIM",
    "ROLE_RANK",
    "AuditLog",
    "Base",
    "Connection",
    "QueryHistory",
    "Role",
    "SchemaColumn",
    "SchemaEmbedding",
    "SchemaRelation",
    "SchemaTable",
    "User",
    "Workspace",
    "WorkspaceMember",
]
