"""Module B — Image Quality Assessment Service.

Returns the explicit contract:
{
  "quality_status": "pass" | "review",
  "quality_score": null,
  "quality_flags": [],
  "recommendation": ""
}

Note: quality_score is intentionally kept null because thresholds are
uncalibrated initial defaults requiring experimental calibration.
"""

from typing import Dict, List

from ml.preprocessing.config import QualityThresholds


def assess_image_quality(
    metrics: Dict,
    thresholds: QualityThresholds | None = None,
) -> Dict:
    """Evaluate eight image quality dimensions using configurable uncalibrated thresholds."""
    cfg = thresholds or QualityThresholds()
    flags: List[str] = []
    recommendations: List[str] = []

    orig_w = int(metrics.get("original_width", 0))
    orig_h = int(metrics.get("original_height", 0))
    blur_var = float(metrics.get("blur_laplacian_var", 0.0))
    mean_b = float(metrics.get("mean_brightness", 0.0))
    dark_ratio = float(metrics.get("dark_pixel_ratio", 0.0))
    bright_ratio = float(metrics.get("bright_pixel_ratio", 0.0))
    glare_ratio = float(metrics.get("glare_pixel_ratio", 0.0))
    strip_loc = metrics.get("strip_localization") or {}
    orient_tag = int(metrics.get("exif_orientation_tag", 1))

    # 1. Image resolution
    if orig_w < cfg.min_width_px or orig_h < cfg.min_height_px:
        flags.append("LOW_RESOLUTION")
        recommendations.append(
            f"Image resolution ({orig_w}x{orig_h}) is below the configured minimum ({cfg.min_width_px}x{cfg.min_height_px}); capture closer or at higher resolution."
        )

    # 2. Blur
    if blur_var < cfg.blur_laplacian_min:
        flags.append("BLUR_DETECTED")
        recommendations.append(
            "Image appears blurred or soft; steady the camera, refocus on the reagent pads, and recapture if possible."
        )

    # 3. Overexposure
    if mean_b > cfg.brightness_max or bright_ratio > cfg.bright_pixel_ratio_max:
        flags.append("OVEREXPOSURE")
        recommendations.append(
            "Image appears overexposed; reduce direct light or adjust exposure to prevent washed-out pad colours."
        )

    # 4. Underexposure
    if mean_b < cfg.brightness_min or dark_ratio > cfg.dark_pixel_ratio_max:
        flags.append("UNDEREXPOSURE")
        recommendations.append(
            "Image appears underexposed or heavily shadowed; capture under even diffused lighting."
        )

    # 5. Glare
    if glare_ratio > cfg.glare_ratio_max:
        flags.append("GLARE_DETECTED")
        recommendations.append(
            "Possible specular glare detected; tilt the camera slightly away from direct light reflections."
        )

    # 6. Strip visibility
    if not strip_loc.get("strip_region_detected", False):
        flags.append("STRIP_NOT_CLEARLY_VISIBLE")
        recommendations.append(
            "Heuristic localisation could not clearly isolate an elongated strip region; ensure full strip contrast against a plain background."
        )
    else:
        # 7. Strip alignment
        skew = strip_loc.get("alignment_skew_deg")
        if skew is not None and float(skew) > cfg.max_alignment_skew_deg:
            flags.append("MISALIGNED_STRIP")
            recommendations.append(
                f"Strip appears tilted (~{skew:.1f}°); align the strip straight with the frame edges."
            )

        # 8. Missing or obstructed/truncated regions
        if strip_loc.get("touches_frame_border", False):
            flags.append("POSSIBLE_OBSTRUCTION_OR_TRUNCATION")
            recommendations.append(
                "Candidate strip region reaches the frame edge; confirm all ten reagent pads are visible and unobstructed."
            )

    if orient_tag not in (0, 1):
        flags.append("ORIENTATION_CORRECTED_FROM_EXIF")

    review_flags = [f for f in flags if f != "ORIENTATION_CORRECTED_FROM_EXIF"]
    quality_status = "review" if review_flags else "pass"

    if quality_status == "pass":
        recommendation = (
            "Heuristic quality checks did not flag major capture issues (uncalibrated defaults). "
            "Confirm all ten pads are visible before proceeding to pad detection."
        )
    else:
        recommendation = " ".join(recommendations)

    return {
        "quality_status": quality_status,
        "quality_score": None,
        "quality_flags": flags,
        "recommendation": recommendation,
        "thresholds_calibrated": cfg.calibrated,
        "thresholds_used": cfg.to_dict(),
        "metrics": metrics,
    }
