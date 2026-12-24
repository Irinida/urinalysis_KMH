# Image Quality Assessment (IQA) Threshold Calibration Guide

All image quality thresholds used by `ml/preprocessing/config.py` are **uncalibrated engineering defaults**, **not** clinically validated cutoffs. Because camera optics, lighting spectra, background surfaces, and smartphone auto-exposure vary widely across laboratories, `quality_score` intentionally remains `null` until empirical calibration is completed.

## Configurable Thresholds

| Parameter | Env / Config Key | Role |
|-----------|-----------------|------|
| `min_width_px`, `min_height_px` | `IQA_MIN_WIDTH_PX`, `IQA_MIN_HEIGHT_PX` | Flags low-resolution captures where reagent pads may have insufficient pixels |
| `blur_laplacian_min` | `IQA_BLUR_LAPLACIAN_MIN` | Flags low high-frequency edge energy (motion or defocus blur) |
| `brightness_min` | `IQA_BRIGHTNESS_MIN` | Flags underexposed frames (mean grayscale luminance) |
| `brightness_max` | `IQA_BRIGHTNESS_MAX` | Flags overexposed frames (mean grayscale luminance) |
| `dark_pixel_ratio_max` | `IQA_DARK_PIXEL_RATIO_MAX` | Flags excessive deep shadow regions |
| `bright_pixel_ratio_max` | `IQA_BRIGHT_PIXEL_RATIO_MAX` | Flags clipped highlights |
| `glare_ratio_max` | `IQA_GLARE_RATIO_MAX` | Flags specular reflection (high HSV `V`, low HSV `S`) on glossy strip pads |
| `min_strip_area_ratio` | `IQA_MIN_STRIP_AREA_RATIO` | Heuristic minimum candidate strip contour area fraction |
| `max_alignment_skew_deg` | `IQA_MAX_ALIGNMENT_SKEW_DEG` | Flags tilted strips relative to vertical/horizontal axes |
| `obstruction_border_margin_ratio` | `IQA_OBSTRUCTION_MARGIN_RATIO` | Checks whether candidate strip touches frame edge (possible truncation) |

## Recommended Experimental Calibration Procedure

1. **Collect a representative pilot dataset** of Roche Combur 10 strips under target lighting conditions (both baseline/unused and reacted stages, multiple smartphone/station cameras).
2. **Label image suitability independently** by laboratory reviewers (acceptable vs. retake due to blur, glare, exposure, misalignment, truncation, or obstruction).
3. **Compute raw metric distributions** logged in `quality_assessment.metrics` for every image without filtering.
4. **Select operating points using ROC / Precision–Recall analysis** prioritising high recall on unacceptable images while keeping retake burden practical.
5. **Lock versioned thresholds** into `.env` or configuration, document dataset provenance, and perform held-out validation before enabling any composite `quality_score`.
