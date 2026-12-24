"""Module A — Robust Pad-Level LAB & HSV Colour Feature Extraction.

Uses OpenCV on cropped pad images without modifying original strip files.
Completely independent of any prediction model and makes zero clinical claims.

Colour space conventions:
- CIE L*a*b* via float32 BGR->LAB: L* in [0, 100], a* in [-127, 127], b* in [-127, 127].
- HSV via float32 BGR->HSV: H in [0, 360) degrees, S in [0, 100]%, V in [0, 100]%.
  Hue uses circular statistics to avoid wrap-around distortion near 0°/360°.
"""

from pathlib import Path
from typing import Dict, Tuple

import cv2
import numpy as np

FEATURE_PROCESSING_VERSION = "rgqaus-colour-v1.0.0"


def _circular_median_degrees(angles_deg: np.ndarray) -> float:
    """Compute circular median for angles in [0, 360) degrees.

    Uses a bounded candidate subsample when pixel count is large for fast exact behaviour.
    """
    flat = np.mod(angles_deg.astype(np.float64).ravel(), 360.0)
    if flat.size == 0:
        return 0.0
    if flat.size == 1:
        return float(flat[0])

    # Subsample deterministically to cap pairwise cost while staying highly accurate
    if flat.size > 512:
        idx = np.linspace(0, flat.size - 1, 512, dtype=int)
        sample = np.sort(flat)[idx]
    else:
        sample = flat

    diffs = np.abs(sample[:, None] - sample[None, :])
    circ_dists = np.minimum(diffs, 360.0 - diffs)
    sums = circ_dists.sum(axis=1)
    return float(sample[int(np.argmin(sums))])


def _circular_mad_degrees(angles_deg: np.ndarray, center_deg: float) -> float:
    """Median absolute circular deviation around center_deg in [0, 180]."""
    flat = np.mod(angles_deg.astype(np.float64).ravel(), 360.0)
    if flat.size == 0:
        return 0.0
    diffs = np.abs(flat - center_deg)
    circ_dists = np.minimum(diffs, 360.0 - diffs)
    return float(np.median(circ_dists))


def _channel_stats(values: np.ndarray) -> Dict[str, float]:
    """Compute robust median + dispersion statistics (IQR, MAD, std, mean)."""
    flat = values.astype(np.float64).ravel()
    median = float(np.median(flat))
    q25, q75 = np.percentile(flat, [25, 75])
    iqr = float(q75 - q25)
    mad = float(np.median(np.abs(flat - median)))
    std = float(np.std(flat))
    mean = float(np.mean(flat))
    return {
        "median": round(median, 3),
        "iqr": round(iqr, 3),
        "mad": round(mad, 3),
        "std": round(std, 3),
        "mean": round(mean, 3),
    }


def _median_lab_to_hex(l_val: float, a_val: float, b_val: float) -> str:
    """Convert median CIE L*a*b* to approximate sRGB hex purely for UI swatch rendering."""
    lab_px = np.array([[[l_val, a_val, b_val]]], dtype=np.float32)
    bgr_px = cv2.cvtColor(lab_px, cv2.COLOR_LAB2BGR)
    bgr_u8 = np.clip(np.round(bgr_px[0, 0] * 255.0), 0, 255).astype(np.uint8)
    b_ch, g_ch, r_ch = int(bgr_u8[0]), int(bgr_u8[1]), int(bgr_u8[2])
    return f"#{r_ch:02X}{g_ch:02X}{b_ch:02X}"


def crop_interior_roi(
    pad_bgr: np.ndarray,
    border_margin_ratio: float = 0.18,
) -> Tuple[np.ndarray, Dict[str, int]]:
    """Trim pad borders to exclude housing edges, shadows, and background pixels."""
    if pad_bgr is None or pad_bgr.size == 0 or pad_bgr.ndim != 3 or pad_bgr.shape[2] != 3:
        raise ValueError("Invalid pad image array: expected non-empty HxWx3 BGR image.")

    h, w = pad_bgr.shape[:2]
    if h < 4 or w < 4:
        raise ValueError(f"Pad image too small ({w}x{h}) for border-excluded colour sampling.")

    margin_ratio = max(0.0, min(0.40, float(border_margin_ratio)))
    margin_y = int(round(h * margin_ratio))
    margin_x = int(round(w * margin_ratio))

    # Guarantee at least a 2x2 interior region
    if (h - 2 * margin_y) < 2:
        margin_y = max(0, (h - 2) // 2)
    if (w - 2 * margin_x) < 2:
        margin_x = max(0, (w - 2) // 2)

    interior = pad_bgr[margin_y : h - margin_y, margin_x : w - margin_x]
    stats = {
        "crop_width": int(w),
        "crop_height": int(h),
        "interior_width": int(interior.shape[1]),
        "interior_height": int(interior.shape[0]),
        "pixel_count_total": int(w * h),
        "pixel_count_interior": int(interior.shape[0] * interior.shape[1]),
    }
    return interior, stats


def extract_pad_colour_features(
    pad_bgr: np.ndarray,
    border_margin_ratio: float = 0.18,
) -> Dict:
    """Extract robust LAB and HSV colour statistics from a cropped reagent pad BGR image."""
    interior_bgr, roi_stats = crop_interior_roi(pad_bgr, border_margin_ratio=border_margin_ratio)

    bgr_f32 = interior_bgr.astype(np.float32) / 255.0
    lab_f32 = cv2.cvtColor(bgr_f32, cv2.COLOR_BGR2LAB)
    hsv_f32 = cv2.cvtColor(bgr_f32, cv2.COLOR_BGR2HSV)

    # Reshape into pixel lists
    lab_pixels = lab_f32.reshape(-1, 3)
    hsv_pixels = hsv_f32.reshape(-1, 3)

    # Conservative specular-glare pixel exclusion only when >=50% of interior remains
    # (prevents discarding genuinely pale/bright reagent pads).
    h_deg = hsv_pixels[:, 0]
    s_pct = hsv_pixels[:, 1] * 100.0
    v_pct = hsv_pixels[:, 2] * 100.0
    specular_mask = (v_pct >= 99.0) & (s_pct <= 4.0)
    keep_mask = ~specular_mask

    if int(np.sum(keep_mask)) >= max(4, int(0.5 * lab_pixels.shape[0])):
        used_lab = lab_pixels[keep_mask]
        used_h = h_deg[keep_mask]
        used_s = s_pct[keep_mask]
        used_v = v_pct[keep_mask]
        excluded_outliers = int(np.sum(specular_mask))
    else:
        used_lab = lab_pixels
        used_h = h_deg
        used_s = s_pct
        used_v = v_pct
        excluded_outliers = 0

    l_stats = _channel_stats(used_lab[:, 0])
    a_stats = _channel_stats(used_lab[:, 1])
    b_stats = _channel_stats(used_lab[:, 2])

    h_med = round(_circular_median_degrees(used_h), 3)
    h_cmad = round(_circular_mad_degrees(used_h, h_med), 3)
    s_stats = _channel_stats(used_s)
    v_stats = _channel_stats(used_v)

    lab_features = {
        "median_l": l_stats["median"],
        "median_a": a_stats["median"],
        "median_b": b_stats["median"],
        "iqr_l": l_stats["iqr"],
        "iqr_a": a_stats["iqr"],
        "iqr_b": b_stats["iqr"],
        "mad_l": l_stats["mad"],
        "mad_a": a_stats["mad"],
        "mad_b": b_stats["mad"],
        "std_l": l_stats["std"],
        "std_a": a_stats["std"],
        "std_b": b_stats["std"],
        "mean_l": l_stats["mean"],
        "mean_a": a_stats["mean"],
        "mean_b": b_stats["mean"],
    }

    hsv_features = {
        "median_h": h_med,
        "median_s": s_stats["median"],
        "median_v": v_stats["median"],
        "circular_mad_h": h_cmad,
        "iqr_s": s_stats["iqr"],
        "iqr_v": v_stats["iqr"],
        "mad_s": s_stats["mad"],
        "mad_v": v_stats["mad"],
        "std_s": s_stats["std"],
        "std_v": v_stats["std"],
        "mean_s": s_stats["mean"],
        "mean_v": v_stats["mean"],
    }

    sampling_stats = {
        **roi_stats,
        "border_margin_ratio": round(float(border_margin_ratio), 3),
        "pixel_count_used": int(used_lab.shape[0]),
        "outlier_pixels_excluded": excluded_outliers,
        "colour_space_notes": "CIE L*a*b* (L*: 0–100, a*/b*: -127–127); HSV (H: 0–360° circular, S/V: 0–100%).",
    }

    return {
        "lab_features": lab_features,
        "hsv_features": hsv_features,
        "sampling_stats": sampling_stats,
        "hex_preview": _median_lab_to_hex(
            lab_features["median_l"],
            lab_features["median_a"],
            lab_features["median_b"],
        ),
    }


def extract_pad_features_from_file(
    crop_path: str | Path,
    border_margin_ratio: float = 0.18,
) -> Dict:
    """Load a cropped pad image read-only and extract robust LAB & HSV colour features."""
    path = Path(crop_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Cropped pad image not found: {path}")

    pad_bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if pad_bgr is None or pad_bgr.size == 0:
        raise ValueError(f"Unable to decode cropped pad image: {path}")

    return extract_pad_colour_features(pad_bgr, border_margin_ratio=border_margin_ratio)
