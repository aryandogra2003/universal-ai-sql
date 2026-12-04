"""Chat sessions: list, open, rename and delete your own conversations."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_role
from app.core.db import get_db
from app.models import ChatSession, Role, User, WorkspaceMember
from app.schemas.query import ChatDetailOut, ChatOut, ChatUpdate
from app.services.chats import chat_messages, get_chat_or_404

router = APIRouter(prefix="/api/chats", tags=["chats"])


@router.get("", response_model=list[ChatOut])
async def list_chats(
    connection_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ChatSession]:
    stmt = (
        select(ChatSession)
        .where(ChatSession.user_id == user.id, ChatSession.workspace_id == member.workspace_id)
        .order_by(ChatSession.updated_at.desc())
        .limit(limit)
    )
    if connection_id:
        stmt = stmt.where(ChatSession.connection_id == connection_id)
    return list(await db.scalars(stmt))


@router.get("/{chat_id}", response_model=ChatDetailOut)
async def get_chat(
    chat_id: uuid.UUID,
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    chat = await get_chat_or_404(db, user, member.workspace_id, chat_id)
    return {**ChatOut.model_validate(chat).model_dump(), "messages": await chat_messages(db, chat.id)}


@router.patch("/{chat_id}", response_model=ChatOut)
async def rename_chat(
    chat_id: uuid.UUID,
    body: ChatUpdate,
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSession:
    chat = await get_chat_or_404(db, user, member.workspace_id, chat_id)
    chat.title = body.title.strip()
    await db.commit()
    await db.refresh(chat)
    return chat


@router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat(
    chat_id: uuid.UUID,
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Deletes the chat and its turns. Audit log entries are kept."""
    chat = await get_chat_or_404(db, user, member.workspace_id, chat_id)
    await db.delete(chat)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
