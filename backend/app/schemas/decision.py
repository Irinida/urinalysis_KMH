"""Pydantic v2 schemas for Quality-Gated Result Verification Engine (/api/decision)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class CalibrationEligibilitySchema(BaseModel):
    sample_and_strip_identity_verified: bool
    images_pass_quality_checks: bool
    analyser_reference_valid_and_compatible: bool
    comparison_complete: bool
    researcher_approved: bool
    eligible_for_future_calibration: bool
    auto_retrain_permitted: bool = False
    blockers: List[str] = []


class DecisionResponse(BaseModel):
    sample_id: str
    decision_status: str
    reasons: List[str] = []
    failed_checks: List[str] = []
    warnings: List[str] = []
    required_next_action: str
    model_version: str
    reference_comparison_status: str
    baseline_available: bool
    inputs_summary: Dict[str, Any] = {}
    calibration_eligibility: CalibrationEligibilitySchema
    rule_config: Dict[str, Any] = {}
    engine_version: str
    evaluated_at: datetime
    disclaimer: str
