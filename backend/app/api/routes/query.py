"""Ask questions (REST and WebSocket streaming), query history, audit log, system status."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_connection_manager, get_current_user, require_role
from app.connectors import ConnectionManager, supported_dialects
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.security import decode_access_token
from app.models import AuditLog, QueryHistory, Role, User, WorkspaceMember
from app.schemas.query import (
    AuditEntryOut,
    GuardrailsOut,
    HistoryItemOut,
    QueryIn,
    QueryResultOut,
    SystemStatusOut,
)
from app.services.connections import get_connection_or_404
from app.services.query_service import answer_question

logger = logging.getLogger(__name__)
router = APIRouter(tags=["query"])


@router.post("/api/query", response_model=QueryResultOut)
async def ask(
    body: QueryIn,
    request: Request,
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    manager: ConnectionManager = Depends(get_connection_manager),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    request.app.state.query_limiter.check(f"user:{user.id}")
    conn = await get_connection_or_404(db, member, body.connection_id)

    async def ignore(_: dict[str, Any]) -> None:
        return None

    return await answer_question(
        db=db,
        user=user,
        conn=conn,
        question=body.question.strip(),
        llm=request.app.state.llm,
        embedder=request.app.state.embedder,
        manager=manager,
        settings=settings,
        emit=ignore,
        chat_id=body.session_id,
    )


@router.websocket("/api/query/stream")
async def ask_stream(
    websocket: WebSocket,
    token: str = Query(default=""),
    workspace_id: str = Query(default=""),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Protocol: client sends one {"connection_id", "question", "session_id"?}; server streams step/sql events,
    then a final {"type": "result"} or {"type": "error"} and closes. Browsers can't set headers
    on WebSockets, so the token and workspace come in the query string."""
    await websocket.accept()
    app = websocket.app
    settings = get_settings()

    async def fail(message: str, code: int = 1008) -> None:
        await websocket.send_json({"type": "error", "error": message})
        await websocket.close(code=code)

    user_id = decode_access_token(token)
    user = await db.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        await fail("Not authenticated")
        return
    try:
        member = await db.get(WorkspaceMember, (uuid.UUID(workspace_id), user.id))
    except ValueError:
        member = None
    if member is None:
        await fail("Workspace not found")
        return

    try:
        raw = await asyncio.wait_for(websocket.receive_json(), timeout=30)
        body = QueryIn.model_validate(raw)
    except (TimeoutError, ValidationError, ValueError, KeyError):
        await fail('Expected {"connection_id": ..., "question": ...}')
        return
    except WebSocketDisconnect:
        return

    try:
        app.state.query_limiter.check(f"user:{user.id}")
        conn = await get_connection_or_404(db, member, body.connection_id)
    except HTTPException as exc:
        await fail(str(exc.detail))
        return

    connected = True

    async def emit(event: dict[str, Any]) -> None:
        nonlocal connected
        if not connected:
            return
        try:
            await websocket.send_json(event)
        except (WebSocketDisconnect, RuntimeError):
            connected = False  # keep going: the answer is still saved to history

    try:
        result = await answer_question(
            db=db,
            user=user,
            conn=conn,
            question=body.question.strip(),
            llm=app.state.llm,
            embedder=app.state.embedder,
            manager=get_connection_manager(websocket),
            settings=settings,
            emit=emit,
            chat_id=body.session_id,
        )
    except HTTPException as exc:
        if connected:
            await fail(str(exc.detail))
        return
    if connected:
        await emit(
            {"type": "result", "result": QueryResultOut.model_validate(result).model_dump(mode="json")}
        )
        if connected:
            await websocket.close(code=1000)


@router.get("/api/history", response_model=list[HistoryItemOut])
async def list_history(
    connection_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    db: AsyncSession = Depends(get_db),
) -> list[QueryHistory]:
    stmt = (
        select(QueryHistory)
        .where(QueryHistory.workspace_id == member.workspace_id)
        .order_by(QueryHistory.created_at.desc())
        .limit(limit)
    )
    if connection_id:
        stmt = stmt.where(QueryHistory.connection_id == connection_id)
    return list(await db.scalars(stmt))


@router.get("/api/history/{history_id}", response_model=QueryResultOut)
async def get_history_item(
    history_id: uuid.UUID,
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    item = await db.get(QueryHistory, history_id)
    if item is None or item.workspace_id != member.workspace_id or item.result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "History item not found")
    return item.result


@router.get("/api/audit", response_model=list[AuditEntryOut])
async def list_audit(
    connection_id: uuid.UUID | None = None,
    decision: str | None = Query(default=None, pattern="^(executed|rejected|failed)$"),
    limit: int = Query(default=100, ge=1, le=500),
    member: WorkspaceMember = Depends(require_role(Role.admin)),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.workspace_id == member.workspace_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    )
    if connection_id:
        stmt = stmt.where(AuditLog.connection_id == connection_id)
    if decision:
        stmt = stmt.where(AuditLog.decision == decision)
    return list(await db.scalars(stmt))


@router.get("/api/system/status", response_model=SystemStatusOut)
async def system_status(
    request: Request,
    _: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> SystemStatusOut:
    llm = request.app.state.llm
    providers = [p.name for p in getattr(llm, "providers", [llm])] if llm else []
    return SystemStatusOut(
        llm_configured=llm is not None,
        llm_providers=providers,
        embeddings_enabled=request.app.state.embedder is not None,
        query_mode=settings.query_mode,
        dialects=supported_dialects(),
        guardrails=GuardrailsOut(
            max_rows=settings.customer_db_max_rows,
            statement_timeout_s=settings.customer_db_statement_timeout_s,
            send_rows_to_llm=settings.send_rows_to_llm,
        ),
    )
