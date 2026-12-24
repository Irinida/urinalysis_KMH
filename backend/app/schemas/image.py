"""Pydantic v2 schemas for Urine Strip Image Acquisition & Management."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class ImageMetadataSchema(BaseModel):
    width: int
    height: int
    format: str
    mime_type: str
    file_size_bytes: int
    sha256: str
    exif_available: bool = False
    camera_make: Optional[str] = None
    camera_model: Optional[str] = None
    camera_info: Optional[str] = None
    exif_datetime: Optional[str] = None
    capture_timestamp_source: str = "upload_time"
    capture_source: Optional[str] = None


class ImageDetailResponse(BaseModel):
    image_id: str
    sample_id: str
    strip_id: str
    capture_stage: str
    image_path: str
    file_url: str
    capture_timestamp: Optional[datetime] = None
    image_status: str
    metadata: ImageMetadataSchema


class SampleImagesResponse(BaseModel):
    sample_id: str
    total: int
    baseline_count: int
    reacted_count: int
    items: List[ImageDetailResponse]


class DeleteImageResponse(BaseModel):
    deleted: bool
    image_id: str
    sample_id: str
    file_removed: bool
    message: str
