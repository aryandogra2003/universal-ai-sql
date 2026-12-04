"""Maps a dialect name to its connector class."""

from app.connectors.base import BaseConnector, ConnectionParams, UnsupportedDialectError
from app.connectors.mysql import MySQLConnector
from app.connectors.postgres import PostgresConnector
from app.connectors.sqlite import SQLiteConnector
from app.core.config import get_settings

CONNECTORS: dict[str, type[BaseConnector]] = {
    PostgresConnector.dialect: PostgresConnector,
    MySQLConnector.dialect: MySQLConnector,
    SQLiteConnector.dialect: SQLiteConnector,
}


def supported_dialects() -> list[str]:
    """Dialects usable on this server (SQLite only when an allowed directory is configured)."""
    enabled = set(CONNECTORS)
    if not get_settings().sqlite_allowed_dir:
        enabled.discard(SQLiteConnector.dialect)
    return sorted(enabled)


def build_connector(params: ConnectionParams) -> BaseConnector:
    cls = CONNECTORS.get(params.dialect)
    if cls is None or params.dialect not in supported_dialects():
        raise UnsupportedDialectError(
            f"Dialect '{params.dialect}' is not available on this server "
            f"(available: {', '.join(supported_dialects())})"
        )
    settings = get_settings()
    return cls(
        params,
        connect_timeout_s=settings.customer_db_connect_timeout_s,
        statement_timeout_s=settings.customer_db_statement_timeout_s,
    )
