"""
FastAPI entry point.

- FastAPI = framework (maps URL + method -> Python function, dict -> JSON).
- uvicorn = server that receives HTTP and hands it to the app (over ASGI).
- create_app() = app factory: all setup in one place; tests can build a fresh
  app with different settings.
- Routes live in app/api/routes/*.py as APIRouters; include_router() plugs them in.

Run:   uv run uvicorn app.main:app --reload
Docs:  http://localhost:8000/docs
"""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, health, workspaces
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)

    app = FastAPI(title=settings.app_name)

    # CORS: lets the React frontend (another origin) call this API from the browser.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(workspaces.router)

    return app


# uvicorn looks for a variable called `app` in this module ("app.main:app").
app = create_app()
