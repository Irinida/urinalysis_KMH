"""Configurable Image Quality Assessment thresholds.

IMPORTANT:
These values are UNCALIBRATED initial engineering defaults only.
They are NOT clinically validated thresholds and must be calibrated
experimentally on representative Roche Combur 10 datasets before use
as automated gating criteria. See docs/vision_calibration.md.
"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class QualityThresholds:
    """Uncalibrated configurable thresholds for OpenCV image quality checks."""

    min_width_px: int = 320
    min_height_px: int = 120
    blur_laplacian_min: float = 80.0
    brightness_min: float = 45.0
    brightness_max: float = 220.0
    dark_pixel_ratio_max: float = 0.65
    bright_pixel_ratio_max: float = 0.35
    glare_ratio_max: float = 0.08
    glare_value_min: int = 245
    glare_saturation_max: int = 35
    min_strip_area_ratio: float = 0.03
    min_strip_aspect_ratio: float = 2.0
    max_alignment_skew_deg: float = 15.0
    obstruction_border_margin_px: int = 4

    calibrated: bool = False

    def to_dict(self) -> dict:
        return asdict(self)
