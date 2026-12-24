"""REST API routers for Automated Analyser Reference Data (/api/analyser) & Validation (/api/validation)."""

import json
from typing import Dict, Optional

from fastapi import APIRouter, Body, Depends, File, Form, UploadFile, status
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database.connection import get_db
from app.schemas.analyser import (
    AnalyserRecordResponse,
    CsvImportResponse,
    ManualAnalyserEntryRequest,
    SampleAnalyserResponse,
    ValidationCompareResponse,
)
from app.services import analyser_service

analyser_router = APIRouter(prefix="/analyser", tags=["Automated Analyser Reference"])
validation_router = APIRouter(prefix="/validation", tags=["Validation Comparison"])


@analyser_router.post(
    "/import",
    response_model=CsvImportResponse,
    summary="Import automated analyser reference measurements from a CSV file",
)
async def import_csv(
    file: UploadFile = File(..., description="UTF-8 CSV file containing reference measurements"),
    analyser_model: Optional[str] = Form(default=None, description="Default analyser model if omitted in CSV"),
    column_mapping: Optional[str] = Form(default=None, description="Optional JSON object overriding column names"),
    authorised_by: str = Form(default="authorised_lab_user"),
    db: Session = Depends(get_db),
) -> CsvImportResponse:
    mapping_dict: Optional[Dict[str, str]] = None
    if column_mapping and column_mapping.strip():
        try:
            parsed = json.loads(column_mapping)
            if not isinstance(parsed, dict):
                raise ValueError("column_mapping must be a JSON object.")
            mapping_dict = {str(k): str(v) for k, v in parsed.items()}
        except Exception as exc:
            raise AppError(f"Invalid column_mapping JSON: {exc}", status_code=422, code="INVALID_MAPPING") from exc

    csv_bytes = await file.read(5 * 1024 * 1024 + 1)
    if len(csv_bytes) > 5 * 1024 * 1024:
        raise AppError("CSV file exceeds maximum size of 5 MB.", status_code=413, code="FILE_TOO_LARGE")

    return analyser_service.import_analyser_csv(
        db,
        csv_bytes=csv_bytes,
        default_analyser_model=analyser_model,
        column_mapping=mapping_dict,
        authorised_by=authorised_by,
    )


@analyser_router.post(
    "/manual-entry",
    response_model=AnalyserRecordResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a manually entered authorised automated analyser measurement",
)
def manual_entry(
    payload: ManualAnalyserEntryRequest,
    db: Session = Depends(get_db),
) -> AnalyserRecordResponse:
    return analyser_service.create_manual_entry(db, payload)


@analyser_router.get(
    "/sample/{sample_id}",
    response_model=SampleAnalyserResponse,
    summary="Retrieve all automated analyser reference records linked to a sample",
)
def get_sample_analyser_records(
    sample_id: str,
    db: Session = Depends(get_db),
) -> SampleAnalyserResponse:
    return analyser_service.get_analyser_records_for_sample(db, sample_id)


@validation_router.post(
    "/compare/{sample_id}",
    response_model=ValidationCompareResponse,
    summary="Compare AI predictions with matched automated analyser reference measurements",
)
def compare_sample(
    sample_id: str,
    confirmed_equivalences: Optional[Dict[str, str]] = Body(default=None),
    db: Session = Depends(get_db),
) -> ValidationCompareResponse:
    return analyser_service.compare_sample_against_analyser(
        db,
        sample_id=sample_id,
        confirmed_equivalences=confirmed_equivalences,
    )


@validation_router.get(
    "/sample/{sample_id}",
    response_model=ValidationCompareResponse,
    summary="Retrieve stored validation comparison records for a sample",
)
def get_sample_validation(
    sample_id: str,
    db: Session = Depends(get_db),
) -> ValidationCompareResponse:
    return analyser_service.get_validation_records_for_sample(db, sample_id)
