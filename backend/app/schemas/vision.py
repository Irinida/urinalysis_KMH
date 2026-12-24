"""Pydantic v2 schemas for Computer Vision, IQA, and Ten-Pad Detection APIs."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class QualityAssessmentSchema(BaseModel):
    quality_status: str
    quality_score: Optional[float] = None
    quality_flags: List[str]
    recommendation: str
    thresholds_calibrated: bool = False
    thresholds_used: Dict[str, Any] = {}
    metrics: Dict[str, Any] = {}


class DetectionItemSchema(BaseModel):
    pad_index: int
    bbox: List[float]
    class_id: int
    class_label: str
    confidence: float
    pad_role: Optional[str] = None


class DetectionResultSchema(BaseModel):
    sample_id: str
    image_id: str
    detected_pad_count: int
    expected_pad_count: int = 10
    detections: List[DetectionItemSchema]
    detection_status: str
    model_path: str
    message: str


class CroppedPadSchema(BaseModel):
    pad_index: int
    bbox: List[int]
    class_label: str
    confidence: float
    crop_path: str
    crop_url: str
    crop_width: int
    crop_height: int


class VisionAnalysisResponse(BaseModel):
    sample_id: str
    strip_id: str
    image_id: str
    capture_stage: str
    analyzed_at: datetime
    quality_assessment: QualityAssessmentSchema
    detection: DetectionResultSchema
    cropped_pads: List[CroppedPadSchema] = []
    annotated_image_url: Optional[str] = None
    original_image_url: str
    original_image_preserved: bool = True
    disclaimer: str = (
        "No urine parameter predictions are generated at this stage. "
        "Quality thresholds are uncalibrated engineering defaults requiring experimental calibration."
    )
