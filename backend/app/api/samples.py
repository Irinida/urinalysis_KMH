"""REST API router for Sample Management (/api/samples)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.sample import (
    DeleteSampleResponse,
    NextSampleIdResponse,
    SampleCreateRequest,
    SampleDetailResponse,
    SampleListResponse,
    SampleUpdateRequest,
)
from app.services import sample_service

router = APIRouter(prefix="/samples", tags=["Sample Management"])


@router.get(
    "/next-id",
    response_model=NextSampleIdResponse,
    summary="Preview the next automatically generated coded sample ID",
)
def preview_next_sample_id(db: Session = Depends(get_db)) -> NextSampleIdResponse:
    return NextSampleIdResponse(sample_id=sample_service.generate_next_sample_id(db))


@router.post(
    "",
    response_model=SampleDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new coded urine sample and reagent strip record",
)
def create_sample(
    payload: SampleCreateRequest,
    db: Session = Depends(get_db),
) -> SampleDetailResponse:
    return sample_service.create_sample(db, payload)


@router.get(
    "",
    response_model=SampleListResponse,
    summary="List registered samples with optional search by sample_id and status filter",
)
def list_samples(
    search: Optional[str] = Query(default=None, description="Case-insensitive substring search on sample_id"),
    status_filter: Optional[str] = Query(default=None, alias="status", description="Filter by sample_status"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SampleListResponse:
    return sample_service.list_samples(db, search=search, status=status_filter, limit=limit, offset=offset)


@router.get(
    "/{sample_id}",
    response_model=SampleDetailResponse,
    summary="Get full details of a registered sample and its linked records",
)
def get_sample(
    sample_id: str,
    db: Session = Depends(get_db),
) -> SampleDetailResponse:
    return sample_service.get_sample_detail(db, sample_id)


@router.put(
    "/{sample_id}",
    response_model=SampleDetailResponse,
    summary="Update sample status, research notes, or strip metadata",
)
def update_sample(
    sample_id: str,
    payload: SampleUpdateRequest,
    db: Session = Depends(get_db),
) -> SampleDetailResponse:
    return sample_service.update_sample(db, sample_id, payload)


@router.delete(
    "/{sample_id}",
    response_model=DeleteSampleResponse,
    summary="Delete a sample and cascade-delete linked strip/image/result records",
)
def delete_sample(
    sample_id: str,
    db: Session = Depends(get_db),
) -> DeleteSampleResponse:
    return sample_service.delete_sample(db, sample_id)
