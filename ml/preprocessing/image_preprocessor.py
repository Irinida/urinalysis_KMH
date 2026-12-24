"""Module A — OpenCV Image Preprocessing & Measurement Extraction.

Always operates on an in-memory working copy. Original uploaded files on disk
are opened read-only and never modified or overwritten.
"""

from pathlib import Path
from typing import Dict, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

from ml.preprocessing.config import QualityThresholds


def load_image_working_copy(image_path: str | Path) -> Tuple[np.ndarray, Dict]:
    """Load an image read-only with EXIF orientation correction into a BGR numpy copy."""
    path = Path(image_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Image file not found: {path}")

    with Image.open(path) as pil_img:
        exif_orientation = 1
        try:
            exif = pil_img.getexif()
            if exif:
                exif_orientation = int(exif.get(274, 1))
        except Exception:
            exif_orientation = 1

        oriented = ImageOps.exif_transpose(pil_img)
        rgb = oriented.convert("RGB")
        rgb_array = np.array(rgb, copy=True)

    bgr = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2BGR)
    height, width = bgr.shape[:2]
    info = {
        "original_width": int(width),
        "original_height": int(height),
        "exif_orientation_tag": exif_orientation,
        "orientation_applied": exif_orientation != 1,
        "aspect_ratio": round(width / height, 4) if height else 0.0,
        "image_orientation": (
            "landscape" if width > height else "portrait" if height > width else "square"
        ),
    }
    return bgr, info


def resize_working_copy(image: np.ndarray, max_dim: int = 1280) -> Tuple[np.ndarray, Dict]:
    """Resize a working copy preserving aspect ratio if larger than max_dim."""
    height, width = image.shape[:2]
    longest = max(height, width)
    if longest <= max_dim or longest == 0:
        return image.copy(), {
            "working_width": int(width),
            "working_height": int(height),
            "scale_factor": 1.0,
            "resized": False,
        }

    scale = max_dim / float(longest)
    new_w = max(1, int(round(width * scale)))
    new_h = max(1, int(round(height * scale)))
    resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
    return resized, {
        "working_width": int(new_w),
        "working_height": int(new_h),
        "scale_factor": round(scale, 6),
        "resized": True,
    }


def normalize_for_processing(image: np.ndarray) -> np.ndarray:
    """Create a separate CLAHE-normalized copy (in LAB L-channel) for heuristic inspection.

    Never used to alter stored original images or replace raw colour values for future ML.
    """
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_norm = clahe.apply(l_chan)
    merged = cv2.merge((l_norm, a_chan, b_chan))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def compute_blur_metric(image: np.ndarray) -> float:
    """Compute Laplacian variance as a relative sharpness proxy."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return round(variance, 3)


def compute_brightness_metrics(image: np.ndarray) -> Dict[str, float]:
    """Compute grayscale brightness and dark/bright pixel ratios."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    mean_luma = float(np.mean(gray))
    std_luma = float(np.std(gray))
    dark_ratio = float(np.mean(gray < 35))
    bright_ratio = float(np.mean(gray > 240))
    return {
        "mean_brightness": round(mean_luma, 3),
        "brightness_std": round(std_luma, 3),
        "dark_pixel_ratio": round(dark_ratio, 4),
        "bright_pixel_ratio": round(bright_ratio, 4),
    }


def compute_glare_metrics(image: np.ndarray, thresholds: QualityThresholds) -> Dict[str, float]:
    """Estimate specular highlight (glare) fraction using high-V / low-S HSV pixels."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    _h, s_chan, v_chan = cv2.split(hsv)
    glare_mask = (v_chan >= thresholds.glare_value_min) & (s_chan <= thresholds.glare_saturation_max)
    glare_ratio = float(np.mean(glare_mask))
    return {
        "glare_pixel_ratio": round(glare_ratio, 4),
    }


def _find_best_strip_candidate(
    contours,
    img_w: int,
    img_h: int,
    thresholds: QualityThresholds,
) -> Optional[Dict]:
    total_area = float(max(1, img_h * img_w))
    best_candidate: Optional[Dict] = None
    best_score = -1.0

    for contour in contours:
        area = float(cv2.contourArea(contour))
        area_ratio = area / total_area
        if area_ratio < thresholds.min_strip_area_ratio or area_ratio > 0.90:
            continue

        rect = cv2.minAreaRect(contour)
        (_cx, _cy), (rw, rh), angle = rect
        short_side = min(rw, rh)
        long_side = max(rw, rh)
        if short_side < 1.0:
            continue
        aspect = long_side / short_side

        if aspect < thresholds.min_strip_aspect_ratio:
            continue

        x, y, bw, bh = cv2.boundingRect(contour)
        norm_angle = abs(angle) % 90.0
        skew_deg = min(norm_angle, 90.0 - norm_angle)

        margin = thresholds.obstruction_border_margin_px
        touches_border = (
            x <= margin
            or y <= margin
            or (x + bw) >= (img_w - margin)
            or (y + bh) >= (img_h - margin)
        )

        score = area_ratio * min(aspect, 10.0)
        if score > best_score:
            best_score = score
            best_candidate = {
                "strip_region_detected": True,
                "bbox": [int(x), int(y), int(x + bw), int(y + bh)],
                "area_ratio": round(area_ratio, 4),
                "aspect_ratio": round(aspect, 3),
                "alignment_skew_deg": round(float(skew_deg), 2),
                "touches_frame_border": bool(touches_border),
                "candidate_orientation": "horizontal" if bw >= bh else "vertical",
            }

    return best_candidate


def localize_strip_region(
    image: np.ndarray,
    thresholds: QualityThresholds,
) -> Dict:
    """Heuristic OpenCV strip-region localisation (Canny + Otsu fallback).

    This estimates whether an elongated reagent-strip-like region is visible and
    its approximate alignment skew. It is NOT a substitute for YOLOv8 pad detection.
    """
    working_norm = normalize_for_processing(image)
    gray = cv2.cvtColor(working_norm, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 40, 140)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)

    img_h, img_w = image.shape[:2]
    edge_contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best_candidate = _find_best_strip_candidate(edge_contours, img_w, img_h, thresholds)

    # Fallback: Otsu foreground segmentation detects strips truncated at frame edges
    # where Canny edge contours remain open along the image boundary.
    if best_candidate is None:
        _, otsu = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        if float(np.mean(otsu == 255)) > 0.5:
            otsu = cv2.bitwise_not(otsu)
        otsu_closed = cv2.morphologyEx(otsu, cv2.MORPH_CLOSE, kernel)
        otsu_contours, _ = cv2.findContours(otsu_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best_candidate = _find_best_strip_candidate(otsu_contours, img_w, img_h, thresholds)

    if best_candidate is None:
        return {
            "strip_region_detected": False,
            "bbox": None,
            "area_ratio": 0.0,
            "aspect_ratio": 0.0,
            "alignment_skew_deg": None,
            "touches_frame_border": False,
            "candidate_orientation": None,
        }

    return best_candidate


def preprocess_and_measure(
    image_path: str | Path,
    thresholds: QualityThresholds | None = None,
    max_working_dim: int = 1280,
) -> Tuple[np.ndarray, np.ndarray, Dict]:
    """Run full Module A preprocessing and return (original_bgr, working_bgr, metrics_dict)."""
    cfg = thresholds or QualityThresholds()
    original_bgr, load_info = load_image_working_copy(image_path)
    working_bgr, resize_info = resize_working_copy(original_bgr, max_dim=max_working_dim)

    blur_var = compute_blur_metric(working_bgr)
    brightness = compute_brightness_metrics(working_bgr)
    glare = compute_glare_metrics(working_bgr, cfg)
    strip_loc = localize_strip_region(working_bgr, cfg)

    metrics = {
        **load_info,
        **resize_info,
        "blur_laplacian_var": blur_var,
        **brightness,
        **glare,
        "strip_localization": strip_loc,
    }
    return original_bgr, working_bgr, metrics
