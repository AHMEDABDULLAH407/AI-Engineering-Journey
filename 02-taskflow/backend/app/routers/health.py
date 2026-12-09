from fastapi import APIRouter

from app.config import APP_VERSION
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Report application liveness only."""
    return HealthResponse(status="ok", version=APP_VERSION)
