"""Service gathering live sample pipeline artifacts and invoking the Quality-Gated Decision Engine."""

import json
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import PROJECT_ROOT, get_settings
from app.core.exceptions import AppError
from app.models.entities import ImageRecord, QualityEvent, Sample, StripRecord
from app.models.foundation import AuditLog
from app.schemas.decision import DecisionResponse
from app.services.analyser_service import get_validation_records_for_sample
from app.services.feature_service import get_sample_features
from app.services.image_storage_service import validate_safe_sample_id
from app.services.prediction_service import get_latest_sample_prediction
from app.services.vision_service import get_vision_results

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.validation.decision_engine import DecisionRuleConfig, evaluate_result_decision


def _decisions_root() -> Path:
    root = (get_settings().resolved_exports_dir / "decisions").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _generate_event_id() -> str:
    tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"QE-{tag}-{secrets.token_hex(3).upper()}"


def evaluate_sample_decision(
    db: Session,
    sample_id: str,
    config: Optional[DecisionRuleConfig] = None,
) -> DecisionResponse:
    """Gather all pipeline states for sample_id, evaluate decision rules, and persist record."""
    safe_sample_id = validate_safe_sample_id(sample_id)
    sample = db.scalars(
        select(Sample)
        .where(Sample.sample_id == safe_sample_id)
        .options(selectinload(Sample.strips).selectinload(StripRecord.images))
    ).first()
    if sample is None:
        raise AppError(f"Sample '{sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    identity_verified = bool(
        sample.sample_id
        and len(sample.strips) > 0
        and sample.strips[0].lot_number
        and sample.strips[0].expiry_date
    )

    all_images = [img for strip in sample.strips for img in strip.images]
    has_images = len(all_images) > 0

    # Prefer latest reacted image for analysis; fall back to latest image overall
    reacted_images = [img for img in all_images if img.capture_stage == "reacted"]
    target_image: Optional[ImageRecord] = None
    if reacted_images:
        target_image = sorted(reacted_images, key=lambda i: (i.capture_timestamp or datetime.min.replace(tzinfo=timezone.utc), i.image_id), reverse=True)[0]
    elif all_images:
        target_image = sorted(all_images, key=lambda i: (i.capture_timestamp or datetime.min.replace(tzinfo=timezone.utc), i.image_id), reverse=True)[0]

    # Load vision result if present
    quality_status = None
    quality_flags = []
    detection_status = None
    detected_pad_count = None
    if target_image is not None:
        try:
            vis = get_vision_results(target_image.image_id)
            quality_status = vis.quality_assessment.quality_status
            quality_flags = list(vis.quality_assessment.quality_flags)
            detection_status = vis.detection.detection_status
            detected_pad_count = vis.detection.detected_pad_count
        except AppError:
            pass

    # Load feature extraction status & baseline availability
    feat_res = get_sample_features(db, safe_sample_id)
    baseline_available = feat_res.baseline_image_count > 0 or any(
        item.baseline_available for item in feat_res.items
    )
    feature_status = None
    if target_image is not None:
        matched_feat = next((f for f in feat_res.items if f.image_id == target_image.image_id), None)
        if matched_feat:
            feature_status = matched_feat.extraction_status
            baseline_available = matched_feat.baseline_available

    # Load latest prediction result if present
    prediction_status = None
    model_version = "none"
    predicted_params = []
    try:
        pred = get_latest_sample_prediction(safe_sample_id)
        prediction_status = pred.prediction_status
        model_version = pred.model_version
        predicted_params = [p.model_dump() for p in pred.parameters]
    except AppError:
        pass

    # Load latest validation comparison summary
    val_res = get_validation_records_for_sample(db, safe_sample_id)
    val_summary: Dict[str, int] = dict(val_res.summary or {})

    decision = evaluate_result_decision(
        sample_id=safe_sample_id,
        identity_verified=identity_verified,
        has_images=has_images,
        quality_status=quality_status,
        quality_flags=quality_flags,
        detection_status=detection_status,
        detected_pad_count=detected_pad_count,
        feature_status=feature_status,
        baseline_available=baseline_available,
        prediction_status=prediction_status,
        model_version=model_version,
        predicted_parameters=predicted_params,
        validation_summary=val_summary,
        researcher_approved=False,
        config=config,
    )

    evaluated_at = datetime.now(timezone.utc)
    payload = {
        **decision,
        "inputs_summary": {
            "target_image_id": target_image.image_id if target_image else None,
            "image_count": len(all_images),
            "quality_status": quality_status,
            "detection_status": detection_status,
            "detected_pad_count": detected_pad_count,
            "feature_status": feature_status,
            "baseline_available": baseline_available,
            "prediction_status": prediction_status,
            "validation_total": val_summary.get("total", 0),
        },
        "evaluated_at": evaluated_at.isoformat(),
    }

    out_dir = (_decisions_root() / safe_sample_id).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "latest.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    try:
        if decision["decision_status"] in (
            "RECAPTURE_REQUIRED",
            "MANUAL_VERIFICATION_REQUIRED",
            "INVALID_ANALYSIS",
        ):
            db.add(
                QualityEvent(
                    event_id=_generate_event_id(),
                    sample_id=safe_sample_id,
                    event_type="decision_gate_flag",
                    description=(
                        f"Decision gate returned {decision['decision_status']}: "
                        f"{', '.join(decision['failed_checks']) or 'review required'}."
                    ),
                )
            )
        db.add(
            AuditLog(
                action="QUALITY_DECISION_EVALUATED",
                entity_type="sample",
                entity_id=safe_sample_id,
                actor="system_decision_engine",
                details=(
                    f"Decision={decision['decision_status']}, ref_status={decision['reference_comparison_status']}, "
                    f"model_version={decision['model_version']}, "
                    f"calibration_eligible={decision['calibration_eligibility']['eligible_for_future_calibration']}."
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return DecisionResponse.model_validate(payload)


def get_sample_decision(sample_id: str) -> DecisionResponse:
    safe_sample_id = validate_safe_sample_id(sample_id)
    root = _decisions_root()
    latest_file = (root / safe_sample_id / "latest.json").resolve()
    if not latest_file.is_relative_to(root) or not latest_file.exists():
        raise AppError(
            f"No decision evaluation found for sample '{sample_id}'. Run POST /api/decision/evaluate/{sample_id} first.",
            status_code=404,
            code="DECISION_NOT_FOUND",
        )
    data = json.loads(latest_file.read_text(encoding="utf-8"))
    return DecisionResponse.model_validate(data)
