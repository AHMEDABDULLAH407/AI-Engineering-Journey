import os
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from app.config import APP_TITLE, APP_VERSION, Settings
from app.database import database_engine
from app.errors import register_error_handlers
from app.http import LocalHTTPMiddleware
from app.maintenance import cleanup_expired
from app.routers.docs import router as docs_router
from app.routers.health import router as health_router
from app.routers.taskflow import router as taskflow_router
from app.schemas.errors import APIError


def create_app(settings: Settings | None = None, *, database=None) -> FastAPI:
    engine = database
    lock = Lock()

    def engine_provider():
        nonlocal engine
        with lock:
            if engine is None:
                engine = database_engine(os.getenv("TASKFLOW_API_TARGET", "local"), "runtime")
            return engine

    def startup_cleanup():
        # Driver/configuration problems must not disable the independent health route.
        try:
            cleanup_expired(engine_provider())
        except (ValueError, ImportError):
            return

    @asynccontextmanager
    async def lifespan(app):
        await run_in_threadpool(startup_cleanup)
        try:
            yield
        finally:
            if engine is not None and database is None:
                await run_in_threadpool(engine.dispose)

    app = FastAPI(
        title=APP_TITLE,
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
        responses={
            400: {"model": APIError, "description": "Invalid Host"},
            500: {"model": APIError, "description": "Internal error"},
        },
    )
    app.state.engine_provider = engine_provider
    register_error_handlers(app)
    app.add_middleware(LocalHTTPMiddleware, settings=settings or Settings())
    app.include_router(health_router)
    app.include_router(docs_router)
    app.include_router(taskflow_router)
    return app
