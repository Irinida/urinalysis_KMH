"""Pydantic v2 schemas for Pad-Level Colour Feature Extraction & Baseline Comparison."""

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel


class LabFeaturesSchema(BaseModel):
    median_l: float
    median_a: float
    median_b: float
    iqr_l: float
    iqr_a: float
    iqr_b: float
    mad_l: float
    mad_a: float
    mad_b: float
    std_l: float
    std_a: float
    std_b: float
    mean_l: float
    mean_a: float
    mean_b: float


class HsvFeaturesSchema(BaseModel):
    median_h: float
    median_s: float
    median_v: float
    circular_mad_h: float
    iqr_s: float
    iqr_v: float
    mad_s: float
    mad_v: float
    std_s: float
    std_v: float
    mean_s: float
    mean_v: float


class SamplingStatsSchema(BaseModel):
    crop_width: int
    crop_height: int
    interior_width: int
    interior_height: int
    pixel_count_total: int
    pixel_count_interior: int
    pixel_count_used: int
    border_margin_ratio: float
    outlier_pixels_excluded: int
    colour_space_notes: str


class ColorDifferenceSchema(BaseModel):
    delta_l: float
    delta_a: float
    delta_b: float
    delta_e_76: float
    delta_e_2000: float
    delta_h: float
    delta_s: float
    delta_v: float
    distance_method: str


class PadFeatureRecordSchema(BaseModel):
    sample_id: str
    strip_id: str
    image_id: str
    pad_index: int
    class_label: str
    crop_url: str
    hex_preview: str
    lab_features: LabFeaturesSchema
    hsv_features: HsvFeaturesSchema
    sampling_stats: SamplingStatsSchema
    baseline_available: bool
    baseline_image_id: Optional[str] = None
    baseline_pad_index: Optional[int] = None
    baseline_hex_preview: Optional[str] = None
    baseline_lab_features: Optional[LabFeaturesSchema] = None
    baseline_hsv_features: Optional[HsvFeaturesSchema] = None
    color_difference: Optional[ColorDifferenceSchema] = None
    comparison_status: str
    comparison_note: Optional[str] = None
    processing_version: str


class ImageFeatureExtractionResponse(BaseModel):
    sample_id: str
    strip_id: str
    image_id: str
    capture_stage: str
    original_image_url: str
    extraction_status: str
    processing_version: str
    extracted_at: datetime
    pad_count: int
    baseline_available: bool
    baseline_image_id: Optional[str] = None
    paired_pad_count: int = 0
    pad_features: List[PadFeatureRecordSchema] = []
    message: str
    disclaimer: str = (
        "Colour features and Delta-E differences are physical image measurements only. "
        "They do not represent clinical thresholds, diagnoses, or predictions."
    )


class SampleFeaturesResponse(BaseModel):
    sample_id: str
    total_images: int
    baseline_image_count: int
    reacted_image_count: int
    total_pads_extracted: int
    paired_pad_count: int
    items: List[ImageFeatureExtractionResponse] = []
    disclaimer: str = (
        "Feature extraction is independent of any prediction model. "
        "No clinical thresholds or medical interpretations are applied."
    )
