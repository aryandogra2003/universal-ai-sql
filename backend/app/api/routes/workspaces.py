"""
/api/workspaces: list/create workspaces and add members.

Listing and creating are per-USER (no X-Workspace-Id needed). Adding a member is
inside a workspace, so it uses the membership + role dependencies.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_role
from app.core.db import get_db
from app.models import ROLE_RANK, Role, User, Workspace, WorkspaceMember
from app.schemas.workspace import MemberAdd, MemberOut, WorkspaceCreate, WorkspaceOut

router = APIRouter(prefix="/api/workspaces", tags=["workspaces"])


@router.get("", response_model=list[WorkspaceOut])
async def list_workspaces(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[WorkspaceOut]:
    # A JOIN returning (Workspace, role) pairs: only workspaces this user belongs to.
    rows = await db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at)
    )
    return [WorkspaceOut(id=ws.id, name=ws.name, role=role) for ws, role in rows]


@router.post("", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    body: WorkspaceCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceOut:
    workspace = Workspace(name=body.name.strip())
    workspace.members.append(WorkspaceMember(user_id=user.id, role=Role.owner))
    db.add(workspace)
    await db.commit()
    return WorkspaceOut(id=workspace.id, name=workspace.name, role=Role.owner)


@router.post(
    "/{workspace_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED
)
async def add_member(
    workspace_id: uuid.UUID,
    body: MemberAdd,
    me: WorkspaceMember = Depends(require_role(Role.admin)),
    db: AsyncSession = Depends(get_db),
) -> MemberOut:
    # The role check ran against the X-Workspace-Id header; make sure it's the same
    # workspace as the one in the URL, or an admin of A could add people to B.
    if me.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Workspace-Id must match the URL")
    # Nobody can hand out more power than they have (an admin can't create owners).
    if ROLE_RANK[body.role] > ROLE_RANK[me.role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cannot grant a role higher than your own")

    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No user with that email")
    if await db.get(WorkspaceMember, (workspace_id, user.id)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "User is already a member")

    db.add(WorkspaceMember(workspace_id=workspace_id, user_id=user.id, role=body.role))
    await db.commit()
    return MemberOut(user_id=user.id, email=user.email, full_name=user.full_name, role=body.role)
