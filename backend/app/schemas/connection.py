import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Dialect = Literal["postgres", "mysql", "sqlite"]


class ConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    dialect: Dialect
    host: str = Field(default="", max_length=255)
    port: int = Field(default=0, ge=0, le=65535)
    database: str = Field(min_length=1, max_length=1024)  # SQLite: file path
    username: str = Field(default="", max_length=255)
    password: str = Field(default="", max_length=1024)

    @model_validator(mode="after")
    def _server_fields(self) -> "ConnectionCreate":
        if self.dialect == "sqlite":
            self.host, self.port, self.username, self.password = "", 0, "", ""
            return self
        missing = [f for f in ("host", "username") if not getattr(self, f).strip()]
        if self.port < 1:
            missing.append("port")
        if missing:
            raise ValueError(f"{', '.join(missing)} required for {self.dialect}")
        return self


class ConnectionOut(BaseModel):
    """Never includes the password, encrypted or not."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    dialect: str
    host: str
    port: int
    database: str
    username: str
    created_at: datetime
    schema_synced_at: datetime | None


class ConnectionTestOut(BaseModel):
    ok: bool
    message: str
    latency_ms: float
