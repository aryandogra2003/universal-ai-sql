"""
Shared dependencies: who is calling, and what may they do? (Module 2)

DEPENDENCY INJECTION with `Depends`
  A route declares what it needs as parameters:
      async def list_connections(member: WorkspaceMember = Depends(require_role(Role.viewer)))
  FastAPI calls the dependency first (and ITS dependencies, recursively), then passes
  the result in. If a dependency raises HTTPException, the route never runs.
  The chain used by almost every route from Module 3 on:

      get_db ─┐
              ├─> get_current_user ──> get_membership ──> require_role(min)
      token ──┘        (401)          (X-Workspace-Id: 400/404)    (403)

  Within one request FastAPI caches each dependency, so get_db runs ONCE and every
  step above shares the same session.

401 vs 403
  401 Unauthorized = "I don't know who you are" (no/bad/expired token) -> log in again.
  403 Forbidden    = "I know who you are, and you may not do this"     -> wrong role.
"""

import uuid
from collections.abc import Awaitable, Callable

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import decode_access_token
from app.models import ROLE_RANK, Role, User, WorkspaceMember

# HTTPBearer reads "Authorization: Bearer <token>" and adds the "Authorize" button to /docs.
# auto_error=False: we raise our own 401 with a consistent message instead of its 403.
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
    # db.get(Model, pk): fetch by primary key (uses the session's cache first).
    user = await db.get(User, user_id)
    # A valid token for a deleted/deactivated user must not work.
    if user is None or not user.is_active:
        raise unauthorized
    return user


async def get_membership(
    x_workspace_id: uuid.UUID | None = Header(default=None),  # header "X-Workspace-Id"
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceMember:
    """The caller's membership in the workspace named by the X-Workspace-Id header."""
    if x_workspace_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Workspace-Id header is required")
    member = await db.get(WorkspaceMember, (x_workspace_id, user.id))
    if member is None:
        # 404, not 403: don't confirm to outsiders that a workspace id exists.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    return member


def require_role(min_role: Role) -> Callable[..., Awaitable[WorkspaceMember]]:
    """Dependency FACTORY: require_role(Role.admin) returns a new dependency that allows
    admin and anything ranked above it (owner). Usage:

        @router.post("/connections")
        async def create(member: WorkspaceMember = Depends(require_role(Role.analyst))): ...
    """

    async def checker(member: WorkspaceMember = Depends(get_membership)) -> WorkspaceMember:
        if ROLE_RANK[member.role] < ROLE_RANK[min_role]:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Requires role '{min_role.value}' or higher (you are '{member.role.value}')",
            )
        return member

    return checker
