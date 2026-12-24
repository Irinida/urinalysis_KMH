"""Transactional service layer for Sample Management (CRUD, ID generation, audit trail)."""

import logging
import secrets
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.entities import SAMPLE_STATUSES, Sample, StripRecord
from app.models.foundation import AuditLog
from app.schemas.sample import (
    AnalyserResultResponse,
    DeleteSampleResponse,
    ImageRecordResponse,
    ParameterResultResponse,
    QualityEventResponse,
    SampleAuditResponse,
    SampleCreateRequest,
    SampleDetailResponse,
    SampleListResponse,
    SampleSummaryResponse,
    SampleUpdateRequest,
    StripDetailResponse,
    StripSummaryResponse,
    ValidationRecordResponse,
)

logger = logging.getLogger(__name__)


def generate_next_sample_id(db: Session) -> str:
    """Generate a unique coded sample ID using UTC date and daily sequence (NT-YYYYMMDD-NNNN)."""
    today_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    prefix = f"NT-{today_str}-"

    existing_ids = db.scalars(
        select(Sample.sample_id).where(Sample.sample_id.like(f"{prefix}%"))
    ).all()

    max_seq = 0
    for sid in existing_ids:
        suffix = sid[len(prefix) :]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))

    next_seq = max_seq + 1
    candidate = f"{prefix}{next_seq:04d}"

    # Extra safeguard in case of unexpected non-numeric suffix collisions
    existing_set = set(existing_ids)
    while candidate in existing_set:
        next_seq += 1
        candidate = f"{prefix}{next_seq:04d}"

    return candidate


def _generate_strip_id(db: Session) -> str:
    today_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    for _ in range(10):
        candidate = f"STR-{today_str}-{secrets.token_hex(3).upper()}"
        exists = db.scalar(select(StripRecord.strip_id).where(StripRecord.strip_id == candidate))
        if not exists:
            return candidate
    raise AppError("Unable to generate a unique strip identifier.", status_code=500, code="ID_GENERATION_FAILED")


def _compute_sample_statuses(sample: Sample) -> dict:
    import json as _json
    from app.core.config import get_settings

    all_images = [img for strip in sample.strips for img in strip.images]
    stages = {img.capture_stage for img in all_images}
    if not stages:
        img_status = "none"
    elif "baseline" in stages and "reacted" in stages:
        img_status = "baseline_and_reacted"
    elif "reacted" in stages:
        img_status = "reacted_only"
    else:
        img_status = "baseline_only"

    img_states = {img.image_status for img in all_images}
    if "quality_review" in img_states or "invalid" in img_states:
        analysis_status = "quality_review"
    elif "quality_pass" in img_states:
        analysis_status = "quality_pass"
    else:
        analysis_status = "not_started"

    val_statuses = {v.agreement_status for v in sample.validation_records}
    if not val_statuses:
        comp_status = "not_run"
    elif "DISCREPANCY" in val_statuses:
        comp_status = "DISCREPANCY"
    elif "NOT_COMPARABLE" in val_statuses:
        comp_status = "NOT_COMPARABLE"
    elif "PENDING_REVIEW" in val_statuses:
        comp_status = "PENDING_REVIEW"
    elif "REFERENCE_MISSING" in val_statuses:
        comp_status = "REFERENCE_MISSING"
    elif "AI_RESULT_MISSING" in val_statuses:
        comp_status = "AI_RESULT_MISSING"
    else:
        comp_status = "AGREEMENT"

    final_review_status = "NOT_EVALUATED"
    dec_file = get_settings().resolved_exports_dir / "decisions" / sample.sample_id / "latest.json"
    if dec_file.exists():
        try:
            final_review_status = str(_json.loads(dec_file.read_text(encoding="utf-8")).get("decision_status", "NOT_EVALUATED"))
        except Exception:
            final_review_status = "NOT_EVALUATED"

    return {
        "image_acquisition_status": img_status,
        "analysis_status": analysis_status,
        "analyser_comparison_status": comp_status,
        "final_review_status": final_review_status,
    }


def _to_sample_summary(sample: Sample) -> SampleSummaryResponse:
    strips = [
        StripSummaryResponse(
            strip_id=strip.strip_id,
            sample_id=strip.sample_id,
            brand=strip.brand,
            strip_variant=strip.strip_variant,
            lot_number=strip.lot_number,
            expiry_date=strip.expiry_date,
            created_at=strip.created_at,
            image_count=len(strip.images),
            result_count=len(strip.parameter_results),
        )
        for strip in sample.strips
    ]
    derived = _compute_sample_statuses(sample)
    return SampleSummaryResponse(
        sample_id=sample.sample_id,
        created_at=sample.created_at,
        sample_status=sample.sample_status,
        research_notes=sample.research_notes,
        strips=strips,
        analyser_result_count=len(sample.analyser_results),
        validation_record_count=len(sample.validation_records),
        quality_event_count=len(sample.quality_events),
        **derived,
    )


def _to_sample_detail(sample: Sample, audit_rows: list[AuditLog]) -> SampleDetailResponse:
    strips = [
        StripDetailResponse(
            strip_id=strip.strip_id,
            sample_id=strip.sample_id,
            brand=strip.brand,
            strip_variant=strip.strip_variant,
            lot_number=strip.lot_number,
            expiry_date=strip.expiry_date,
            created_at=strip.created_at,
            images=[ImageRecordResponse.model_validate(img) for img in strip.images],
            parameter_results=[ParameterResultResponse.model_validate(res) for res in strip.parameter_results],
        )
        for strip in sample.strips
    ]
    return SampleDetailResponse(
        sample_id=sample.sample_id,
        created_at=sample.created_at,
        sample_status=sample.sample_status,
        research_notes=sample.research_notes,
        strips=strips,
        analyser_results=[AnalyserResultResponse.model_validate(ar) for ar in sample.analyser_results],
        validation_records=[ValidationRecordResponse.model_validate(vr) for vr in sample.validation_records],
        quality_events=[QualityEventResponse.model_validate(qe) for qe in sample.quality_events],
        audit_logs=[SampleAuditResponse.model_validate(log) for log in audit_rows],
    )


def _load_sample_with_relations(db: Session, sample_id: str) -> Optional[Sample]:
    stmt = (
        select(Sample)
        .where(Sample.sample_id == sample_id)
        .options(
            selectinload(Sample.strips).selectinload(StripRecord.images),
            selectinload(Sample.strips).selectinload(StripRecord.parameter_results),
            selectinload(Sample.analyser_results),
            selectinload(Sample.validation_records),
            selectinload(Sample.quality_events),
        )
    )
    return db.scalars(stmt).first()


def _get_sample_audit_logs(db: Session, sample_id: str) -> list[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.entity_type == "sample", AuditLog.entity_id == sample_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    return list(db.scalars(stmt).all())


def create_sample(db: Session, payload: SampleCreateRequest) -> SampleDetailResponse:
    """Atomically create a coded sample, its strip record, and audit trail entry."""
    sample_id = payload.sample_id or generate_next_sample_id(db)

    try:
        # Check for duplicate sample_id explicitly for a clear 409 response
        existing = db.scalar(select(Sample.sample_id).where(Sample.sample_id == sample_id))
        if existing:
            raise AppError(
                f"Sample '{sample_id}' already exists. Duplicate sample IDs are not permitted.",
                status_code=409,
                code="DUPLICATE_SAMPLE_ID",
            )

        strip_id = _generate_strip_id(db)

        sample = Sample(
            sample_id=sample_id,
            sample_status=payload.sample_status,
            research_notes=payload.research_notes,
        )
        strip = StripRecord(
            strip_id=strip_id,
            sample_id=sample_id,
            brand=payload.strip.brand,
            strip_variant=payload.strip.strip_variant,
            lot_number=payload.strip.lot_number,
            expiry_date=payload.strip.expiry_date,
        )
        audit = AuditLog(
            action="SAMPLE_REGISTERED",
            entity_type="sample",
            entity_id=sample_id,
            actor="local_user",
            details=(
                f"Registered coded sample {sample_id} with {strip.brand} {strip.strip_variant} "
                f"(lot {strip.lot_number}, exp {strip.expiry_date.isoformat()})."
            ),
        )

        db.add(sample)
        db.flush()
        db.add(strip)
        db.add(audit)
        db.commit()
    except AppError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        logger.warning("Integrity error while creating sample %s: %s", sample_id, exc)
        raise AppError(
            f"Duplicate or conflicting sample/strip record detected for '{sample_id}'.",
            status_code=409,
            code="DUPLICATE_RECORD",
        ) from exc
    except Exception:
        db.rollback()
        raise

    created = _load_sample_with_relations(db, sample_id)
    if created is None:
        raise AppError("Failed to retrieve newly registered sample.", status_code=500, code="SAMPLE_LOAD_FAILED")
    return _to_sample_detail(created, _get_sample_audit_logs(db, sample_id))


def list_samples(
    db: Session,
    *,
    search: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> SampleListResponse:
    """List coded samples with optional search by sample_id and status filter."""
    filters = []
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(Sample.sample_id.ilike(pattern))
    if status and status.strip():
        normalized_status = status.strip().lower()
        if normalized_status not in SAMPLE_STATUSES:
            raise AppError(
                f"Invalid status filter '{status}'. Allowed values: {', '.join(SAMPLE_STATUSES)}.",
                status_code=422,
                code="INVALID_STATUS_FILTER",
            )
        filters.append(Sample.sample_status == normalized_status)

    count_stmt = select(func.count()).select_from(Sample)
    data_stmt = (
        select(Sample)
        .options(
            selectinload(Sample.strips).selectinload(StripRecord.images),
            selectinload(Sample.strips).selectinload(StripRecord.parameter_results),
            selectinload(Sample.analyser_results),
            selectinload(Sample.validation_records),
            selectinload(Sample.quality_events),
        )
        .order_by(Sample.created_at.desc(), Sample.sample_id.desc())
        .limit(limit)
        .offset(offset)
    )

    for condition in filters:
        count_stmt = count_stmt.where(condition)
        data_stmt = data_stmt.where(condition)

    total = db.scalar(count_stmt) or 0
    rows = db.scalars(data_stmt).all()

    return SampleListResponse(
        items=[_to_sample_summary(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_sample_detail(db: Session, sample_id: str) -> SampleDetailResponse:
    """Retrieve a single sample with all linked records and audit history."""
    normalized_id = sample_id.strip().upper()
    sample = _load_sample_with_relations(db, normalized_id)
    if sample is None:
        raise AppError(
            f"Sample '{sample_id}' was not found.",
            status_code=404,
            code="SAMPLE_NOT_FOUND",
        )
    return _to_sample_detail(sample, _get_sample_audit_logs(db, normalized_id))


def update_sample(db: Session, sample_id: str, payload: SampleUpdateRequest) -> SampleDetailResponse:
    """Transactionally update sample metadata and/or its linked strip record."""
    normalized_id = sample_id.strip().upper()
    sample = _load_sample_with_relations(db, normalized_id)
    if sample is None:
        raise AppError(
            f"Sample '{sample_id}' was not found.",
            status_code=404,
            code="SAMPLE_NOT_FOUND",
        )

    changes: list[str] = []
    try:
        fields_set = payload.model_fields_set
        if "sample_status" in fields_set and payload.sample_status is not None:
            if payload.sample_status != sample.sample_status:
                changes.append(f"status {sample.sample_status} -> {payload.sample_status}")
                sample.sample_status = payload.sample_status

        if "research_notes" in fields_set:
            if payload.research_notes != sample.research_notes:
                changes.append("research_notes updated")
                sample.research_notes = payload.research_notes

        if payload.strip is not None:
            if not sample.strips:
                raise AppError(
                    f"Sample '{normalized_id}' has no associated strip record to update.",
                    status_code=400,
                    code="STRIP_NOT_FOUND",
                )
            target_strip = sample.strips[0]
            if payload.strip.strip_id:
                matched = next((s for s in sample.strips if s.strip_id == payload.strip.strip_id), None)
                if matched is None:
                    raise AppError(
                        f"Strip '{payload.strip.strip_id}' does not belong to sample '{normalized_id}'.",
                        status_code=404,
                        code="STRIP_NOT_FOUND",
                    )
                target_strip = matched

            strip_fields = payload.strip.model_fields_set
            for attr in ("brand", "strip_variant", "lot_number", "expiry_date"):
                if attr in strip_fields:
                    new_val = getattr(payload.strip, attr)
                    if new_val is not None and new_val != getattr(target_strip, attr):
                        changes.append(f"strip.{attr} updated")
                        setattr(target_strip, attr, new_val)

        if changes:
            audit = AuditLog(
                action="SAMPLE_UPDATED",
                entity_type="sample",
                entity_id=normalized_id,
                actor="local_user",
                details=f"Updated sample {normalized_id}: {', '.join(changes)}.",
            )
            db.add(audit)
        db.commit()
    except AppError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            "Update conflicts with an existing duplicate strip record.",
            status_code=409,
            code="DUPLICATE_RECORD",
        ) from exc
    except Exception:
        db.rollback()
        raise

    updated = _load_sample_with_relations(db, normalized_id)
    if updated is None:
        raise AppError("Failed to reload updated sample.", status_code=500, code="SAMPLE_LOAD_FAILED")
    return _to_sample_detail(updated, _get_sample_audit_logs(db, normalized_id))


def _remove_dir_safely(root: "Path", target: "Path") -> bool:
    import shutil

    resolved_root = root.resolve()
    resolved_target = target.resolve()
    if resolved_target == resolved_root or not resolved_target.is_relative_to(resolved_root):
        return False
    if resolved_target.exists() and resolved_target.is_dir():
        shutil.rmtree(resolved_target)
        return True
    return False


def delete_sample(db: Session, sample_id: str) -> DeleteSampleResponse:
    """Transactionally delete a sample, cascade DB records, and clean up linked local files.

    Retains append-only audit_logs entries and previously generated archival PDF reports
    under data/exports/reports/.
    """
    from app.core.config import get_settings

    normalized_id = sample_id.strip().upper()
    sample = _load_sample_with_relations(db, normalized_id)
    if sample is None:
        raise AppError(
            f"Sample '{sample_id}' was not found.",
            status_code=404,
            code="SAMPLE_NOT_FOUND",
        )

    image_ids = [img.image_id for strip in sample.strips for img in strip.images]

    try:
        db.delete(sample)
        db.add(
            AuditLog(
                action="SAMPLE_DELETED",
                entity_type="sample",
                entity_id=normalized_id,
                actor="local_user",
                details=(
                    f"Deleted sample {normalized_id}, associated cascaded DB records, "
                    f"and local upload/export artifacts ({len(image_ids)} image(s))."
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    settings = get_settings()
    _remove_dir_safely(settings.resolved_upload_dir, settings.resolved_upload_dir / normalized_id)
    exports_root = settings.resolved_exports_dir
    for img_id in image_ids:
        _remove_dir_safely(exports_root / "vision", exports_root / "vision" / img_id)
    for bucket in ("features", "predictions", "decisions"):
        _remove_dir_safely(exports_root / bucket, exports_root / bucket / normalized_id)

    return DeleteSampleResponse(
        deleted=True,
        sample_id=normalized_id,
        message=f"Sample '{normalized_id}' and its linked records were deleted.",
    )
