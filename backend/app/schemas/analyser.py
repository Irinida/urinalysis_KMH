"""Pydantic v2 schemas for Automated Analyser Reference Data & Validation Comparison."""

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class ManualAnalyserEntryRequest(BaseModel):
    """Payload for POST /api/analyser/manual-entry."""

    sample_id: str = Field(..., min_length=3, max_length=64)
    analyser_model: str = Field(..., min_length=1, max_length=120)
    measurement_timestamp: datetime
    parameter_name: str = Field(..., min_length=1, max_length=64)
    reference_result: str = Field(..., min_length=1, max_length=64)
    reference_unit_or_category: str = Field(..., min_length=1, max_length=64)
    authorised_by: Optional[str] = Field(default="authorised_lab_user", max_length=64)
    notes: Optional[str] = Field(default=None, max_length=500)

    @field_validator("sample_id")
    @classmethod
    def norm_sample_id(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("analyser_model", "parameter_name", "reference_result", "reference_unit_or_category")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class AnalyserRecordResponse(BaseModel):
    reference_id: str
    sample_id: str
    analyser_model: str
    imported_at: datetime
    source_type: str
    measurement_timestamp: Optional[str] = None
    parameter_name: Optional[str] = None
    reference_result: Optional[str] = None
    reference_unit_or_category: Optional[str] = None
    authorised_by: Optional[str] = None
    notes: Optional[str] = None


class SampleAnalyserResponse(BaseModel):
    sample_id: str
    total: int
    items: List[AnalyserRecordResponse] = []


class CsvRowError(BaseModel):
    row_number: int
    reason: str
    raw_sample_id: Optional[str] = None
    raw_parameter: Optional[str] = None


class CsvImportResponse(BaseModel):
    imported_count: int
    duplicate_count: int
    rejected_count: int
    imported_records: List[AnalyserRecordResponse] = []
    errors: List[CsvRowError] = []
    column_mapping_used: Dict[str, str]


class ValidationRecordResponse(BaseModel):
    validation_id: str
    sample_id: str
    parameter_name: str
    ai_value: Optional[str] = None
    analyser_value: Optional[str] = None
    agreement_status: str
    discrepancy: bool = False
    comparison_notes: Optional[str] = None
    review_status: str = "PENDING_REVIEW"


class ValidationCompareResponse(BaseModel):
    sample_id: str
    compared_at: datetime
    rule_version: str
    summary: Dict[str, int]
    records: List[ValidationRecordResponse] = []
    disclaimer: str = (
        "Automated analyser measurements are NOT treated as infallible ground truth. "
        "AI predictions are never overwritten and model calibration is never updated automatically."
    )
