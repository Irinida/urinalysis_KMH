"""Service for pad-level LAB/HSV colour feature extraction and baseline referencing.

Guarantees:
- Independent of any prediction model.
- Reads cropped pad PNGs strictly from data/exports/vision/{image_id}/pads/.
- Never modifies original uploaded images.
- Never generates fake baseline features or compares images from different strips.
- Never applies clinical thresholds or medical interpretations.
"""

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import PROJECT_ROOT, get_settings
from app.core.exceptions import AppError
from app.models.entities import ImageRecord, Sample
from app.models.foundation import AuditLog
from app.schemas.features import (
    ImageFeatureExtractionResponse,
    SampleFeaturesResponse,
)
from app.services.image_storage_service import validate_safe_sample_id
from app.services.vision_service import get_vision_results

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.features.baseline_comparison import compare_pad_features
from ml.features.colour_extractor import (
    FEATURE_PROCESSING_VERSION,
    extract_pad_features_from_file,
)

logger = logging.getLogger(__name__)


def _features_root() -> Path:
    root = (get_settings().resolved_exports_dir / "features").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sample_features_dir(sample_id: str) -> Path:
    safe_sample_id = validate_safe_sample_id(sample_id)
    root = _features_root()
    target = (root / safe_sample_id).resolve()
    if not target.is_relative_to(root):
        raise AppError("Invalid feature storage path.", status_code=400, code="INVALID_PATH")
    target.mkdir(parents=True, exist_ok=True)
    return target


def _find_matching_baseline_features(sample_id: str, strip_id: str) -> Optional[Dict]:
    """Return most recent baseline feature extraction JSON for the EXACT same sample & strip."""
    sample_dir = _sample_features_dir(sample_id)
    candidates: List[Dict] = []

    for path in sample_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if (
            data.get("sample_id") == sample_id
            and data.get("strip_id") == strip_id
            and data.get("capture_stage") == "baseline"
            and data.get("extraction_status") == "extracted"
            and data.get("pad_features")
        ):
            candidates.append(data)

    if not candidates:
        return None

    candidates.sort(key=lambda item: item.get("extracted_at", ""), reverse=True)
    return candidates[0]


def _resolve_crop_file(crop_path: str, image_id: str) -> Path:
    vision_dir = (get_settings().resolved_exports_dir / "vision" / image_id).resolve()
    candidate = Path(crop_path)
    resolved = candidate.resolve() if candidate.is_absolute() else (PROJECT_ROOT / candidate).resolve()
    if not resolved.is_relative_to(vision_dir):
        raise AppError("Cropped pad path escapes vision export directory.", status_code=400, code="INVALID_PATH")
    if not resolved.exists() or not resolved.is_file():
        raise AppError(f"Cropped pad image missing: {crop_path}", status_code=404, code="CROP_NOT_FOUND")
    return resolved


def extract_features_for_image(
    db: Session,
    image_id: str,
    border_margin_ratio: float = 0.18,
) -> ImageFeatureExtractionResponse:
    """Extract LAB/HSV pad features for an analyzed image and pair with same-strip baseline if present."""
    normalized_id = image_id.strip().upper()
    record = db.scalars(
        select(ImageRecord)
        .where(ImageRecord.image_id == normalized_id)
        .options(selectinload(ImageRecord.strip))
    ).first()
    if record is None:
        raise AppError(f"Image '{image_id}' was not found.", status_code=404, code="IMAGE_NOT_FOUND")

    sample_id = record.strip.sample_id
    strip_id = record.strip_id

    # Require vision analysis first (returns 404 if not yet run)
    try:
        vision_res = get_vision_results(normalized_id)
    except AppError as exc:
        if exc.code == "VISION_RESULT_NOT_FOUND":
            raise AppError(
                f"Vision analysis must be run before feature extraction for '{normalized_id}'.",
                status_code=400,
                code="VISION_ANALYSIS_REQUIRED",
            ) from exc
        raise

    extracted_at = datetime.now(timezone.utc)

    # Honest handling when no pads were detected (e.g. model_not_configured)
    if not vision_res.cropped_pads:
        payload = {
            "sample_id": sample_id,
            "strip_id": strip_id,
            "image_id": normalized_id,
            "capture_stage": record.capture_stage,
            "original_image_url": f"/api/images/{normalized_id}/file",
            "extraction_status": "no_detected_pads",
            "processing_version": FEATURE_PROCESSING_VERSION,
            "extracted_at": extracted_at.isoformat(),
            "pad_count": 0,
            "baseline_available": False,
            "baseline_image_id": None,
            "paired_pad_count": 0,
            "pad_features": [],
            "message": (
                "No detected pad crops are available for this image "
                f"(detection_status={vision_res.detection.detection_status}). "
                "No features or fake baseline values were generated."
            ),
        }
        out_file = _sample_features_dir(sample_id) / f"{normalized_id}.json"
        out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return ImageFeatureExtractionResponse.model_validate(payload)

    # Look up matching baseline feature set strictly on same sample_id + strip_id
    baseline_data = None
    baseline_by_pad: Dict[int, Dict] = {}
    if record.capture_stage == "reacted":
        baseline_data = _find_matching_baseline_features(sample_id, strip_id)
        if baseline_data:
            for bpad in baseline_data.get("pad_features", []):
                baseline_by_pad[int(bpad["pad_index"])] = bpad

    pad_features: List[Dict] = []
    paired_count = 0

    for crop in vision_res.cropped_pads:
        crop_abs = _resolve_crop_file(crop.crop_path, normalized_id)
        try:
            feats = extract_pad_features_from_file(crop_abs, border_margin_ratio=border_margin_ratio)
        except Exception as exc:
            raise AppError(
                f"Failed to extract colour features from pad {crop.pad_index}: {exc}",
                status_code=400,
                code="FEATURE_EXTRACTION_ERROR",
            ) from exc

        baseline_available = False
        baseline_image_id = None
        baseline_pad_index = None
        baseline_hex = None
        baseline_lab = None
        baseline_hsv = None
        color_diff = None
        comp_status = "baseline_unavailable"
        comp_note: Optional[str] = None

        if record.capture_stage == "baseline":
            baseline_available = True
            baseline_image_id = normalized_id
            baseline_pad_index = crop.pad_index
            comp_status = "is_baseline_reference"
            comp_note = "Reference baseline pad feature set."
        elif baseline_data is not None:
            matched_bpad = baseline_by_pad.get(int(crop.pad_index))
            if matched_bpad is None:
                comp_status = "pad_mismatch"
                comp_note = f"No matching baseline pad found for pad index {crop.pad_index}."
            else:
                try:
                    color_diff = compare_pad_features(
                        baseline_strip_id=matched_bpad["strip_id"],
                        reacted_strip_id=strip_id,
                        baseline_pad_index=int(matched_bpad["pad_index"]),
                        reacted_pad_index=int(crop.pad_index),
                        baseline_lab=matched_bpad["lab_features"],
                        baseline_hsv=matched_bpad["hsv_features"],
                        reacted_lab=feats["lab_features"],
                        reacted_hsv=feats["hsv_features"],
                        baseline_label=matched_bpad.get("class_label"),
                        reacted_label=crop.class_label,
                    )
                    baseline_available = True
                    baseline_image_id = baseline_data["image_id"]
                    baseline_pad_index = int(matched_bpad["pad_index"])
                    baseline_hex = matched_bpad.get("hex_preview")
                    baseline_lab = matched_bpad["lab_features"]
                    baseline_hsv = matched_bpad["hsv_features"]
                    comp_status = "paired_with_baseline"
                    paired_count += 1
                except ValueError as exc:
                    comp_status = "pad_mismatch"
                    comp_note = str(exc)
        else:
            comp_status = "baseline_unavailable"
            comp_note = "No extracted baseline image available for this strip."

        pad_features.append(
            {
                "sample_id": sample_id,
                "strip_id": strip_id,
                "image_id": normalized_id,
                "pad_index": int(crop.pad_index),
                "class_label": crop.class_label,
                "crop_url": crop.crop_url,
                "hex_preview": feats["hex_preview"],
                "lab_features": feats["lab_features"],
                "hsv_features": feats["hsv_features"],
                "sampling_stats": feats["sampling_stats"],
                "baseline_available": baseline_available,
                "baseline_image_id": baseline_image_id,
                "baseline_pad_index": baseline_pad_index,
                "baseline_hex_preview": baseline_hex,
                "baseline_lab_features": baseline_lab,
                "baseline_hsv_features": baseline_hsv,
                "color_difference": color_diff,
                "comparison_status": comp_status,
                "comparison_note": comp_note,
                "processing_version": FEATURE_PROCESSING_VERSION,
            }
        )

    if record.capture_stage == "baseline":
        message = f"Extracted baseline LAB/HSV features for {len(pad_features)} pad(s)."
        top_baseline_available = True
        top_baseline_id = normalized_id
    elif baseline_data is not None:
        message = (
            f"Extracted LAB/HSV features for {len(pad_features)} pad(s); "
            f"paired {paired_count} pad(s) against baseline {baseline_data['image_id']}."
        )
        top_baseline_available = paired_count > 0
        top_baseline_id = baseline_data["image_id"]
    else:
        message = (
            f"Extracted LAB/HSV features for {len(pad_features)} reacted pad(s). "
            "Baseline comparison marked unavailable (no baseline features for this strip)."
        )
        top_baseline_available = False
        top_baseline_id = None

    payload = {
        "sample_id": sample_id,
        "strip_id": strip_id,
        "image_id": normalized_id,
        "capture_stage": record.capture_stage,
        "original_image_url": f"/api/images/{normalized_id}/file",
        "extraction_status": "extracted",
        "processing_version": FEATURE_PROCESSING_VERSION,
        "extracted_at": extracted_at.isoformat(),
        "pad_count": len(pad_features),
        "baseline_available": top_baseline_available,
        "baseline_image_id": top_baseline_id,
        "paired_pad_count": paired_count,
        "pad_features": pad_features,
        "message": message,
    }

    out_file = _sample_features_dir(sample_id) / f"{normalized_id}.json"
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    try:
        db.add(
            AuditLog(
                action="FEATURES_EXTRACTED",
                entity_type="sample",
                entity_id=sample_id,
                actor="system_features",
                details=(
                    f"Extracted colour features for {record.capture_stage} image {normalized_id} "
                    f"(pads={len(pad_features)}, paired={paired_count}, v={FEATURE_PROCESSING_VERSION})."
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return ImageFeatureExtractionResponse.model_validate(payload)


def get_sample_features(db: Session, sample_id: str) -> SampleFeaturesResponse:
    """Return all stored pad-level colour feature sets linked to a coded sample ID."""
    safe_sample_id = validate_safe_sample_id(sample_id)
    sample = db.scalars(select(Sample).where(Sample.sample_id == safe_sample_id)).first()
    if sample is None:
        raise AppError(f"Sample '{sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    sample_dir = _sample_features_dir(safe_sample_id)
    items: List[ImageFeatureExtractionResponse] = []

    for path in sorted(sample_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            items.append(ImageFeatureExtractionResponse.model_validate(data))
        except Exception as exc:
            logger.warning("Skipping unreadable feature file %s: %s", path, exc)

    items.sort(key=lambda i: i.extracted_at, reverse=True)
    baseline_count = sum(1 for i in items if i.capture_stage == "baseline")
    reacted_count = sum(1 for i in items if i.capture_stage == "reacted")
    total_pads = sum(i.pad_count for i in items)
    total_paired = sum(i.paired_pad_count for i in items)

    return SampleFeaturesResponse(
        sample_id=safe_sample_id,
        total_images=len(items),
        baseline_image_count=baseline_count,
        reacted_image_count=reacted_count,
        total_pads_extracted=total_pads,
        paired_pad_count=total_paired,
        items=items,
    )
