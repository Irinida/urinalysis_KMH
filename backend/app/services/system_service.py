"""System health, storage readiness, and ML stack inspection service.

Strictly honest diagnostics: never reports mock models, mock predictions,
or unverified clinical accuracy.
"""

import importlib.metadata
import importlib.util
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT, get_settings
from app.database.connection import check_db_connection
from app.models.entities import AnalyserResult, ImageRecord, Sample, StripRecord, ValidationRecord
from app.models.foundation import AuditLog
from app.schemas.health import (
    AuditEntrySummary,
    DatabaseHealthResponse,
    DetailedHealthResponse,
    DirectoryStatus,
    ModelArtifactStatus,
    PackageStatus,
    SystemCounts,
    SystemOverviewResponse,
)

logger = logging.getLogger(__name__)

MODEL_EXTENSIONS = {".pt", ".onnx", ".json", ".ubj", ".pkl", ".joblib"}

ML_PACKAGES = [
    ("cv2", "opencv-python", "Image quality assessment & preprocessing"),
    ("ultralytics", "ultralytics", "YOLOv8 ten-pad detection"),
    ("xgboost", "xgboost", "Tabular colour-feature prediction"),
    ("numpy", "numpy", "Numerical array processing"),
    ("sklearn", "scikit-learn", "Validation metrics & calibration"),
    ("PIL", "pillow", "Image I/O and colour space support"),
]


def _relative_display(path: Path) -> str:
    try:
        return path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.name


def get_database_health() -> DatabaseHealthResponse:
    """Check SQLite connectivity without throwing unhandled exceptions."""
    now = datetime.now(timezone.utc)
    settings = get_settings()
    try:
        info = check_db_connection()
        return DatabaseHealthResponse(
            status="ok",
            connected=info["connected"],
            engine=info["engine"],
            database_path=info["database_path"],
            tables=info["tables"],
            table_count=info["table_count"],
            timestamp=now,
        )
    except Exception as exc:
        logger.warning("Database health check failed: %s", exc)
        return DatabaseHealthResponse(
            status="error",
            connected=False,
            engine="sqlite",
            database_path=settings.database_display_path,
            tables=[],
            table_count=0,
            timestamp=now,
            error=str(exc),
        )


def get_directory_statuses() -> List[DirectoryStatus]:
    """Verify local offline storage directories exist and are writable."""
    settings = get_settings()
    targets = [
        ("uploads", settings.resolved_upload_dir),
        ("models", settings.resolved_models_dir),
        ("exports", settings.resolved_exports_dir),
    ]
    statuses: List[DirectoryStatus] = []
    for name, directory in targets:
        exists = directory.exists() and directory.is_dir()
        writable = exists and os.access(directory, os.W_OK)
        statuses.append(
            DirectoryStatus(
                name=name,
                path=_relative_display(directory),
                exists=exists,
                writable=writable,
            )
        )
    return statuses


def get_model_artifact_status() -> ModelArtifactStatus:
    """Scan data/models/ for real trained model artifacts (no mock models)."""
    settings = get_settings()
    models_dir = settings.resolved_models_dir
    artifacts: List[str] = []
    if models_dir.exists() and models_dir.is_dir():
        artifacts = sorted(
            item.name
            for item in models_dir.iterdir()
            if item.is_file() and item.suffix.lower() in MODEL_EXTENSIONS
        )

    if artifacts:
        message = (
            f"{len(artifacts)} artifact(s) detected in data/models/. "
            "Inference modules are not yet enabled in the foundation phase."
        )
    else:
        message = "No trained model artifacts found. Predictions remain disabled until a real trained model is provided."

    return ModelArtifactStatus(
        models_directory=_relative_display(models_dir),
        artifact_count=len(artifacts),
        artifacts=artifacts,
        model_loaded=False,
        message=message,
    )


def get_ml_stack_status() -> List[PackageStatus]:
    """Inspect whether ML/CV packages are installed locally without importing heavy libraries."""
    results: List[PackageStatus] = []
    for module_name, dist_name, purpose in ML_PACKAGES:
        spec = importlib.util.find_spec(module_name)
        installed = spec is not None
        version = None
        if installed:
            try:
                version = importlib.metadata.version(dist_name)
            except importlib.metadata.PackageNotFoundError:
                version = "installed"
        results.append(
            PackageStatus(
                name=dist_name,
                purpose=purpose,
                installed=installed,
                version=version,
            )
        )
    return results


def get_detailed_health() -> DetailedHealthResponse:
    """Aggregate API, database, directory, and model artifact health."""
    settings = get_settings()
    db_health = get_database_health()
    directories = get_directory_statuses()
    ml_models = get_model_artifact_status()
    dirs_ok = all(d.exists and d.writable for d in directories)
    overall = "ok" if db_health.connected and dirs_ok else "degraded"

    return DetailedHealthResponse(
        status=overall,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        offline_mode=True,
        timestamp=datetime.now(timezone.utc),
        database=db_health,
        directories=directories,
        ml_models=ml_models,
    )


def get_system_overview(db: Session) -> SystemOverviewResponse:
    """Return live database counts, readiness diagnostics, and recent audit events."""
    settings = get_settings()
    db_health = get_database_health()
    directories = get_directory_statuses()
    ml_models = get_model_artifact_status()
    ml_stack = get_ml_stack_status()

    registered_samples = db.scalar(select(func.count()).select_from(Sample)) or 0
    reagent_strips = db.scalar(select(func.count()).select_from(StripRecord)) or 0
    audit_events = db.scalar(select(func.count()).select_from(AuditLog)) or 0

    samples_with_images = db.scalar(
        select(func.count(func.distinct(StripRecord.sample_id)))
        .select_from(ImageRecord)
        .join(StripRecord, ImageRecord.strip_id == StripRecord.strip_id)
    ) or 0

    completed_image_analyses = db.scalar(
        select(func.count())
        .select_from(ImageRecord)
        .where(ImageRecord.image_status.in_(("quality_pass", "quality_review")))
    ) or 0

    invalid_image_records = db.scalar(
        select(func.count())
        .select_from(ImageRecord)
        .where(ImageRecord.image_status.in_(("quality_review", "invalid")))
    ) or 0

    all_sample_ids = set(db.scalars(select(Sample.sample_id)).all())
    validated_sample_ids = set(
        db.scalars(select(func.distinct(ValidationRecord.sample_id))).all()
    )
    samples_with_ref_ids = set(
        db.scalars(select(func.distinct(AnalyserResult.sample_id))).all()
    )
    samples_with_img_ids = set(
        db.scalars(
            select(func.distinct(StripRecord.sample_id))
            .select_from(ImageRecord)
            .join(StripRecord, ImageRecord.strip_id == StripRecord.strip_id)
        ).all()
    )
    pending_analyser_comparisons = len(
        (samples_with_img_ids | samples_with_ref_ids) - validated_sample_ids
    )

    manual_review_ids = set(
        db.scalars(
            select(func.distinct(ValidationRecord.sample_id)).where(
                ValidationRecord.agreement_status.in_(("DISCREPANCY", "NOT_COMPARABLE", "PENDING_REVIEW"))
            )
        ).all()
    )
    decisions_dir = settings.resolved_exports_dir / "decisions"
    if decisions_dir.exists() and decisions_dir.is_dir():
        import json as _json

        for sid in all_sample_ids:
            dec_file = decisions_dir / sid / "latest.json"
            if dec_file.exists():
                try:
                    dec = _json.loads(dec_file.read_text(encoding="utf-8"))
                    if dec.get("decision_status") in ("MANUAL_VERIFICATION_REQUIRED", "RECAPTURE_REQUIRED"):
                        manual_review_ids.add(sid)
                except Exception:
                    pass
    manual_review_required = len(manual_review_ids)

    recent_rows = db.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(10)
    ).all()

    recent_audit = [
        AuditEntrySummary(
            id=row.id,
            action=row.action,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            actor=row.actor,
            details=row.details,
            created_at=row.created_at,
        )
        for row in recent_rows
    ]

    return SystemOverviewResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        phase="Phase 2 — Sample Management",
        disclaimer=(
            "Research prototype only. Not validated for clinical diagnosis or treatment decisions. "
            "No AI predictions are produced until a verified trained model is loaded."
        ),
        timestamp=datetime.now(timezone.utc),
        database=db_health,
        counts=SystemCounts(
            registered_samples=registered_samples,
            reagent_strips=reagent_strips,
            audit_events=audit_events,
            model_artifacts=ml_models.artifact_count,
            samples_with_images=samples_with_images,
            completed_image_analyses=completed_image_analyses,
            pending_analyser_comparisons=pending_analyser_comparisons,
            manual_review_required=manual_review_required,
            invalid_image_records=invalid_image_records,
        ),
        directories=directories,
        ml_models=ml_models,
        ml_stack=ml_stack,
        recent_audit_events=recent_audit,
    )
