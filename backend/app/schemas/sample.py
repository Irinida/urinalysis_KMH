"""Pydantic v2 schemas for Sample Management & Reagent Strip Records."""

import re
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.entities import CAPTURE_STAGES, SAMPLE_STATUSES

SAMPLE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")
LOT_NUMBER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./\- ]{1,63}$")


def _clean_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


class StripInput(BaseModel):
    """Strip metadata required when registering a sample."""

    brand: str = Field(default="Roche", min_length=1, max_length=80)
    strip_variant: str = Field(..., min_length=1, max_length=120)
    lot_number: str = Field(..., min_length=2, max_length=64)
    expiry_date: date

    @field_validator("brand")
    @classmethod
    def validate_brand(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Strip brand is required.")
        return cleaned

    @field_validator("strip_variant")
    @classmethod
    def validate_variant(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Strip variant is required.")
        return cleaned

    @field_validator("lot_number")
    @classmethod
    def validate_lot(cls, value: str) -> str:
        cleaned = value.strip()
        if not LOT_NUMBER_PATTERN.match(cleaned):
            raise ValueError(
                "Lot number must be 2–64 characters using letters, numbers, hyphens, dots, slashes, or spaces."
            )
        return cleaned

    @field_validator("expiry_date")
    @classmethod
    def validate_expiry(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("Expiry date cannot be in the past.")
        return value


class SampleCreateRequest(BaseModel):
    """Payload for POST /api/samples."""

    sample_id: Optional[str] = Field(default=None, max_length=64)
    research_notes: Optional[str] = Field(default=None, max_length=2000)
    sample_status: str = Field(default="registered")
    strip: StripInput

    @field_validator("sample_id")
    @classmethod
    def validate_sample_id(cls, value: Optional[str]) -> Optional[str]:
        cleaned = _clean_text(value)
        if cleaned is None:
            return None
        if not SAMPLE_ID_PATTERN.match(cleaned):
            raise ValueError(
                "Sample ID must be 3–64 characters, start with a letter or digit, "
                "and contain only letters, digits, hyphens, or underscores."
            )
        return cleaned.upper()

    @field_validator("research_notes")
    @classmethod
    def validate_notes(cls, value: Optional[str]) -> Optional[str]:
        return _clean_text(value)

    @field_validator("sample_status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in SAMPLE_STATUSES:
            raise ValueError(f"Invalid sample_status. Allowed values: {', '.join(SAMPLE_STATUSES)}.")
        return cleaned


class StripUpdateInput(BaseModel):
    """Optional strip fields updated via PUT /api/samples/{sample_id}."""

    strip_id: Optional[str] = None
    brand: Optional[str] = Field(default=None, min_length=1, max_length=80)
    strip_variant: Optional[str] = Field(default=None, min_length=1, max_length=120)
    lot_number: Optional[str] = Field(default=None, min_length=2, max_length=64)
    expiry_date: Optional[date] = None

    @field_validator("brand", "strip_variant")
    @classmethod
    def validate_non_empty(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("lot_number")
    @classmethod
    def validate_lot(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not LOT_NUMBER_PATTERN.match(cleaned):
            raise ValueError(
                "Lot number must be 2–64 characters using letters, numbers, hyphens, dots, slashes, or spaces."
            )
        return cleaned

    @field_validator("expiry_date")
    @classmethod
    def validate_expiry(cls, value: Optional[date]) -> Optional[date]:
        if value is not None and value < date.today():
            raise ValueError("Expiry date cannot be in the past.")
        return value


class SampleUpdateRequest(BaseModel):
    """Payload for PUT /api/samples/{sample_id}."""

    sample_status: Optional[str] = None
    research_notes: Optional[str] = Field(default=None, max_length=2000)
    strip: Optional[StripUpdateInput] = None

    @field_validator("sample_status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if cleaned not in SAMPLE_STATUSES:
            raise ValueError(f"Invalid sample_status. Allowed values: {', '.join(SAMPLE_STATUSES)}.")
        return cleaned

    @field_validator("research_notes")
    @classmethod
    def validate_notes(cls, value: Optional[str]) -> Optional[str]:
        return _clean_text(value)


class ImageRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    image_id: str
    strip_id: str
    capture_stage: str
    image_path: str
    capture_timestamp: Optional[datetime] = None
    image_metadata: Optional[str] = None
    image_status: str

    @field_validator("capture_stage")
    @classmethod
    def check_stage(cls, value: str) -> str:
        if value not in CAPTURE_STAGES:
            raise ValueError(f"capture_stage must be one of {CAPTURE_STAGES}.")
        return value


class ParameterResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    result_id: str
    strip_id: str
    parameter_name: str
    predicted_value: Optional[str] = None
    confidence: Optional[float] = None
    prediction_status: str
    model_version: Optional[str] = None


class StripSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    strip_id: str
    sample_id: str
    brand: str
    strip_variant: str
    lot_number: str
    expiry_date: date
    created_at: datetime
    image_count: int = 0
    result_count: int = 0


class StripDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    strip_id: str
    sample_id: str
    brand: str
    strip_variant: str
    lot_number: str
    expiry_date: date
    created_at: datetime
    images: List[ImageRecordResponse] = []
    parameter_results: List[ParameterResultResponse] = []


class AnalyserResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    reference_id: str
    sample_id: str
    analyser_model: str
    imported_at: datetime
    result_data: Optional[str] = None
    source_type: str


class ValidationRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    validation_id: str
    sample_id: str
    parameter_name: str
    ai_value: Optional[str] = None
    analyser_value: Optional[str] = None
    agreement_status: str
    comparison_notes: Optional[str] = None


class QualityEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    sample_id: str
    event_type: str
    description: Optional[str] = None
    created_at: datetime


class SampleAuditResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    actor: str
    details: Optional[str] = None
    created_at: datetime


class SampleSummaryResponse(BaseModel):
    sample_id: str
    created_at: datetime
    sample_status: str
    research_notes: Optional[str] = None
    strips: List[StripSummaryResponse] = []
    analyser_result_count: int = 0
    validation_record_count: int = 0
    quality_event_count: int = 0
    image_acquisition_status: str = "none"
    analysis_status: str = "not_started"
    analyser_comparison_status: str = "not_run"
    final_review_status: str = "NOT_EVALUATED"


class SampleDetailResponse(BaseModel):
    sample_id: str
    created_at: datetime
    sample_status: str
    research_notes: Optional[str] = None
    strips: List[StripDetailResponse] = []
    analyser_results: List[AnalyserResultResponse] = []
    validation_records: List[ValidationRecordResponse] = []
    quality_events: List[QualityEventResponse] = []
    audit_logs: List[SampleAuditResponse] = []


class SampleListResponse(BaseModel):
    items: List[SampleSummaryResponse]
    total: int
    limit: int
    offset: int


class NextSampleIdResponse(BaseModel):
    sample_id: str


class DeleteSampleResponse(BaseModel):
    deleted: bool
    sample_id: str
    message: str
