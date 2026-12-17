"""FastAPI application factory. Routers stay thin; logic lives in service modules."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.cors import CORSMiddleware

from rw_engine import __version__
from rw_engine.api import admin_users, auth, events, jobs, media, reporters, setup, totp
from rw_engine.api.middleware import BodySizeLimitMiddleware, TokenAuthMiddleware
from rw_engine.auth.lockout import LockoutPolicy
from rw_engine.auth.passwords import PasswordHasher
from rw_engine.auth.sessions import SessionPolicy
from rw_engine.clock import Clock, system_clock
from rw_engine.config import Settings
from rw_engine.crypto import keys
from rw_engine.crypto.field import FieldCipher
from rw_engine.errors import ApiError, ErrorCode, error_body
from rw_engine.pipeline.audio import AudioStage
from rw_engine.pipeline.events import EventHub
from rw_engine.pipeline.faces import FaceStage
from rw_engine.pipeline.runner import JobRunner
from rw_engine.pipeline.stages import Pipeline
from rw_engine.reporters.registry import Registry
from rw_engine.storage import migrate
from rw_engine.storage.db import open_database

log = logging.getLogger(__name__)

#: Every router the app serves. Register new routers here: the RBAC test walks this list.
ROUTERS = (
    setup.router,
    auth.router,
    totp.router,
    admin_users.router,
    media.router,
    reporters.router,
    jobs.router,
    events.router,
)


class HealthResponse(BaseModel):
    status: str
    version: str


def create_app(
    settings: Settings, *, clock: Clock = system_clock, pipeline: Pipeline | None = None
) -> FastAPI:
    if settings.session_token is None:
        raise ValueError("RW_SESSION_TOKEN must be set")

    # Open the encrypted DB and bring its schema to head before serving anything. Key or DB
    # problems raise EngineError (DB_KEY_INVALID, DB_KEY_MISSING, KEYSTORE_UNAVAILABLE).
    db = open_database(settings)
    try:
        migrate.upgrade(db)
    except BaseException:
        db.dispose()
        raise

    cipher = FieldCipher.from_secret(keys.field_key_secret(settings))
    registry = Registry(db, cipher, settings)
    events_hub = EventHub()
    # The real face stage by default (E7.4); its models load on the first face job.
    pipeline = pipeline or Pipeline(
        analyze_video=FaceStage.from_settings(settings, registry), analyze_audio=AudioStage(settings)
    )
    runner = JobRunner(db, settings, events_hub, clock=clock, pipeline=pipeline)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # The runner works only while the app serves: start recovers the previous run's jobs.
        runner.start()
        try:
            yield
        finally:
            runner.stop()
            db.dispose()

    app = FastAPI(
        title="RW Anonimizator engine",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.db = db
    app.state.settings = settings
    app.state.password_hasher = PasswordHasher.from_settings(settings)
    # Field encryption (TOTP secrets, embeddings); key problems are EngineErrors like the DB key's.
    app.state.field_cipher = cipher
    app.state.registry = registry
    app.state.clock = clock
    app.state.session_policy = SessionPolicy.from_settings(settings)
    app.state.lockout_policy = LockoutPolicy.from_settings(settings)
    app.state.events = events_hub
    app.state.runner = runner

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(error_body(exc.code, exc.params), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Only field locations go back to the client; input values could contain user data.
        fields = [".".join(str(part) for part in err["loc"]) for err in exc.errors()]
        return JSONResponse(error_body(ErrorCode.REQUEST_INVALID, {"fields": fields}), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.REQUEST_INVALID
        return JSONResponse(error_body(code), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error", extra={"error_type": type(exc).__name__})
        return JSONResponse(error_body(ErrorCode.INTERNAL_ERROR), status_code=500)

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__)

    for router in ROUTERS:
        app.include_router(router)

    # Last added = outermost. CORS must be outermost so preflight requests (which carry no
    # Authorization header) are answered before the token check.
    app.add_middleware(TokenAuthMiddleware, token=settings.session_token.get_secret_value())
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        # Authorization carries the launch token; X-RW-Session the user's session token (E3.3).
        allow_headers=["Authorization", "Content-Type", "X-RW-Session"],
    )
    return app
