"""Service integrating OpenCV preprocessing/IQA, YOLOv8 pad detection, and pad extraction.

Guarantees:
- Never modifies original uploaded files under data/uploads/.
- Writes working visualizations and cropped pads strictly under data/exports/vision/{image_id}/.
- Never fabricates detections when data/models/best.pt is missing.
- Never generates urine parameter predictions at this stage.
"""

import json
import logging
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Tuple

import cv2
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import PROJECT_ROOT, get_settings
from app.core.exceptions import AppError
from app.models.entities import ImageRecord, QualityEvent
from app.models.foundation import AuditLog
from app.schemas.vision import VisionAnalysisResponse
from app.services.image_storage_service import resolve_within_upload_root

# Ensure repository-level `ml` package is importable regardless of launch cwd
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.detection.pad_detector import YoloPadDetector, draw_detections_on_copy
from ml.detection.pad_extractor import extract_detected_pads
from ml.preprocessing.config import QualityThresholds
from ml.preprocessing.image_preprocessor import compute_blur_metric, preprocess_and_measure
from ml.preprocessing.quality_assessment import assess_image_quality

logger = logging.getLogger(__name__)


def _vision_root() -> Path:
    root = (get_settings().resolved_exports_dir / "vision").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _image_export_dir(image_id: str) -> Path:
    safe_id = image_id.strip().upper()
    if ".." in safe_id or "/" in safe_id or "\\" in safe_id:
        raise AppError("Invalid image identifier.", status_code=400, code="INVALID_IMAGE_ID")
    root = _vision_root()
    target = (root / safe_id).resolve()
    if not target.is_relative_to(root):
        raise AppError("Invalid export path.", status_code=400, code="INVALID_PATH")
    target.mkdir(parents=True, exist_ok=True)
    return target


def _build_thresholds() -> QualityThresholds:
    settings = get_settings()
    return QualityThresholds(
        min_width_px=settings.iqa_min_width_px,
        min_height_px=settings.iqa_min_height_px,
        blur_laplacian_min=settings.iqa_blur_laplacian_min,
        brightness_min=settings.iqa_brightness_min,
        brightness_max=settings.iqa_brightness_max,
        dark_pixel_ratio_max=settings.iqa_dark_pixel_ratio_max,
        bright_pixel_ratio_max=settings.iqa_bright_pixel_ratio_max,
        glare_ratio_max=settings.iqa_glare_ratio_max,
        min_strip_area_ratio=settings.iqa_min_strip_area_ratio,
        max_alignment_skew_deg=settings.iqa_max_alignment_skew_deg,
        calibrated=False,
    )


def _generate_event_id() -> str:
    today_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"QE-{today_tag}-{secrets.token_hex(3).upper()}"


def run_vision_analysis(db: Session, image_id: str) -> VisionAnalysisResponse:
    """Execute Module A–D pipeline on an uploaded strip image and persist results."""
    normalized_id = image_id.strip().upper()
    record = db.scalars(
        select(ImageRecord)
        .where(ImageRecord.image_id == normalized_id)
        .options(selectinload(ImageRecord.strip))
    ).first()
    if record is None:
        raise AppError(f"Image '{image_id}' was not found.", status_code=404, code="IMAGE_NOT_FOUND")

    sample_id = record.strip.sample_id
    image_path = resolve_within_upload_root(record.image_path)
    if not image_path.exists() or not image_path.is_file():
        raise AppError(
            f"Original image file for '{normalized_id}' is missing from storage.",
            status_code=404,
            code="IMAGE_FILE_MISSING",
        )

    thresholds = _build_thresholds()

    # Module A — OpenCV preprocessing (read-only load, separate working copy)
    try:
        original_bgr, working_bgr, metrics = preprocess_and_measure(image_path, thresholds=thresholds)
    except Exception as exc:
        logger.exception("Preprocessing failed for image %s", normalized_id)
        raise AppError(
            f"Image preprocessing failed: {exc}",
            status_code=500,
            code="PREPROCESSING_ERROR",
        ) from exc

    # Module B — Initial full-frame Image Quality Assessment (uncalibrated thresholds, quality_score=None)
    quality = assess_image_quality(metrics, thresholds=thresholds)

    # Module C — YOLOv8 pad detection (strictly loads data/models/best.pt if present)
    settings = get_settings()
    model_path = settings.resolved_models_dir / settings.yolo_model_filename
    detector = YoloPadDetector(
        model_path=model_path,
        conf_threshold=settings.yolo_conf_threshold,
        iou_threshold=settings.yolo_iou_threshold,
        allow_compensation_pad=True,
    )
    detection = detector.detect(
        image_bgr=working_bgr,
        sample_id=sample_id,
        image_id=normalized_id,
        scale_factor=float(metrics.get("scale_factor", 1.0)),
    )

    # Refine blur assessment on the detected strip region so bokeh backgrounds do not
    # trigger false BLUR_DETECTED flags (while keeping whole-image blur recorded transparently).
    if detection["detections"]:
        scale = float(metrics.get("scale_factor", 1.0)) or 1.0
        wh, ww = working_bgr.shape[:2]
        pad_margin = int(round(20 * scale))
        sx1 = max(0, int(min(d["bbox"][0] * scale for d in detection["detections"])) - pad_margin)
        sy1 = max(0, int(min(d["bbox"][1] * scale for d in detection["detections"])) - pad_margin)
        sx2 = min(ww, int(max(d["bbox"][2] * scale for d in detection["detections"])) + pad_margin)
        sy2 = min(wh, int(max(d["bbox"][3] * scale for d in detection["detections"])) + pad_margin)
        strip_crop = working_bgr[sy1:sy2, sx1:sx2]
        if strip_crop.size > 0 and strip_crop.shape[0] >= 8 and strip_crop.shape[1] >= 8:
            strip_blur_var = compute_blur_metric(strip_crop)
            metrics["blur_laplacian_var_whole_image"] = metrics["blur_laplacian_var"]
            metrics["blur_laplacian_var_strip_region"] = strip_blur_var
            metrics["blur_laplacian_var"] = strip_blur_var
            metrics["blur_measurement_region"] = "detected_strip_region"
            quality = assess_image_quality(metrics, thresholds=thresholds)

    export_dir = _image_export_dir(normalized_id)
    annotated_url = None
    cropped_pads = []

    # Save annotated copy ONLY if real detections were produced (never modify original image)
    if detection["detections"]:
        annotated_bgr = draw_detections_on_copy(original_bgr, detection["detections"])
        annotated_file = export_dir / "annotated.png"
        cv2.imwrite(str(annotated_file), annotated_bgr)
        annotated_url = f"/api/vision/artifacts/{normalized_id}/annotated.png"

        # Module D — Crop each detected pad separately
        pads_dir = export_dir / "pads"
        raw_crops = extract_detected_pads(
            original_bgr=original_bgr,
            detections=detection["detections"],
            output_dir=pads_dir,
            relative_to=PROJECT_ROOT,
        )
        for crop in raw_crops:
            crop_name = Path(crop["crop_path"]).name
            cropped_pads.append(
                {
                    **crop,
                    "crop_url": f"/api/vision/artifacts/{normalized_id}/pads/{crop_name}",
                }
            )

    analyzed_at = datetime.now(timezone.utc)
    response_payload = {
        "sample_id": sample_id,
        "strip_id": record.strip_id,
        "image_id": normalized_id,
        "capture_stage": record.capture_stage,
        "analyzed_at": analyzed_at.isoformat(),
        "quality_assessment": quality,
        "detection": detection,
        "cropped_pads": cropped_pads,
        "annotated_image_url": annotated_url,
        "original_image_url": f"/api/images/{normalized_id}/file",
        "original_image_preserved": True,
        "disclaimer": (
            "No urine parameter predictions are generated at this stage. "
            "Quality thresholds are uncalibrated engineering defaults requiring experimental calibration."
        ),
    }

    # Persist analysis artifact to disk
    result_file = export_dir / "analysis.json"
    result_file.write_text(json.dumps(response_payload, indent=2), encoding="utf-8")

    # Persist status, optional QualityEvent, and audit log inside SQLite transaction
    try:
        record.image_status = "quality_pass" if quality["quality_status"] == "pass" else "quality_review"

        if quality["quality_status"] == "review":
            review_flags = [f for f in quality["quality_flags"] if f != "ORIENTATION_CORRECTED_FROM_EXIF"]
            db.add(
                QualityEvent(
                    event_id=_generate_event_id(),
                    sample_id=sample_id,
                    event_type="image_quality_review",
                    description=(
                        f"Image {normalized_id} ({record.capture_stage}) flagged for review: "
                        f"{', '.join(review_flags)}."
                    ),
                )
            )

        db.add(
            AuditLog(
                action="VISION_ANALYZED",
                entity_type="sample",
                entity_id=sample_id,
                actor="system_vision",
                details=(
                    f"Analyzed {record.capture_stage} image {normalized_id}: "
                    f"quality={quality['quality_status']} (flags={len(quality['quality_flags'])}), "
                    f"detection={detection['detection_status']} (pads={detection['detected_pad_count']})."
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return VisionAnalysisResponse.model_validate(response_payload)


def get_vision_results(image_id: str) -> VisionAnalysisResponse:
    """Load persisted vision analysis JSON for an image ID."""
    normalized_id = image_id.strip().upper()
    if ".." in normalized_id or "/" in normalized_id or "\\" in normalized_id:
        raise AppError("Invalid image identifier.", status_code=400, code="INVALID_IMAGE_ID")

    root = _vision_root()
    result_file = (root / normalized_id / "analysis.json").resolve()
    if not result_file.is_relative_to(root) or not result_file.exists():
        raise AppError(
            f"No vision analysis result found for image '{image_id}'. Run POST /api/vision/analyze/{image_id} first.",
            status_code=404,
            code="VISION_RESULT_NOT_FOUND",
        )

    data = json.loads(result_file.read_text(encoding="utf-8"))
    return VisionAnalysisResponse.model_validate(data)


def resolve_vision_artifact_path(image_id: str, artifact_rel_path: str) -> Tuple[Path, str]:
    """Safely resolve annotated or cropped pad PNG inside data/exports/vision/{image_id}/."""
    normalized_id = image_id.strip().upper()
    if ".." in normalized_id or "/" in normalized_id or "\\" in normalized_id:
        raise AppError("Invalid image identifier.", status_code=400, code="INVALID_IMAGE_ID")
    if ".." in artifact_rel_path or artifact_rel_path.startswith("/") or "\\" in artifact_rel_path:
        raise AppError("Invalid artifact path.", status_code=400, code="INVALID_PATH")

    base_dir = (_vision_root() / normalized_id).resolve()
    target = (base_dir / artifact_rel_path).resolve()
    if not target.is_relative_to(base_dir) or not target.exists() or not target.is_file():
        raise AppError("Vision artifact not found.", status_code=404, code="ARTIFACT_NOT_FOUND")
    if target.suffix.lower() != ".png":
        raise AppError("Unsupported artifact type.", status_code=400, code="INVALID_ARTIFACT_TYPE")
    return target, "image/png"
