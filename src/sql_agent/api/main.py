"""FastAPI app.

Owner: member 6

Run locally:   uvicorn sql_agent.api.main:app --reload --port 8000
Docker:        docker compose up -d api      (http://localhost:8000/docs, or /api/docs behind nginx)
Prometheus scrapes GET /metrics.

Settings (environment):
  APP_DB_URL          users, reports, schemas, approvals (default: SQLite data/app.db)
  JWT_SECRET          signs login tokens (required in docker compose)
  CORS_ORIGINS        comma-separated origins allowed to call the API from a browser
  RATE_LIMIT_ANALYZE  e.g. 30/minute per user, protects the Groq key
  RATE_LIMIT_AUTH     e.g. 10/minute per IP for login and register
  MAX_REQUEST_BYTES   larger request bodies get 413 (default 1 MB)
  API_AUTO_MIGRATE    run Alembic migrations at start-up (default true)
"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from sql_agent.api import auth_routes, history_routes, schema_routes, stats_routes
from sql_agent.api.db import Database
from sql_agent.api.routes import router
from sql_agent.api.security import limiter

MAX_REQUEST_BYTES = int(os.environ.get("MAX_REQUEST_BYTES", str(1024 * 1024)))


class BodySizeLimit:
    """413 for bodies over MAX_REQUEST_BYTES, by Content-Length or while streaming."""

    def __init__(self, app, max_bytes):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        length = headers.get(b"content-length")
        if length is not None and length.isdigit() and int(length) > self.max_bytes:
            return await self._too_large(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _TooLarge()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _TooLarge:
            await self._too_large(scope, receive, send)

    async def _too_large(self, scope, receive, send):
        response = JSONResponse({"detail": f"Request body is larger than {self.max_bytes} bytes."}, 413)
        await response(scope, receive, send)


class _TooLarge(Exception):
    pass


def create_app(db: Database | None = None) -> FastAPI:
    database = db or Database()

    @asynccontextmanager
    async def lifespan(app):
        if os.environ.get("API_AUTO_MIGRATE", "true").lower() != "false":
            database.migrate()
        yield

    app = FastAPI(
        title="Intelligent SQL Error Detection & Correction",
        version="2.0.0",
        description=(
            "Finds the error in a SQL query, explains it, proposes a fix and checks the fix "
            "read-only. Corrections are applied only after approval. Log in with "
            "POST /auth/login and send the token as `Authorization: Bearer <token>`."
        ),
        lifespan=lifespan,
    )
    app.state.db = database
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    origins = [o.strip() for o in os.environ.get(
        "CORS_ORIGINS", "http://localhost:3000,http://localhost").split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["Authorization", "Content-Type"])
    app.add_middleware(BodySizeLimit, max_bytes=MAX_REQUEST_BYTES)

    app.include_router(router)
    app.include_router(auth_routes.router)
    app.include_router(history_routes.router)
    app.include_router(schema_routes.router)
    app.include_router(stats_routes.router)

    try:
        from prometheus_client import make_asgi_app

        app.mount("/metrics", make_asgi_app())
    except ImportError:  # metrics are optional
        pass
    return app


app = create_app()
