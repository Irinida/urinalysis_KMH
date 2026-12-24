"""Transactional service layer for Urine Strip Image Acquisition & Management."""

import json
import logging
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.entities import CAPTURE_STAGES, ImageRecord, Sample, StripRecord
from app.models.foundation import AuditLog
from app.schemas.image import (
    DeleteImageResponse,
    ImageDetailResponse,
    ImageMetadataSchema,
    SampleImagesResponse,
)
from app.services.image_storage_service import (
    remove_image_file_safely,
    resolve_within_upload_root,
    save_original_image_bytes,
    validate_and_extract_metadata,
    validate_safe_sample_id,
)

logger = logging.getLogger(__name__)


def _generate_image_id(db: Session) -> str:
    today_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    for _ in range(10):
        candidate = f"IMG-{today_tag}-{secrets.token_hex(3).upper()}"
        exists = db.scalar(select(ImageRecord.image_id).where(ImageRecord.image_id == candidate))
        if not exists:
            return candidate
    raise AppError("Unable to generate a unique image identifier.", status_code=500, code="ID_GENERATION_FAILED")


def _parse_metadata_json(raw: Optional[str]) -> ImageMetadataSchema:
    default = {
        "width": 0,
        "height": 0,
        "format": "UNKNOWN",
        "mime_type": "application/octet-stream",
        "file_size_bytes": 0,
        "sha256": "",
        "exif_available": False,
        "capture_timestamp_source": "upload_time",
    }
    if not raw:
        return ImageMetadataSchema(**default)
    try:
        loaded = json.loads(raw)
        if isinstance(loaded, dict):
            default.update(loaded)
    except (json.JSONDecodeError, TypeError):
        pass
    return ImageMetadataSchema(**default)


def _to_image_detail(record: ImageRecord, sample_id: str) -> ImageDetailResponse:
    metadata = _parse_metadata_json(record.image_metadata)
    return ImageDetailResponse(
        image_id=record.image_id,
        sample_id=sample_id,
        strip_id=record.strip_id,
        capture_stage=record.capture_stage,
        image_path=record.image_path,
        file_url=f"/api/images/{record.image_id}/file",
        capture_timestamp=record.capture_timestamp,
        image_status=record.image_status,
        metadata=metadata,
    )


def _advance_sample_status(sample: Sample, capture_stage: str) -> None:
    """Safely advance sample status without downgrading later workflow stages."""
    if capture_stage == "baseline" and sample.sample_status == "registered":
        sample.sample_status = "baseline_captured"
    elif capture_stage == "reacted" and sample.sample_status in ("registered", "baseline_captured"):
        sample.sample_status = "reacted_captured"


def upload_strip_image(
    db: Session,
    *,
    sample_id: str,
    strip_id: str,
    capture_stage: str,
    file_bytes: bytes,
    original_filename: Optional[str],
    declared_content_type: Optional[str],
    client_capture_timestamp: Optional[str] = None,
    client_device_info: Optional[str] = None,
    capture_source: Optional[str] = None,
) -> ImageDetailResponse:
    """Validate, store raw unmodified image bytes, and record IMAGE_RECORD transactionally."""
    safe_sample_id = validate_safe_sample_id(sample_id)
    cleaned_strip_id = strip_id.strip()
    cleaned_stage = capture_stage.strip().lower()

    if cleaned_stage not in CAPTURE_STAGES:
        raise AppError(
            f"Invalid capture_stage '{capture_stage}'. Allowed values: baseline, reacted.",
            status_code=422,
            code="INVALID_CAPTURE_STAGE",
        )

    sample = db.scalars(select(Sample).where(Sample.sample_id == safe_sample_id)).first()
    if sample is None:
        raise AppError(
            f"Sample '{sample_id}' was not found.",
            status_code=404,
            code="SAMPLE_NOT_FOUND",
        )

    strip = db.scalars(select(StripRecord).where(StripRecord.strip_id == cleaned_strip_id)).first()
    if strip is None:
        raise AppError(
            f"Strip record '{strip_id}' was not found.",
            status_code=404,
            code="STRIP_NOT_FOUND",
        )

    if strip.sample_id != safe_sample_id:
        raise AppError(
            f"Strip '{cleaned_strip_id}' does not belong to sample '{safe_sample_id}'.",
            status_code=400,
            code="STRIP_SAMPLE_MISMATCH",
        )

    # Validate format/size/header and extract metadata without altering original bytes
    metadata, capture_ts, extension, _mime_type = validate_and_extract_metadata(
        file_bytes=file_bytes,
        original_filename=original_filename,
        declared_content_type=declared_content_type,
        client_capture_timestamp=client_capture_timestamp,
        client_device_info=client_device_info,
        capture_source=capture_source,
    )

    rel_path, _abs_path = save_original_image_bytes(
        sample_id=safe_sample_id,
        capture_stage=cleaned_stage,
        extension=extension,
        file_bytes=file_bytes,
    )

    try:
        image_id = _generate_image_id(db)
        record = ImageRecord(
            image_id=image_id,
            strip_id=strip.strip_id,
            capture_stage=cleaned_stage,
            image_path=rel_path,
            capture_timestamp=capture_ts,
            image_metadata=json.dumps(metadata),
            image_status="uploaded",
        )
        _advance_sample_status(sample, cleaned_stage)
        audit = AuditLog(
            action="IMAGE_UPLOADED",
            entity_type="sample",
            entity_id=safe_sample_id,
            actor="local_user",
            details=(
                f"Uploaded {cleaned_stage} image {image_id} for strip {strip.strip_id} "
                f"({metadata['format']} {metadata['width']}x{metadata['height']}, "
                f"{metadata['file_size_bytes']} bytes)."
            ),
        )
        db.add(record)
        db.add(audit)
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        # Keep filesystem and database strictly consistent if transaction fails
        remove_image_file_safely(rel_path)
        raise

    return _to_image_detail(record, safe_sample_id)


def get_image_metadata(db: Session, image_id: str) -> ImageDetailResponse:
    """Return metadata for a single image record."""
    record = db.scalars(
        select(ImageRecord)
        .where(ImageRecord.image_id == image_id.strip().upper())
        .options(selectinload(ImageRecord.strip))
    ).first()
    if record is None:
        raise AppError(f"Image '{image_id}' was not found.", status_code=404, code="IMAGE_NOT_FOUND")
    return _to_image_detail(record, record.strip.sample_id)


def get_image_file_path(db: Session, image_id: str) -> Tuple[Path, str]:
    """Return verified absolute file path and MIME type for serving unmodified image bytes."""
    detail = get_image_metadata(db, image_id)
    resolved_path = resolve_within_upload_root(detail.image_path)
    if not resolved_path.exists() or not resolved_path.is_file():
        raise AppError(
            f"Image file for '{image_id}' is missing from local storage.",
            status_code=404,
            code="IMAGE_FILE_MISSING",
        )
    return resolved_path, detail.metadata.mime_type


def list_images_for_sample(
    db: Session,
    sample_id: str,
    *,
    strip_id: Optional[str] = None,
    capture_stage: Optional[str] = None,
) -> SampleImagesResponse:
    """Return all image records linked to a coded sample ID."""
    safe_sample_id = validate_safe_sample_id(sample_id)
    sample = db.scalars(select(Sample).where(Sample.sample_id == safe_sample_id)).first()
    if sample is None:
        raise AppError(f"Sample '{sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    stmt = (
        select(ImageRecord)
        .join(StripRecord, ImageRecord.strip_id == StripRecord.strip_id)
        .where(StripRecord.sample_id == safe_sample_id)
        .options(selectinload(ImageRecord.strip))
        .order_by(ImageRecord.capture_timestamp.desc(), ImageRecord.image_id.desc())
    )

    if strip_id and strip_id.strip():
        stmt = stmt.where(ImageRecord.strip_id == strip_id.strip())

    if capture_stage and capture_stage.strip():
        cleaned_stage = capture_stage.strip().lower()
        if cleaned_stage not in CAPTURE_STAGES:
            raise AppError(
                f"Invalid capture_stage filter '{capture_stage}'. Allowed values: baseline, reacted.",
                status_code=422,
                code="INVALID_CAPTURE_STAGE",
            )
        stmt = stmt.where(ImageRecord.capture_stage == cleaned_stage)

    records = db.scalars(stmt).all()
    items = [_to_image_detail(rec, safe_sample_id) for rec in records]
    baseline_count = sum(1 for item in items if item.capture_stage == "baseline")
    reacted_count = sum(1 for item in items if item.capture_stage == "reacted")

    return SampleImagesResponse(
        sample_id=safe_sample_id,
        total=len(items),
        baseline_count=baseline_count,
        reacted_count=reacted_count,
        items=items,
    )


def delete_image(db: Session, image_id: str) -> DeleteImageResponse:
    """Delete an image record from SQLite, remove its stored file safely, and record audit entry."""
    normalized_id = image_id.strip().upper()
    record = db.scalars(
        select(ImageRecord)
        .where(ImageRecord.image_id == normalized_id)
        .options(selectinload(ImageRecord.strip))
    ).first()
    if record is None:
        raise AppError(f"Image '{image_id}' was not found.", status_code=404, code="IMAGE_NOT_FOUND")

    sample_id = record.strip.sample_id
    strip_id = record.strip_id
    stage = record.capture_stage
    stored_path = record.image_path

    try:
        db.delete(record)
        db.add(
            AuditLog(
                action="IMAGE_DELETED",
                entity_type="sample",
                entity_id=sample_id,
                actor="local_user",
                details=f"Deleted {stage} image {normalized_id} from strip {strip_id}.",
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    file_removed = remove_image_file_safely(stored_path)

    return DeleteImageResponse(
        deleted=True,
        image_id=normalized_id,
        sample_id=sample_id,
        file_removed=file_removed,
        message=f"Image '{normalized_id}' deleted.",
    )
