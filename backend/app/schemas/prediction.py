"""Pydantic v2 schemas for Urinalysis AI Prediction Engine (/api/predictions)."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class PredictedParameterSchema(BaseModel):
    parameter_name: str
    pad_index: int
    predicted_category: Optional[str] = None
    confidence: Optional[float] = None
    confidence_is_calibrated: bool = False
    prediction_status: str


class PredictionResponse(BaseModel):
    sample_id: str
    model_version: str
    prediction_status: str
    parameters: List[PredictedParameterSchema] = []
    warnings: List[str] = []
    source_image_id: Optional[str] = None
    strip_id: Optional[str] = None
    analyzed_at: datetime
    disclaimer: str = (
        "Research prototype output only. Never treat model predictions as confirmed "
        "clinical diagnoses. Uncalibrated probabilities are not reported as calibrated confidence."
    )


class ModelStatusResponse(BaseModel):
    configured: bool
    status: str
    model_version: Optional[str] = None
    xgboost_installed: bool
    confidence_calibrated: bool
    parameter_count: int
    issues: List[str] = []
