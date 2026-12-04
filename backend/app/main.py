"""FastAPI application factory and ASGI entry point (`uvicorn app.main:app`)."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.routes import auth, chats, connections, health, query, workspaces
from app.connectors import ConnectionManager
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.rate_limit import RateLimiter
from app.llm import build_embedder, build_llm

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    llm = app.state.llm
    logger.info(
        "Starting",
        extra={
            "llm_providers": [p.name for p in getattr(llm, "providers", [llm])] if llm else [],
            "embeddings": app.state.embedder is not None,
        },
    )
    yield
    await app.state.connection_manager.close_all()
    if app.state.llm:
        await app.state.llm.aclose()
    if app.state.embedder:
        await app.state.embedder.aclose()
    await get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)

    app = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
        # Interactive docs only outside production.
        docs_url=None if settings.environment == "production" else "/docs",
        redoc_url=None,
        openapi_url=None if settings.environment == "production" else "/openapi.json",
    )
    app.state.connection_manager = ConnectionManager()
    app.state.llm = build_llm(settings)
    app.state.embedder = build_embedder(settings)
    app.state.query_limiter = RateLimiter(settings.rate_limit_query_per_min)
    app.state.login_limiter = RateLimiter(settings.rate_limit_login_per_min)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(RequestContextMiddleware)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(workspaces.router)
    app.include_router(connections.router)
    app.include_router(query.router)
    app.include_router(chats.router)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
