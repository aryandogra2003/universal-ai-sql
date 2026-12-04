"""Chat sessions: find or start the conversation a question belongs to, and replay its turns."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm_steps import Turn
from app.models import ChatSession, Connection, QueryHistory, User

TITLE_MAX = 80


def title_from(question: str) -> str:
    """The first question, cut at a word boundary."""
    text = " ".join(question.split())
    if len(text) <= TITLE_MAX:
        return text
    cut = text[:TITLE_MAX].rsplit(" ", 1)[0]
    return f"{cut}…"


async def get_chat_or_404(
    db: AsyncSession, user: User, workspace_id: uuid.UUID, chat_id: uuid.UUID
) -> ChatSession:
    """Chats are private: another user's chat, even in the same workspace, is a plain 404."""
    chat = await db.get(ChatSession, chat_id)
    if chat is None or chat.user_id != user.id or chat.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chat not found")
    return chat


async def resolve_chat(
    db: AsyncSession, *, user: User, conn: Connection, chat_id: uuid.UUID | None, question: str
) -> ChatSession:
    if chat_id is None:
        chat = ChatSession(
            id=uuid.uuid4(),
            workspace_id=conn.workspace_id,
            connection_id=conn.id,
            user_id=user.id,
            title=title_from(question),
        )
        db.add(chat)
        return chat
    chat = await get_chat_or_404(db, user, conn.workspace_id, chat_id)
    if chat.connection_id != conn.id:
        # The conversation's SQL only makes sense against the schema it was written for.
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This chat is about a different connection; start a new chat"
        )
    return chat


async def load_turns(db: AsyncSession, chat_id: uuid.UUID, limit: int) -> list[Turn]:
    """The last `limit` turns, oldest first."""
    if limit <= 0:
        return []
    rows = await db.execute(
        select(
            QueryHistory.question,
            QueryHistory.status,
            QueryHistory.sql,
            QueryHistory.result["clarification"].astext,
        )
        .where(QueryHistory.session_id == chat_id)
        .order_by(QueryHistory.created_at.desc())
        .limit(limit)
    )
    return [Turn(question=q, status=s, sql=sql, clarification=c) for q, s, sql, c in reversed(rows.all())]


async def chat_messages(db: AsyncSession, chat_id: uuid.UUID) -> list[dict]:
    rows = await db.scalars(
        select(QueryHistory.result)
        .where(QueryHistory.session_id == chat_id, QueryHistory.result.is_not(None))
        .order_by(QueryHistory.created_at)
    )
    return list(rows)
