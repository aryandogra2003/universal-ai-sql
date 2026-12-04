import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

QueryStatus = Literal["success", "error", "rejected", "clarification"]


class QueryIn(BaseModel):
    connection_id: uuid.UUID
    question: str = Field(min_length=1, max_length=2000)


class StepOut(BaseModel):
    name: str
    status: str
    detail: str | None
    duration_ms: float | None


class ChartOut(BaseModel):
    type: Literal["bar", "line", "pie", "none"]
    x: str
    y: str


class UsageOut(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float


class QueryResultOut(BaseModel):
    id: uuid.UUID
    question: str
    status: QueryStatus
    sql: str | None
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool
    summary: str | None
    chart: ChartOut | None
    clarification: str | None
    error: str | None
    steps: list[StepOut]
    usage: UsageOut


class HistoryItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str
    status: QueryStatus
    sql: str | None
    created_at: datetime
    connection_id: uuid.UUID


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    connection_id: uuid.UUID | None
    connection_name: str
    user_email: str | None
    question: str
    sql: str
    decision: Literal["executed", "rejected", "failed"]
    reason: str | None
    row_count: int | None
    duration_ms: int | None
    request_id: str | None


class SystemStatusOut(BaseModel):
    llm_configured: bool
    llm_providers: list[str]
    embeddings_enabled: bool
    query_mode: Literal["pipeline", "agent"]
    dialects: list[str]
