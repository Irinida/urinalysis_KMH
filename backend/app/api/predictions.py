"""REST API router for Urinalysis AI Prediction Engine (/api/predictions)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.prediction import ModelStatusResponse, PredictionResponse
from app.services import prediction_service

router = APIRouter(prefix="/predictions", tags=["AI Prediction Engine"])


@router.get(
    "/model-status",
    response_model=ModelStatusResponse,
    summary="Check whether a valid trained XGBoost model package is configured in data/models/",
)
def model_status() -> ModelStatusResponse:
    return prediction_service.get_prediction_model_status()


@router.post(
    "/analyze/{sample_id}",
    response_model=PredictionResponse,
    summary="Run XGBoost parameter category prediction for a sample (MODEL_NOT_CONFIGURED if no real model exists)",
)
def analyze_sample(
    sample_id: str,
    image_id: Optional[str] = Query(default=None, description="Optional specific reacted image ID"),
    db: Session = Depends(get_db),
) -> PredictionResponse:
    return prediction_service.analyze_sample_predictions(db, sample_id, image_id=image_id)


@router.get(
    "/sample/{sample_id}",
    response_model=PredictionResponse,
    summary="Retrieve the latest prediction record for a sample",
)
def get_sample_prediction(sample_id: str) -> PredictionResponse:
    return prediction_service.get_latest_sample_prediction(sample_id)
