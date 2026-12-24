"""Backend service orchestrating XGBoost urinalysis predictions with full traceability.

Strict guarantees:
- Returns MODEL_NOT_CONFIGURED when no valid trained model manifest exists in data/models/.
- Never fabricates predictions or treats uncalibrated probabilities as calibrated confidence.
- Never persists unverified mock rows in PARAMETER_RESULT.
- Links predictions to sample_id, strip_id, source_image_id, and model_version.
"""

import json
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT, get_settings
from app.core.exceptions import AppError
from app.models.entities import ParameterResult, Sample
from app.models.foundation import AuditLog
from app.schemas.prediction import ModelStatusResponse, PredictionResponse
from app.services.feature_service import get_sample_features
from app.services.image_storage_service import validate_safe_sample_id

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.prediction.predictor import UrinalysisPredictor


def _predictions_root() -> Path:
    root = (get_settings().resolved_exports_dir / "predictions").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _generate_result_id() -> str:
    today_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"RES-{today_tag}-{secrets.token_hex(3).upper()}"


def get_prediction_model_status() -> ModelStatusResponse:
    predictor = UrinalysisPredictor(get_settings().resolved_models_dir)
    return ModelStatusResponse.model_validate(predictor.get_model_status())


def analyze_sample_predictions(
    db: Session,
    sample_id: str,
    image_id: Optional[str] = None,
) -> PredictionResponse:
    """Retrieve extracted pad features for a sample and invoke the real XGBoost model if configured."""
    safe_sample_id = validate_safe_sample_id(sample_id)
    sample = db.scalars(select(Sample).where(Sample.sample_id == safe_sample_id)).first()
    if sample is None:
        raise AppError(f"Sample '{sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    predictor = UrinalysisPredictor(get_settings().resolved_models_dir)
    model_status = predictor.get_model_status()

    # Load extracted features (latest reacted image set by default, or specific image_id)
    sample_features = get_sample_features(db, safe_sample_id)
    selected_feature_set = None
    if image_id and image_id.strip():
        target_img = image_id.strip().upper()
        selected_feature_set = next(
            (item for item in sample_features.items if item.image_id == target_img),
            None,
        )
    else:
        reacted_sets = [
            item
            for item in sample_features.items
            if item.capture_stage == "reacted" and item.extraction_status == "extracted"
        ]
        if reacted_sets:
            selected_feature_set = reacted_sets[0]

    pad_records: List[Dict] = (
        [pf.model_dump() for pf in selected_feature_set.pad_features]
        if selected_feature_set is not None
        else []
    )
    source_image_id = selected_feature_set.image_id if selected_feature_set is not None else None
    strip_id = selected_feature_set.strip_id if selected_feature_set is not None else None

    result = predictor.predict_for_sample(safe_sample_id, pad_records)
    analyzed_at = datetime.now(timezone.utc)

    # Extra informative warning if no features exist yet alongside unconfigured model
    if not pad_records and not model_status["configured"]:
        result["warnings"].append(
            "No extracted reacted-strip pad features were found for this sample."
        )

    payload = {
        **result,
        "source_image_id": source_image_id,
        "strip_id": strip_id,
        "analyzed_at": analyzed_at.isoformat(),
        "disclaimer": (
            "Research prototype output only. Never treat model predictions as confirmed "
            "clinical diagnoses. Uncalibrated probabilities are not reported as calibrated confidence."
        ),
    }

    # Save prediction traceability record to disk
    out_dir = (_predictions_root() / safe_sample_id).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "latest.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Persist real predicted parameter rows in PARAMETER_RESULT only when real predictions ran
    # (upsert by unique (strip_id, parameter_name, model_version) so re-analysis succeeds cleanly).
    try:
        if strip_id and result["parameters"]:
            for param in result["parameters"]:
                conf_val = param["confidence"] if param["confidence_is_calibrated"] else None
                existing = db.scalars(
                    select(ParameterResult).where(
                        ParameterResult.strip_id == strip_id,
                        ParameterResult.parameter_name == param["parameter_name"],
                        ParameterResult.model_version == result["model_version"],
                    )
                ).first()
                if existing is not None:
                    existing.predicted_value = param["predicted_category"]
                    existing.confidence = conf_val
                    existing.prediction_status = param["prediction_status"]
                else:
                    db.add(
                        ParameterResult(
                            result_id=_generate_result_id(),
                            strip_id=strip_id,
                            parameter_name=param["parameter_name"],
                            predicted_value=param["predicted_category"],
                            confidence=conf_val,
                            prediction_status=param["prediction_status"],
                            model_version=result["model_version"],
                        )
                    )

        db.add(
            AuditLog(
                action="PREDICTION_REQUESTED",
                entity_type="sample",
                entity_id=safe_sample_id,
                actor="system_prediction",
                details=(
                    f"Prediction request completed with status={result['prediction_status']}, "
                    f"model_version={result['model_version']}, source_image={source_image_id or 'none'}."
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return PredictionResponse.model_validate(payload)


def get_latest_sample_prediction(sample_id: str) -> PredictionResponse:
    safe_sample_id = validate_safe_sample_id(sample_id)
    root = _predictions_root()
    latest_file = (root / safe_sample_id / "latest.json").resolve()
    if not latest_file.is_relative_to(root) or not latest_file.exists():
        raise AppError(
            f"No prediction record found for sample '{sample_id}'.",
            status_code=404,
            code="PREDICTION_NOT_FOUND",
        )
    data = json.loads(latest_file.read_text(encoding="utf-8"))
    return PredictionResponse.model_validate(data)
