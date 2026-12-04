"""Answer a question for an API caller: build the pipeline context, run it, persist history and audit."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.indexer import has_embeddings, pgvector_search
from app.ai.pipeline import AuditEvent, EventSink, PipelineConfig, QueryContext, QueryPipeline
from app.ai.retriever import SchemaRetriever
from app.ai.schema_context import load_snapshot
from app.connectors import ConnectionManager
from app.core.config import Settings
from app.core.logging import request_id_var
from app.core.metrics import QUERIES, QUERY_LATENCY
from app.llm import EmbeddingProvider, LLMProvider
from app.models import AuditLog, Connection, QueryHistory, User
from app.services.chats import load_turns, resolve_chat
from app.services.connections import get_connector

logger = logging.getLogger(__name__)


def pipeline_config(settings: Settings) -> PipelineConfig:
    return PipelineConfig(
        mode=settings.query_mode,
        max_retries=settings.query_max_retries,
        agent_max_steps=settings.agent_max_steps,
        max_rows=settings.customer_db_max_rows,
        send_rows_to_llm=settings.send_rows_to_llm,
        llm_rows_sample=settings.llm_rows_sample,
    )


async def answer_question(
    *,
    db: AsyncSession,
    user: User,
    conn: Connection,
    question: str,
    llm: LLMProvider | None,
    embedder: EmbeddingProvider | None,
    manager: ConnectionManager,
    settings: Settings,
    emit: EventSink,
    chat_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    if llm is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "No language model is configured (set GROQ_API_KEY, OPENROUTER_API_KEY or enable Ollama)",
        )
    snapshot = await load_snapshot(db, conn.id)
    if not snapshot.tables:
        raise HTTPException(status.HTTP_409_CONFLICT, "This connection's schema hasn't been synced yet")

    chat = await resolve_chat(db, user=user, conn=conn, chat_id=chat_id, question=question)
    turns = await load_turns(db, chat.id, settings.chat_context_turns) if chat_id else []

    connector = await get_connector(manager, conn)
    vector_search = None
    if embedder is not None and await has_embeddings(db, conn.id):
        vector_search = pgvector_search(db, conn.id, embedder)
    retriever = SchemaRetriever(
        snapshot,
        top_k=settings.retrieval_top_k,
        full_schema_max_tables=settings.full_schema_max_tables,
        vector_search=vector_search,
    )

    audit_rows: list[AuditLog] = []
    request_id = request_id_var.get()

    async def audit(event: AuditEvent) -> None:
        audit_rows.append(
            AuditLog(
                workspace_id=conn.workspace_id,
                connection_id=conn.id,
                user_id=user.id,
                connection_name=conn.name,
                user_email=user.email,
                question=question,
                sql=event.sql,
                decision=event.decision,
                reason=event.reason,
                row_count=event.row_count,
                duration_ms=event.duration_ms,
                request_id=None if request_id == "-" else request_id,
            )
        )

    started = time.perf_counter()
    pipeline = QueryPipeline(llm, pipeline_config(settings))
    try:
        result = await pipeline.run(
            QueryContext(question, conn.dialect, snapshot, connector, retriever, history=turns),
            emit=emit,
            audit=audit,
        )
    except Exception:
        # Unexpected bug: still record what happened and give the user a clean answer.
        logger.exception("Query pipeline crashed")
        result = {
            "question": question,
            "resolved_question": None,
            "status": "error",
            "sql": None,
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
            "summary": None,
            "chart": None,
            "clarification": None,
            "error": "Something went wrong while answering. Please try again.",
            "steps": [],
            "usage": {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        }
    QUERIES.labels(result["status"]).inc()
    QUERY_LATENCY.observe(time.perf_counter() - started)

    history = QueryHistory(
        id=uuid.uuid4(),
        workspace_id=conn.workspace_id,
        connection_id=conn.id,
        user_id=user.id,
        session_id=chat.id,
        question=question,
        status=result["status"],
        sql=result["sql"],
        error=result["error"],
        row_count=result["row_count"],
        prompt_tokens=result["usage"]["prompt_tokens"],
        completion_tokens=result["usage"]["completion_tokens"],
        latency_ms=int(result["usage"]["latency_ms"]),
    )
    result = {"id": str(history.id), "session_id": str(chat.id), **result}
    history.result = result
    chat.updated_at = func.now()  # most recently used chats sort first
    db.add(history)
    db.add_all(audit_rows)
    await db.commit()
    logger.info(
        "Question answered",
        extra={
            "status": result["status"],
            "latency_ms": result["usage"]["latency_ms"],
            "history_id": result["id"],
        },
    )
    return result
