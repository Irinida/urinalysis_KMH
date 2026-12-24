"""REST API router for Offline PDF Research Reports (/api/reports)."""

from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.services import report_service

router = APIRouter(prefix="/reports", tags=["Research Reports"])


class ReportSummaryItem(BaseModel):
    filename: str
    sample_id: str
    file_size_bytes: int
    generated_at: datetime
    download_url: str


class GeneratedReportResponse(ReportSummaryItem):
    report_id: str
    disclaimer: str


@router.post(
    "/generate/{sample_id}",
    response_model=GeneratedReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate an offline research PDF report for a coded sample",
)
def generate_report(
    sample_id: str,
    db: Session = Depends(get_db),
) -> GeneratedReportResponse:
    return GeneratedReportResponse.model_validate(
        report_service.generate_sample_pdf_report(db, sample_id)
    )


@router.get(
    "",
    response_model=List[ReportSummaryItem],
    summary="List all generated local PDF research reports",
)
def list_reports() -> List[ReportSummaryItem]:
    return [ReportSummaryItem.model_validate(item) for item in report_service.list_generated_reports()]


@router.get(
    "/download/{filename}",
    summary="Download a generated PDF research report",
)
def download_report(filename: str) -> FileResponse:
    pdf_path = report_service.resolve_report_pdf_path(filename)
    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=pdf_path.name,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )
