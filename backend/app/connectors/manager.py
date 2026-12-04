"""Caches one connector (and so one connection pool) per saved connection."""

import asyncio
import logging
import uuid

from app.connectors.base import BaseConnector, ConnectionParams
from app.connectors.registry import build_connector

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self._connectors: dict[uuid.UUID, tuple[str, BaseConnector]] = {}
        self._lock = asyncio.Lock()

    async def get(self, connection_id: uuid.UUID, params: ConnectionParams) -> BaseConnector:
        """Return the cached connector, rebuilding it if the connection's settings changed."""
        fingerprint = params.fingerprint()
        async with self._lock:
            cached = self._connectors.get(connection_id)
            if cached and cached[0] == fingerprint:
                return cached[1]
            if cached:
                await self._close(connection_id, cached[1])
            connector = build_connector(params)
            self._connectors[connection_id] = (fingerprint, connector)
            return connector

    async def evict(self, connection_id: uuid.UUID) -> None:
        async with self._lock:
            cached = self._connectors.pop(connection_id, None)
            if cached:
                await self._close(connection_id, cached[1])

    async def close_all(self) -> None:
        async with self._lock:
            items = list(self._connectors.items())
            self._connectors.clear()
        for connection_id, (_, connector) in items:
            await self._close(connection_id, connector)

    @staticmethod
    async def _close(connection_id: uuid.UUID, connector: BaseConnector) -> None:
        try:
            await connector.close()
        except Exception:
            logger.exception("Failed to close connector for connection %s", connection_id)
