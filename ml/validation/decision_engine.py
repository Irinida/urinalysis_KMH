"""Quality-Gated Result Verification & Calibration Eligibility Decision Engine.

Configurable, deterministic rules — NO arbitrary hardcoded clinical cutoffs,
NO automatic model retraining, and NO auto-approval of predictions or calibration.
"""

from dataclasses import asdict, dataclass
from typing import Dict, List, Optional

DECISION_ENGINE_VERSION = "rgqaus-decision-v1.0.0"

DECISION_STATUSES = (
    "READY_FOR_PROFESSIONAL_REVIEW",
    "MANUAL_VERIFICATION_REQUIRED",
    "RECAPTURE_REQUIRED",
    "MODEL_NOT_CONFIGURED",
    "REFERENCE_NOT_AVAILABLE",
    "INVALID_ANALYSIS",
)

RECAPTURE_QUALITY_FLAGS = {
    "BLUR_DETECTED",
    "OVEREXPOSURE",
    "UNDEREXPOSURE",
    "GLARE_DETECTED",
    "STRIP_NOT_CLEARLY_VISIBLE",
    "LOW_RESOLUTION",
    "POSSIBLE_OBSTRUCTION_OR_TRUNCATION",
    "MISALIGNED_STRIP",
}


@dataclass(frozen=True)
class DecisionRuleConfig:
    """Configurable verification rules (not clinically validated thresholds)."""

    expected_pad_count: int = 10
    allow_compensation_pad: bool = True
    require_pass_quality: bool = True
    require_complete_pads: bool = True
    require_baseline_for_ready: bool = False
    min_calibrated_confidence: Optional[float] = None
    flag_discrepancy_for_verification: bool = True
    flag_not_comparable_for_verification: bool = True
    thresholds_calibrated: bool = False

    def to_dict(self) -> Dict:
        return asdict(self)


def evaluate_calibration_eligibility(
    *,
    identity_verified: bool,
    images_pass_quality: bool,
    reference_valid_and_compatible: bool,
    comparison_complete: bool,
    researcher_approved: bool = False,
) -> Dict:
    """Determine strict eligibility for future calibration research.

    Never auto-approves researcher sign-off and never enables automatic retraining.
    """
    blockers: List[str] = []
    if not identity_verified:
        blockers.append("Sample and strip identity must be verified.")
    if not images_pass_quality:
        blockers.append("Images must pass quality checks without recapture flags.")
    if not reference_valid_and_compatible:
        blockers.append("A valid, unit-compatible automated analyser reference is required.")
    if not comparison_complete:
        blockers.append("A complete parameter-level comparison snapshot is required.")
    if not researcher_approved:
        blockers.append("Explicit approval from a qualified researcher is required.")

    return {
        "sample_and_strip_identity_verified": bool(identity_verified),
        "images_pass_quality_checks": bool(images_pass_quality),
        "analyser_reference_valid_and_compatible": bool(reference_valid_and_compatible),
        "comparison_complete": bool(comparison_complete),
        "researcher_approved": bool(researcher_approved),
        "eligible_for_future_calibration": len(blockers) == 0,
        "auto_retrain_permitted": False,
        "blockers": blockers,
    }


def evaluate_result_decision(
    *,
    sample_id: str,
    identity_verified: bool,
    has_images: bool,
    quality_status: Optional[str],
    quality_flags: Optional[List[str]],
    detection_status: Optional[str],
    detected_pad_count: Optional[int],
    feature_status: Optional[str],
    baseline_available: bool,
    prediction_status: Optional[str],
    model_version: Optional[str],
    predicted_parameters: Optional[List[Dict]],
    validation_summary: Optional[Dict[str, int]],
    researcher_approved: bool = False,
    config: Optional[DecisionRuleConfig] = None,
) -> Dict:
    """Run deterministic quality-gated decision rules and return structured verdict."""
    cfg = config or DecisionRuleConfig()
    q_flags = list(quality_flags or [])
    params = list(predicted_parameters or [])
    val_sum = dict(validation_summary or {})

    reasons: List[str] = []
    failed_checks: List[str] = []
    warnings: List[str] = []

    # Check 1: Identity & image presence
    if not identity_verified:
        failed_checks.append("IDENTITY_VERIFICATION_FAILED")
        reasons.append("Sample or Roche strip record identity could not be verified.")

    if not has_images:
        failed_checks.append("NO_IMAGES_AVAILABLE")
        reasons.append("No strip images are linked to this sample.")

    # Check 2: Quality assessment
    recapture_flags = [f for f in q_flags if f in RECAPTURE_QUALITY_FLAGS]
    images_pass_quality = quality_status == "pass" and not recapture_flags
    if quality_status is None and has_images:
        failed_checks.append("QUALITY_CHECK_NOT_RUN")
        reasons.append("Image quality assessment has not been executed.")
    elif quality_status == "review" or recapture_flags:
        failed_checks.append("IMAGE_QUALITY_REVIEW")
        reasons.append(
            f"Image quality check flagged issue(s): {', '.join(recapture_flags or q_flags)}."
        )

    # Check 3: Pad detection (accept 10 reagent pads, or 11 with COMP tip pad when configured)
    valid_pad_counts = (
        {cfg.expected_pad_count, cfg.expected_pad_count + 1}
        if cfg.allow_compensation_pad
        else {cfg.expected_pad_count}
    )
    model_missing = (
        detection_status == "model_not_configured"
        or prediction_status == "MODEL_NOT_CONFIGURED"
    )
    if detection_status == "model_not_configured":
        failed_checks.append("DETECTION_MODEL_NOT_CONFIGURED")
        reasons.append("YOLOv8 ten-pad detection weights (data/models/best.pt) are not configured.")
    elif detection_status in ("no_pads_detected", "incomplete_detection", "unexpected_pad_count"):
        failed_checks.append("PAD_DETECTION_INCOMPLETE")
        reasons.append(
            f"Pad detection status is '{detection_status}' "
            f"(detected {detected_pad_count or 0} of {cfg.expected_pad_count}"
            f"{'–' + str(cfg.expected_pad_count + 1) if cfg.allow_compensation_pad else ''} expected pads)."
        )
    elif detection_status in ("model_load_error", "inference_error"):
        failed_checks.append("PAD_DETECTION_ERROR")
        reasons.append(f"Pad detection failed with status '{detection_status}'.")
    elif (
        cfg.require_complete_pads
        and detected_pad_count is not None
        and detection_status is not None
        and detection_status != "model_not_configured"
        and detected_pad_count not in valid_pad_counts
    ):
        failed_checks.append("PAD_COUNT_MISMATCH")
        reasons.append(
            f"Expected {cfg.expected_pad_count}"
            f"{'–' + str(cfg.expected_pad_count + 1) if cfg.allow_compensation_pad else ''} pads, "
            f"detected {detected_pad_count}."
        )

    # Check 4: Feature completeness & baseline availability
    if not baseline_available:
        warnings.append("Baseline (unused strip) image comparison is unavailable and explicitly recorded.")
        if cfg.require_baseline_for_ready:
            failed_checks.append("BASELINE_REQUIRED")
            reasons.append("Baseline-referenced comparison is required by the active rule configuration.")

    if feature_status in ("INVALID_FEATURES", "INCOMPLETE_FEATURES"):
        failed_checks.append("FEATURE_COMPLETENESS_FAILED")
        reasons.append(f"Extracted features are incomplete or invalid ({feature_status}).")

    # Check 5: Prediction status & calibrated confidence
    if prediction_status == "MODEL_NOT_CONFIGURED":
        failed_checks.append("PREDICTION_MODEL_NOT_CONFIGURED")
        reasons.append("Trained XGBoost prediction model is not configured in data/models/.")
    elif prediction_status in ("INCOMPLETE_FEATURES", "INVALID_FEATURES", "NO_FEATURES_AVAILABLE"):
        failed_checks.append("PREDICTION_INPUT_INVALID")
        reasons.append(f"Prediction could not complete cleanly ({prediction_status}).")
    elif prediction_status == "PARTIAL":
        failed_checks.append("PARTIAL_PREDICTION")
        reasons.append("Only a subset of parameters produced predictions.")
    elif prediction_status == "PARAMETER_DICTIONARY_UNCONFIRMED":
        failed_checks.append("PARAMETER_DICTIONARY_UNCONFIRMED")
        reasons.append("Parameter dictionary is not confirmed by the laboratory.")

    # Check calibrated confidence strictly (never treat uncalibrated probabilities as reliable!)
    uncalibrated_present = False
    low_calibrated_params: List[str] = []
    for p in params:
        is_cal = bool(p.get("confidence_is_calibrated", False))
        conf = p.get("confidence")
        if p.get("prediction_status") == "PREDICTED" and not is_cal:
            uncalibrated_present = True
        elif (
            is_cal
            and conf is not None
            and cfg.min_calibrated_confidence is not None
            and float(conf) < cfg.min_calibrated_confidence
        ):
            low_calibrated_params.append(p.get("parameter_name", "unknown"))

    if uncalibrated_present:
        warnings.append(
            "Model probabilities are uncalibrated and are NOT treated as reliable confidence."
        )
    if low_calibrated_params:
        failed_checks.append("LOW_CALIBRATED_CONFIDENCE")
        reasons.append(
            f"Calibrated confidence fell below configured threshold ({cfg.min_calibrated_confidence}) "
            f"for: {', '.join(low_calibrated_params)}."
        )

    # Check 6: Analyser reference comparison
    total_val = int(val_sum.get("total", 0))
    n_agree = int(val_sum.get("AGREEMENT", 0))
    n_disc = int(val_sum.get("DISCREPANCY", 0))
    n_nc = int(val_sum.get("NOT_COMPARABLE", 0))
    n_ref_missing = int(val_sum.get("REFERENCE_MISSING", 0))
    n_ai_missing = int(val_sum.get("AI_RESULT_MISSING", 0))
    n_pending = int(val_sum.get("PENDING_REVIEW", 0))

    has_compatible_ref = (n_agree + n_disc) > 0
    if total_val == 0 or (n_ref_missing > 0 and not has_compatible_ref and n_nc == 0):
        ref_status = "REFERENCE_MISSING"
    elif n_disc > 0:
        ref_status = "DISCREPANCY"
        if cfg.flag_discrepancy_for_verification:
            failed_checks.append("ANALYSER_DISCREPANCY")
            reasons.append(
                f"Analyser disagreement detected on {n_disc} parameter(s); "
                "manual review required (analyser is not assumed infallible)."
            )
    elif n_nc > 0:
        ref_status = "NOT_COMPARABLE"
        if cfg.flag_not_comparable_for_verification:
            failed_checks.append("INCOMPATIBLE_REFERENCE_UNITS")
            reasons.append(
                f"{n_nc} parameter(s) have incompatible/unverified units or categories "
                "and cannot be treated as agreement."
            )
    elif n_pending > 0:
        ref_status = "PENDING_REVIEW"
        failed_checks.append("COMPARISON_PENDING_REVIEW")
        reasons.append(f"{n_pending} parameter comparison(s) remain pending review.")
    elif n_ai_missing > 0 and not has_compatible_ref:
        ref_status = "AI_RESULT_MISSING"
    elif has_compatible_ref and n_ref_missing == 0 and n_ai_missing == 0:
        ref_status = "AGREEMENT"
    else:
        ref_status = "PARTIAL_REFERENCE"

    # Determine final decision status with explicit priority order
    if (
        not identity_verified
        or not has_images
        or detection_status in ("model_load_error", "inference_error")
        or prediction_status == "PARAMETER_DICTIONARY_UNCONFIRMED"
        or (feature_status == "INVALID_FEATURES")
    ):
        decision_status = "INVALID_ANALYSIS"
        next_action = "Verify sample/strip identity, ensure valid images are attached, and resolve analysis errors before re-evaluating."
    elif (
        (cfg.require_pass_quality and (quality_status == "review" or bool(recapture_flags)))
        or detection_status in ("no_pads_detected", "incomplete_detection", "unexpected_pad_count")
        or "PAD_COUNT_MISMATCH" in failed_checks
    ):
        decision_status = "RECAPTURE_REQUIRED"
        next_action = "Recapture strip image under even diffused lighting with all 10 reagent pads sharp, unobstructed, and aligned."
    elif model_missing:
        decision_status = "MODEL_NOT_CONFIGURED"
        next_action = "Configure verified trained YOLOv8 (data/models/best.pt) and XGBoost model package in data/models/."
    elif (
        "ANALYSER_DISCREPANCY" in failed_checks
        or "INCOMPATIBLE_REFERENCE_UNITS" in failed_checks
        or "COMPARISON_PENDING_REVIEW" in failed_checks
        or "PARTIAL_PREDICTION" in failed_checks
        or "LOW_CALIBRATED_CONFIDENCE" in failed_checks
        or "BASELINE_REQUIRED" in failed_checks
        or "QUALITY_CHECK_NOT_RUN" in failed_checks
        or "PREDICTION_INPUT_INVALID" in failed_checks
        or "FEATURE_COMPLETENESS_FAILED" in failed_checks
        or prediction_status != "COMPLETED"
    ):
        decision_status = "MANUAL_VERIFICATION_REQUIRED"
        next_action = "Route sample to qualified laboratory professional for manual verification and review of flagged discrepancies or warnings."
    elif ref_status in ("REFERENCE_MISSING", "PARTIAL_REFERENCE", "AI_RESULT_MISSING"):
        decision_status = "REFERENCE_NOT_AVAILABLE"
        next_action = (
            "Image-based research prediction completed without a full compatible analyser reference. "
            "Record as unreferenced research output or import matched analyser data for validation."
        )
        reasons.append("No complete compatible automated analyser reference is available; research prediction is not invalidated.")
    else:
        decision_status = "READY_FOR_PROFESSIONAL_REVIEW"
        next_action = "Present complete research summary to a qualified laboratory professional for review. Never auto-release as a diagnosis."
        reasons.append("All configured image quality, pad detection, feature, prediction, and compatible analyser agreement checks passed.")

    # Calibration eligibility safeguard
    comparison_complete = total_val > 0 and n_ref_missing == 0 and n_ai_missing == 0 and n_pending == 0
    ref_valid_and_compatible = has_compatible_ref and n_nc == 0
    calibration_eligibility = evaluate_calibration_eligibility(
        identity_verified=identity_verified,
        images_pass_quality=images_pass_quality,
        reference_valid_and_compatible=ref_valid_and_compatible,
        comparison_complete=comparison_complete,
        researcher_approved=researcher_approved,
    )

    return {
        "sample_id": sample_id,
        "decision_status": decision_status,
        "reasons": reasons,
        "failed_checks": failed_checks,
        "warnings": warnings,
        "required_next_action": next_action,
        "model_version": model_version or "none",
        "reference_comparison_status": ref_status,
        "baseline_available": bool(baseline_available),
        "calibration_eligibility": calibration_eligibility,
        "rule_config": cfg.to_dict(),
        "engine_version": DECISION_ENGINE_VERSION,
        "disclaimer": (
            "Research verification gate only. Not a clinical diagnostic clearance. "
            "Qualified professional review is always required."
        ),
    }
