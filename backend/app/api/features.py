"""REST API router for Baseline-Referenced Colour Feature Extraction (/api/features)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.features import (
    ImageFeatureExtractionResponse,
    SampleFeaturesResponse,
)
from app.services import feature_service

router = APIRouter(prefix="/features", tags=["Colour Feature Extraction"])


@router.post(
    "/extract/{image_id}",
    response_model=ImageFeatureExtractionResponse,
    summary="Extract border-excluded LAB/HSV pad features and baseline-referenced Delta-E metrics",
)
def extract_features(
    image_id: str,
    border_margin_ratio: float = Query(
        default=0.18,
        ge=0.0,
        le=0.40,
        description="Fraction of pad width/height trimmed from each border before sampling",
    ),
    db: Session = Depends(get_db),
) -> ImageFeatureExtractionResponse:
    return feature_service.extract_features_for_image(
        db,
        image_id=image_id,
        border_margin_ratio=border_margin_ratio,
    )


@router.get(
    "/sample/{sample_id}",
    response_model=SampleFeaturesResponse,
    summary="Retrieve all extracted pad-level colour feature sets linked to a coded sample ID",
)
def get_sample_features(
    sample_id: str,
    db: Session = Depends(get_db),
) -> SampleFeaturesResponse:
    return feature_service.get_sample_features(db, sample_id)
