"""REST API router for Urine Strip Image Acquisition & Management (/api/images)."""

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.connection import get_db
from app.schemas.image import (
    DeleteImageResponse,
    ImageDetailResponse,
    SampleImagesResponse,
)
from app.services import image_service

router = APIRouter(prefix="/images", tags=["Image Acquisition"])


@router.post(
    "/upload",
    response_model=ImageDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload or save a baseline or reacted urine reagent strip image",
)
async def upload_image(
    sample_id: str = Form(..., description="Coded sample ID"),
    strip_id: str = Form(..., description="Strip record ID belonging to the sample"),
    capture_stage: str = Form(..., description="Capture stage: baseline or reacted"),
    file: UploadFile = File(..., description="Original image file (JPEG, PNG, or WebP)"),
    capture_timestamp: Optional[str] = Form(default=None, description="Optional ISO-8601 capture timestamp"),
    device_info: Optional[str] = Form(default=None, description="Optional camera/device descriptor"),
    capture_source: Optional[str] = Form(default="upload", description="Source: camera or upload"),
    db: Session = Depends(get_db),
) -> ImageDetailResponse:
    max_bytes = get_settings().max_image_size_mb * 1024 * 1024
    # Read at most max_bytes + 1 to reject oversized payloads cleanly without unbounded memory usage
    file_bytes = await file.read(max_bytes + 1)
    if len(file_bytes) > max_bytes:
        raise AppError(
            f"Image exceeds maximum allowed size of {get_settings().max_image_size_mb} MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    return image_service.upload_strip_image(
        db,
        sample_id=sample_id,
        strip_id=strip_id,
        capture_stage=capture_stage,
        file_bytes=file_bytes,
        original_filename=file.filename,
        declared_content_type=file.content_type,
        client_capture_timestamp=capture_timestamp,
        client_device_info=device_info,
        capture_source=capture_source,
    )


@router.get(
    "/sample/{sample_id}",
    response_model=SampleImagesResponse,
    summary="List all baseline and reacted images linked to a coded sample ID",
)
def get_sample_images(
    sample_id: str,
    strip_id: Optional[str] = Query(default=None),
    capture_stage: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> SampleImagesResponse:
    return image_service.list_images_for_sample(
        db,
        sample_id,
        strip_id=strip_id,
        capture_stage=capture_stage,
    )


@router.get(
    "/{image_id}/file",
    summary="Serve the exact unmodified stored image file",
)
def get_image_file(
    image_id: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    file_path, mime_type = image_service.get_image_file_path(db, image_id)
    return FileResponse(
        path=file_path,
        media_type=mime_type,
        filename=file_path.name,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/{image_id}",
    response_model=ImageDetailResponse,
    summary="Retrieve metadata and preview URL for a specific image record",
)
def get_image_record(
    image_id: str,
    db: Session = Depends(get_db),
) -> ImageDetailResponse:
    return image_service.get_image_metadata(db, image_id)


@router.delete(
    "/{image_id}",
    response_model=DeleteImageResponse,
    summary="Delete an image record and remove its stored file safely",
)
def delete_image(
    image_id: str,
    db: Session = Depends(get_db),
) -> DeleteImageResponse:
    return image_service.delete_image(db, image_id)
