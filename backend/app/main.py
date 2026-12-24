"""FastAPI application entry point for NALAM THEDI (RG-QAUS)."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.analyser import analyser_router, validation_router
from app.api.audit import router as audit_router
from app.api.decision import router as decision_router
from app.api.features import router as features_router
from app.api.images import router as images_router
from app.api.predictions import router as predictions_router
from app.api.reports import router as reports_router
from app.api.samples import router as samples_router
from app.api.vision import router as vision_router
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.database.connection import init_db
from app.schemas.health import LivenessResponse

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize local directories and SQLite database schema on startup."""
    settings.ensure_data_directories()
    init_db()
    logger.info(
        "%s v%s started in %s mode (offline-first)",
        settings.app_name,
        settings.app_version,
        settings.app_env,
    )
    yield
    logger.info("%s shutting down.", settings.app_name)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Offline-first healthcare research prototype for Reference-Guided "
            "Quality-Adaptive Urinalysis (RG-QAUS). Phase 1 provides the API, "
            "SQLite database, and diagnostic foundation only."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(application)

    @application.get("/", tags=["Root"])
    def root() -> dict:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "phase": "foundation",
            "docs_url": "/docs",
            "health_url": f"{settings.api_v1_prefix}/health",
        }

    @application.get("/health", response_model=LivenessResponse, tags=["Root"])
    def liveness() -> LivenessResponse:
        return LivenessResponse(
            status="ok",
            service=settings.app_name,
            version=settings.app_version,
            environment=settings.app_env,
        )

    application.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    application.include_router(samples_router, prefix="/api")
    application.include_router(images_router, prefix="/api")
    application.include_router(vision_router, prefix="/api")
    application.include_router(features_router, prefix="/api")
    application.include_router(predictions_router, prefix="/api")
    application.include_router(analyser_router, prefix="/api")
    application.include_router(validation_router, prefix="/api")
    application.include_router(decision_router, prefix="/api")
    application.include_router(reports_router, prefix="/api")
    application.include_router(audit_router, prefix="/api")
    return application


app = create_app()
