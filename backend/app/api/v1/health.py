"""Health check and system foundation diagnostic endpoints."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.health import (
    DatabaseHealthResponse,
    DetailedHealthResponse,
    SystemOverviewResponse,
)
from app.services.system_service import (
    get_database_health,
    get_detailed_health,
    get_system_overview,
)

router = APIRouter(tags=["System Health"])


@router.get(
    "/health",
    response_model=DetailedHealthResponse,
    summary="Detailed API, storage, database, and model artifact health",
)
def health_check(response: Response) -> DetailedHealthResponse:
    result = get_detailed_health()
    if result.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@router.get(
    "/health/db",
    response_model=DatabaseHealthResponse,
    summary="SQLite database connectivity and schema check",
)
def database_health_check(response: Response) -> DatabaseHealthResponse:
    result = get_database_health()
    if not result.connected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@router.get(
    "/system/overview",
    response_model=SystemOverviewResponse,
    summary="Live dashboard overview with SQLite counts and ML stack status",
)
def system_overview(db: Session = Depends(get_db)) -> SystemOverviewResponse:
    return get_system_overview(db)
