"""/api/connections: saved customer databases, connection tests, and schema sync."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_connection_manager, require_role
from app.connectors import ConnectionManager, ConnectorError, build_connector
from app.core.crypto import encrypt_secret
from app.core.db import get_db
from app.models import Connection, Role, WorkspaceMember
from app.schemas.connection import ConnectionCreate, ConnectionOut, ConnectionTestOut
from app.schemas.schema_catalog import SchemaOut, SyncResultOut
from app.services.connections import (
    ensure_supported,
    get_connection_or_404,
    get_connector,
    params_from_create,
)
from app.services.schema_sync import load_schema, refresh_embeddings, sync_schema

router = APIRouter(prefix="/api/connections", tags=["connections"])


@router.get("", response_model=list[ConnectionOut])
async def list_connections(
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    db: AsyncSession = Depends(get_db),
) -> list[Connection]:
    rows = await db.scalars(
        select(Connection).where(Connection.workspace_id == member.workspace_id).order_by(Connection.name)
    )
    return list(rows)


@router.post("", response_model=ConnectionOut, status_code=status.HTTP_201_CREATED)
async def create_connection(
    body: ConnectionCreate,
    member: WorkspaceMember = Depends(require_role(Role.analyst)),
    db: AsyncSession = Depends(get_db),
) -> Connection:
    params = params_from_create(body)
    ensure_supported(params.dialect)

    conn = Connection(
        workspace_id=member.workspace_id,
        created_by_id=member.user_id,
        name=body.name.strip(),
        dialect=params.dialect,
        host=params.host,
        port=params.port,
        database=params.database,
        username=params.username,
        password_encrypted=encrypt_secret(params.password),
        ssl_mode=params.ssl_mode,
    )
    db.add(conn)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A connection named '{conn.name}' already exists"
        ) from None
    await db.refresh(conn)
    return conn


@router.post("/test", response_model=ConnectionTestOut)
async def test_connection(
    body: ConnectionCreate,
    _: WorkspaceMember = Depends(require_role(Role.analyst)),
) -> ConnectionTestOut:
    """Try unsaved connection details. Uses a throwaway connector, not the shared cache."""
    ensure_supported(body.dialect)
    connector = build_connector(params_from_create(body))
    try:
        result = await connector.test()
    finally:
        await connector.close()
    return ConnectionTestOut(ok=result.ok, message=result.message, latency_ms=result.latency_ms)


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connection(
    connection_id: uuid.UUID,
    member: WorkspaceMember = Depends(require_role(Role.admin)),
    db: AsyncSession = Depends(get_db),
    manager: ConnectionManager = Depends(get_connection_manager),
) -> Response:
    conn = await get_connection_or_404(db, member, connection_id)
    await db.delete(conn)
    await db.commit()
    await manager.evict(connection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{connection_id}/sync-schema", response_model=SyncResultOut)
async def sync_connection_schema(
    connection_id: uuid.UUID,
    request: Request,
    member: WorkspaceMember = Depends(require_role(Role.analyst)),
    db: AsyncSession = Depends(get_db),
    manager: ConnectionManager = Depends(get_connection_manager),
) -> SyncResultOut:
    conn = await get_connection_or_404(db, member, connection_id)
    connector = await get_connector(manager, conn)
    try:
        result = await sync_schema(db, conn, connector)
    except ConnectorError as exc:
        await db.rollback()
        # 502: the request was fine, the upstream (customer) database failed.
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
    result.indexed = await refresh_embeddings(db, conn, request.app.state.embedder, force=result.changed)
    return result


@router.get("/{connection_id}/schema", response_model=SchemaOut)
async def get_connection_schema(
    connection_id: uuid.UUID,
    member: WorkspaceMember = Depends(require_role(Role.viewer)),
    db: AsyncSession = Depends(get_db),
) -> SchemaOut:
    conn = await get_connection_or_404(db, member, connection_id)
    return await load_schema(db, conn.id)
