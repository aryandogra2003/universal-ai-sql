import uuid

from cryptography.fernet import InvalidToken
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors import BaseConnector, ConnectionManager, ConnectionParams, supported_dialects
from app.core.crypto import decrypt_secret
from app.models import Connection, WorkspaceMember
from app.schemas.connection import ConnectionCreate


def ensure_supported(dialect: str) -> None:
    if dialect not in supported_dialects():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Dialect '{dialect}' is not available on this server "
            f"(available: {', '.join(supported_dialects())})",
        )


def params_from_create(body: ConnectionCreate) -> ConnectionParams:
    return ConnectionParams(
        dialect=body.dialect,
        host=body.host.strip(),
        port=body.port,
        database=body.database.strip(),
        username=body.username.strip(),
        password=body.password,
        ssl_mode=body.ssl_mode,
    )


def params_from_model(conn: Connection) -> ConnectionParams:
    return ConnectionParams(
        dialect=conn.dialect,
        host=conn.host,
        port=conn.port,
        database=conn.database,
        username=conn.username,
        password=decrypt_secret(conn.password_encrypted),
        ssl_mode=conn.ssl_mode,
    )


async def get_connection_or_404(
    db: AsyncSession, member: WorkspaceMember, connection_id: uuid.UUID
) -> Connection:
    """Load a connection in the caller's workspace. Other workspaces' ids are a plain 404."""
    conn = await db.get(Connection, connection_id)
    if conn is None or conn.workspace_id != member.workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Connection not found")
    return conn


async def get_connector(manager: ConnectionManager, conn: Connection) -> BaseConnector:
    try:
        params = params_from_model(conn)
    except InvalidToken:
        # The ENCRYPTION_KEY changed since this connection was saved.
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Stored credentials can't be decrypted; re-create this connection",
        ) from None
    return await manager.get(conn.id, params)
