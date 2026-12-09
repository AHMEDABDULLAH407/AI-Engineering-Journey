from fastapi import FastAPI

from app.config import APP_TITLE, APP_VERSION, Settings
from app.errors import register_error_handlers
from app.http import LocalHTTPMiddleware
from app.routers.docs import router as docs_router
from app.routers.health import router as health_router
from app.schemas.errors import APIError


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(
        title=APP_TITLE,
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        responses={
            400: {"model": APIError, "description": "Invalid Host"},
            500: {"model": APIError, "description": "Internal error"},
        },
    )
    register_error_handlers(app)
    app.add_middleware(LocalHTTPMiddleware, settings=settings or Settings())
    app.include_router(health_router)
    app.include_router(docs_router)
    return app
