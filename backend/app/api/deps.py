"""Request dependencies: authentication, workspace membership, and role checks.

Dependency chain used by workspace-scoped routes:

    get_current_user (401) -> get_membership (400/404) -> require_role(min) (403)

FastAPI caches dependencies per request, so all of them share one DB session.
"""

import uuid
from collections.abc import Awaitable, Callable

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import HTTPConnection

from app.connectors import ConnectionManager
from app.core.db import get_db
from app.core.security import decode_access_token
from app.models import ROLE_RANK, Role, User, WorkspaceMember

# auto_error=False so we return a consistent 401 instead of HTTPBearer's default 403.
_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if creds is None:
        raise unauthorized
    user_id = decode_access_token(creds.credentials)
    if user_id is None:
        raise unauthorized
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


async def get_membership(
    x_workspace_id: uuid.UUID | None = Header(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceMember:
    """The caller's membership in the workspace named by the X-Workspace-Id header."""
    if x_workspace_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Workspace-Id header is required")
    member = await db.get(WorkspaceMember, (x_workspace_id, user.id))
    if member is None:
        # 404 rather than 403: don't confirm to non-members that the workspace exists.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    return member


def get_connection_manager(conn: HTTPConnection) -> ConnectionManager:
    """The app-wide connector cache, created in create_app(). Works for HTTP and WebSocket."""
    return conn.app.state.connection_manager


def require_role(min_role: Role) -> Callable[..., Awaitable[WorkspaceMember]]:
    """Dependency factory: allow `min_role` and any higher role."""

    async def checker(member: WorkspaceMember = Depends(get_membership)) -> WorkspaceMember:
        if ROLE_RANK[member.role] < ROLE_RANK[min_role]:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Requires role '{min_role.value}' or higher (you are '{member.role.value}')",
            )
        return member

    return checker
