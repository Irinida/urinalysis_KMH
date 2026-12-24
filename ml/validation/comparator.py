"""Automated Analyser Reference Comparison Engine.

Documented comparison rules:
- AGREEMENT: Both AI prediction and analyser reference exist, use compatible
  units/categories, and match after case/whitespace normalization.
- DISCREPANCY: Both exist, use compatible units/categories, and differ.
- NOT_COMPARABLE: Both exist, but units/categories/methods are incompatible or
  unverified (e.g., quantitative mg/dL vs semi-quantitative strip grade without
  a laboratory-confirmed equivalence mapping).
- REFERENCE_MISSING: AI prediction exists, but no analyser reference is present.
- AI_RESULT_MISSING: Analyser reference exists, but no AI prediction is present.
- PENDING_REVIEW: AI prediction is incomplete/invalid or explicitly flagged for review.

Safety guarantees:
- Never treats analyser measurements as infallible ground truth.
- Never modifies AI predictions or triggers automatic model recalibration.
"""

from typing import Dict, List, Optional, Tuple

COMPARISON_RULE_VERSION = "rgqaus-compare-v1.0.0"

AGREEMENT_STATUSES = (
    "AGREEMENT",
    "DISCREPANCY",
    "NOT_COMPARABLE",
    "REFERENCE_MISSING",
    "AI_RESULT_MISSING",
    "PENDING_REVIEW",
)


def _norm(value: Optional[str]) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().lower().split())


def check_unit_compatibility(
    ai_unit_or_category: Optional[str],
    ref_unit_or_category: Optional[str],
    confirmed_equivalences: Optional[Dict[str, str]] = None,
) -> Tuple[bool, str]:
    """Check whether AI strip result category and analyser reference unit/category are comparable."""
    norm_ai = _norm(ai_unit_or_category)
    norm_ref = _norm(ref_unit_or_category)

    # Treat explicit semi-quantitative strip categories (including `*_category` such as
    # `mg/dL_category`, `Leu/uL_category`, `Ery/uL_category`) as categorical strip readings.
    # Quantitative units (e.g. `mg/dL`) remain strictly incompatible unless mapped.
    categorical_tokens = {"category", "grade", "qualitative", "ordinal", "strip_category", "semi-quantitative"}

    def _is_categorical(tok: str) -> bool:
        return tok in categorical_tokens or tok.endswith("_category")

    if not norm_ref:
        return False, "Analyser reference unit/category is missing; comparability cannot be verified."

    if norm_ai and norm_ai == norm_ref:
        return True, f"Matching unit/category specification ('{ref_unit_or_category}')."

    if (not norm_ai or _is_categorical(norm_ai)) and _is_categorical(norm_ref):
        return True, f"Both represent categorical strip readings ('{ref_unit_or_category}')."

    # Optional laboratory-confirmed equivalence map (e.g. {"mg/dl": "category_if_mapped"})
    if confirmed_equivalences:
        mapped_ai = _norm(confirmed_equivalences.get(norm_ai))
        mapped_ref = _norm(confirmed_equivalences.get(norm_ref))
        if mapped_ai and mapped_ai == norm_ref:
            return True, f"Mapped via confirmed equivalence rule ('{ai_unit_or_category}' -> '{ref_unit_or_category}')."
        if mapped_ref and mapped_ref == norm_ai:
            return True, f"Mapped via confirmed equivalence rule ('{ref_unit_or_category}' -> '{ai_unit_or_category}')."

    return (
        False,
        f"Incompatible or unverified unit/category comparison (AI='{ai_unit_or_category or 'strip_category'}' "
        f"vs Analyser='{ref_unit_or_category}'). Laboratory confirmation of method equivalence required.",
    )


def compare_parameter_result(
    *,
    sample_id: str,
    parameter_name: str,
    ai_value: Optional[str],
    ai_prediction_status: Optional[str],
    ai_unit_or_category: Optional[str],
    analyser_value: Optional[str],
    analyser_unit_or_category: Optional[str],
    confirmed_equivalences: Optional[Dict[str, str]] = None,
) -> Dict:
    """Compare one parameter's AI prediction with its matched analyser reference."""
    has_ai = ai_value is not None and str(ai_value).strip() != ""
    has_ref = analyser_value is not None and str(analyser_value).strip() != ""

    if has_ai and ai_prediction_status and ai_prediction_status not in ("PREDICTED", "COMPLETED"):
        return {
            "sample_id": sample_id,
            "parameter_name": parameter_name,
            "ai_value": ai_value,
            "analyser_value": analyser_value,
            "agreement_status": "PENDING_REVIEW",
            "discrepancy": False,
            "comparison_notes": f"AI prediction status is '{ai_prediction_status}'; requires professional review.",
            "rule_version": COMPARISON_RULE_VERSION,
        }

    if not has_ai and has_ref:
        return {
            "sample_id": sample_id,
            "parameter_name": parameter_name,
            "ai_value": None,
            "analyser_value": analyser_value,
            "agreement_status": "AI_RESULT_MISSING",
            "discrepancy": False,
            "comparison_notes": (
                f"Analyser reference ('{analyser_value}' {analyser_unit_or_category or ''}) present, "
                "but no verified AI prediction exists for this parameter."
            ).strip(),
            "rule_version": COMPARISON_RULE_VERSION,
        }

    if has_ai and not has_ref:
        return {
            "sample_id": sample_id,
            "parameter_name": parameter_name,
            "ai_value": ai_value,
            "analyser_value": None,
            "agreement_status": "REFERENCE_MISSING",
            "discrepancy": False,
            "comparison_notes": f"AI prediction ('{ai_value}') present, but no matched analyser reference was found.",
            "rule_version": COMPARISON_RULE_VERSION,
        }

    if not has_ai and not has_ref:
        return {
            "sample_id": sample_id,
            "parameter_name": parameter_name,
            "ai_value": None,
            "analyser_value": None,
            "agreement_status": "PENDING_REVIEW",
            "discrepancy": False,
            "comparison_notes": "Neither AI prediction nor analyser reference value is present.",
            "rule_version": COMPARISON_RULE_VERSION,
        }

    # Both exist -> check method/unit compatibility first!
    compatible, compat_note = check_unit_compatibility(
        ai_unit_or_category=ai_unit_or_category,
        ref_unit_or_category=analyser_unit_or_category,
        confirmed_equivalences=confirmed_equivalences,
    )
    if not compatible:
        return {
            "sample_id": sample_id,
            "parameter_name": parameter_name,
            "ai_value": ai_value,
            "analyser_value": f"{analyser_value} ({analyser_unit_or_category})" if analyser_unit_or_category else analyser_value,
            "agreement_status": "NOT_COMPARABLE",
            "discrepancy": False,
            "comparison_notes": compat_note,
            "rule_version": COMPARISON_RULE_VERSION,
        }

    if _norm(ai_value) == _norm(analyser_value):
        return {
            "sample_id": sample_id,
            "parameter_name": parameter_name,
            "ai_value": ai_value,
            "analyser_value": analyser_value,
            "agreement_status": "AGREEMENT",
            "discrepancy": False,
            "comparison_notes": f"{compat_note} Normalized values match ('{ai_value}').",
            "rule_version": COMPARISON_RULE_VERSION,
        }

    return {
        "sample_id": sample_id,
        "parameter_name": parameter_name,
        "ai_value": ai_value,
        "analyser_value": analyser_value,
        "agreement_status": "DISCREPANCY",
        "discrepancy": True,
        "comparison_notes": (
            f"{compat_note} Discrepancy detected: AI='{ai_value}' vs Analyser='{analyser_value}'. "
            "Flagged for professional review; analyser result is not assumed infallible."
        ),
        "rule_version": COMPARISON_RULE_VERSION,
    }


def summarize_comparisons(records: List[Dict]) -> Dict[str, int]:
    summary = {status: 0 for status in AGREEMENT_STATUSES}
    for rec in records:
        status = rec.get("agreement_status", "PENDING_REVIEW")
        summary[status] = summary.get(status, 0) + 1
    summary["total"] = len(records)
    summary["discrepancy_count"] = sum(1 for r in records if r.get("discrepancy"))
    return summary
