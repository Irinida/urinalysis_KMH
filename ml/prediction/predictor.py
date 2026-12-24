"""XGBoost urinalysis prediction interface.

Strict safety guarantees:
- Looks ONLY for real trained model artifacts inside data/models/.
- If no valid trained model package exists, returns MODEL_NOT_CONFIGURED.
- Never fabricates predictions or treats uncalibrated probabilities as calibrated confidence.
- Validates feature completeness and finiteness before running inference.
"""

import importlib.util
import json
import logging
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from ml.prediction.parameter_dictionary import validate_parameter_dictionary

logger = logging.getLogger(__name__)

# Canonical pad-level numeric feature keys extracted by ml/features/colour_extractor.py
BASE_LAB_KEYS = ("median_l", "median_a", "median_b", "iqr_l", "iqr_a", "iqr_b", "mad_l", "mad_a", "mad_b")
BASE_HSV_KEYS = ("median_h", "median_s", "median_v", "circular_mad_h", "iqr_s", "iqr_v", "mad_s", "mad_v")
DELTA_KEYS = ("delta_l", "delta_a", "delta_b", "delta_e_76", "delta_e_2000", "delta_h", "delta_s", "delta_v")

REQUIRED_FEATURE_COLUMNS: Tuple[str, ...] = tuple(
    [f"lab_{k}" for k in BASE_LAB_KEYS] + [f"hsv_{k}" for k in BASE_HSV_KEYS]
)
DELTA_FEATURE_COLUMNS: Tuple[str, ...] = tuple(f"diff_{k}" for k in DELTA_KEYS)


def flatten_pad_feature_record(pad_record: Dict, include_delta: bool = False) -> Dict[str, Optional[float]]:
    """Flatten one extracted pad feature record into the canonical numeric feature dictionary."""
    row: Dict[str, Optional[float]] = {}
    lab = pad_record.get("lab_features") or {}
    hsv = pad_record.get("hsv_features") or {}
    diff = pad_record.get("color_difference") or {}

    for key in BASE_LAB_KEYS:
        row[f"lab_{key}"] = lab.get(key)
    for key in BASE_HSV_KEYS:
        row[f"hsv_{key}"] = hsv.get(key)

    if include_delta:
        for key in DELTA_KEYS:
            row[f"diff_{key}"] = diff.get(key) if pad_record.get("baseline_available") else None

    return row


def validate_feature_vector(
    feature_row: Dict[str, Optional[float]],
    required_columns: List[str],
) -> Tuple[bool, List[str]]:
    """Ensure all required model feature columns exist and are finite numeric values."""
    issues: List[str] = []
    for col in required_columns:
        if col not in feature_row:
            issues.append(f"Missing feature '{col}'.")
            continue
        val = feature_row[col]
        if val is None:
            issues.append(f"Feature '{col}' is null.")
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            issues.append(f"Feature '{col}' is non-numeric.")
            continue
        if not math.isfinite(num):
            issues.append(f"Feature '{col}' is non-finite (NaN/Inf).")
    return len(issues) == 0, issues


def discover_valid_model_manifest(models_dir: str | Path) -> Tuple[Optional[Path], Optional[Dict], List[str]]:
    """Locate a valid trained XGBoost model package (manifest.json) in data/models/.

    A valid package must declare model_version, feature_columns, parameter_models,
    and reference existing artifact files.
    """
    root = Path(models_dir)
    if not root.exists() or not root.is_dir():
        return None, None, ["Models directory does not exist."]

    candidate_manifests = sorted(
        list(root.glob("manifest.json")) + list(root.glob("*/manifest.json")),
        reverse=True,
    )
    if not candidate_manifests:
        return None, None, [
            f"No trained XGBoost model manifest found in '{root.as_posix()}'. "
            "Train and validate a real model using ml/training/train.py."
        ]

    issues: List[str] = []
    for manifest_path in candidate_manifests:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            issues.append(f"Invalid manifest JSON at {manifest_path.name}: {exc}")
            continue

        if not isinstance(manifest, dict):
            issues.append(f"Manifest at {manifest_path.name} is not a JSON object.")
            continue

        required_keys = ("model_version", "feature_columns", "parameter_models")
        missing = [k for k in required_keys if k not in manifest]
        if missing:
            issues.append(f"Manifest {manifest_path.name} missing required keys: {', '.join(missing)}.")
            continue

        param_models = manifest.get("parameter_models") or {}
        if not isinstance(param_models, dict) or len(param_models) == 0:
            issues.append(f"Manifest {manifest_path.name} declares no trained parameter models.")
            continue

        # Check at least one referenced model file actually exists
        any_file_exists = False
        for meta in param_models.values():
            rel_file = meta.get("artifact_file")
            if rel_file and (manifest_path.parent / rel_file).is_file():
                any_file_exists = True
                break
        if not any_file_exists:
            issues.append(f"Manifest {manifest_path.name} references missing model artifact files.")
            continue

        return manifest_path.parent, manifest, []

    return None, None, issues


class UrinalysisPredictor:
    """Model loader & inference runner for trained XGBoost reagent-strip classifiers."""

    def __init__(self, models_dir: str | Path) -> None:
        self.models_dir = Path(models_dir)

    def get_model_status(self) -> Dict:
        package_dir, manifest, issues = discover_valid_model_manifest(self.models_dir)
        xgb_installed = importlib.util.find_spec("xgboost") is not None

        if package_dir is None or manifest is None:
            return {
                "configured": False,
                "status": "MODEL_NOT_CONFIGURED",
                "model_version": None,
                "xgboost_installed": xgb_installed,
                "confidence_calibrated": False,
                "parameter_count": 0,
                "issues": issues,
            }

        return {
            "configured": xgb_installed,
            "status": "READY" if xgb_installed else "DEPENDENCY_MISSING",
            "model_version": manifest.get("model_version"),
            "xgboost_installed": xgb_installed,
            "confidence_calibrated": bool(manifest.get("confidence_calibrated", False)),
            "parameter_count": len(manifest.get("parameter_models", {})),
            "issues": [] if xgb_installed else ["Python package 'xgboost' is not installed."],
        }

    def predict_for_sample(
        self,
        sample_id: str,
        pad_feature_records: List[Dict],
    ) -> Dict:
        """Predict parameter categories strictly from complete features and a real trained model."""
        warnings: List[str] = []
        package_dir, manifest, model_issues = discover_valid_model_manifest(self.models_dir)

        if package_dir is None or manifest is None:
            return {
                "sample_id": sample_id,
                "model_version": "none",
                "prediction_status": "MODEL_NOT_CONFIGURED",
                "parameters": [],
                "warnings": model_issues
                + ["No predictions were generated. Fake/mock predictions are prohibited."],
            }

        if importlib.util.find_spec("xgboost") is None:
            return {
                "sample_id": sample_id,
                "model_version": str(manifest.get("model_version", "unknown")),
                "prediction_status": "DEPENDENCY_MISSING",
                "parameters": [],
                "warnings": [
                    "Trained model manifest found, but 'xgboost' is not installed. "
                    "Install via: pip install -r ml/requirements-ml.txt"
                ],
            }

        if not pad_feature_records:
            return {
                "sample_id": sample_id,
                "model_version": str(manifest.get("model_version", "unknown")),
                "prediction_status": "NO_FEATURES_AVAILABLE",
                "parameters": [],
                "warnings": ["No extracted pad-level colour features available for this sample."],
            }

        param_dict = manifest.get("parameter_dictionary")
        if param_dict:
            dict_ok, dict_issues = validate_parameter_dictionary(param_dict)
            if not dict_ok:
                return {
                    "sample_id": sample_id,
                    "model_version": str(manifest.get("model_version", "unknown")),
                    "prediction_status": "PARAMETER_DICTIONARY_UNCONFIRMED",
                    "parameters": [],
                    "warnings": dict_issues,
                }

        import xgboost as xgb

        model_version = str(manifest["model_version"])
        feature_columns: List[str] = list(manifest["feature_columns"])
        uses_delta = any(col.startswith("diff_") for col in feature_columns)
        confidence_calibrated = bool(manifest.get("confidence_calibrated", False))

        if not confidence_calibrated:
            warnings.append(
                "Model probabilities have not been validated for calibration; "
                "confidence is returned as null."
            )

        preprocessing_stats = manifest.get("preprocessing", {})
        means = preprocessing_stats.get("means", {})
        stds = preprocessing_stats.get("stds", {})

        records_by_pad = {int(rec["pad_index"]): rec for rec in pad_feature_records}
        param_models: Dict[str, Dict] = manifest["parameter_models"]

        predicted_params: List[Dict] = []
        any_error = False

        for param_name, meta in param_models.items():
            pad_index = int(meta["pad_index"])
            artifact_path = (package_dir / meta["artifact_file"]).resolve()
            classes = list(meta.get("classes", []))

            if pad_index not in records_by_pad:
                any_error = True
                predicted_params.append(
                    {
                        "parameter_name": param_name,
                        "pad_index": pad_index,
                        "predicted_category": None,
                        "confidence": None,
                        "confidence_is_calibrated": False,
                        "prediction_status": "INCOMPLETE_FEATURES",
                    }
                )
                warnings.append(f"Pad {pad_index} ({param_name}) missing from extracted features.")
                continue

            row_dict = flatten_pad_feature_record(records_by_pad[pad_index], include_delta=uses_delta)
            ok, feat_issues = validate_feature_vector(row_dict, feature_columns)
            if not ok:
                any_error = True
                predicted_params.append(
                    {
                        "parameter_name": param_name,
                        "pad_index": pad_index,
                        "predicted_category": None,
                        "confidence": None,
                        "confidence_is_calibrated": False,
                        "prediction_status": "INVALID_FEATURES",
                    }
                )
                warnings.append(f"Pad {pad_index} ({param_name}): {'; '.join(feat_issues)}")
                continue

            if not artifact_path.is_file():
                any_error = True
                predicted_params.append(
                    {
                        "parameter_name": param_name,
                        "pad_index": pad_index,
                        "predicted_category": None,
                        "confidence": None,
                        "confidence_is_calibrated": False,
                        "prediction_status": "MODEL_ARTIFACT_MISSING",
                    }
                )
                continue

            # Apply saved training-split scaling pipeline
            scaled_vec = []
            for col in feature_columns:
                val = float(row_dict[col])
                mean_val = float(means.get(param_name, {}).get(col, 0.0))
                std_val = float(stds.get(param_name, {}).get(col, 1.0))
                if std_val == 0.0:
                    std_val = 1.0
                scaled_vec.append((val - mean_val) / std_val)

            x_arr = np.array([scaled_vec], dtype=np.float32)

            try:
                clf = xgb.XGBClassifier()
                clf.load_model(str(artifact_path))
                pred_idx = int(clf.predict(x_arr)[0])
                pred_label = str(classes[pred_idx]) if 0 <= pred_idx < len(classes) else str(pred_idx)

                confidence: Optional[float] = None
                if confidence_calibrated and hasattr(clf, "predict_proba"):
                    probs = clf.predict_proba(x_arr)[0]
                    confidence = round(float(np.max(probs)), 4)

                predicted_params.append(
                    {
                        "parameter_name": param_name,
                        "pad_index": pad_index,
                        "predicted_category": pred_label,
                        "confidence": confidence,
                        "confidence_is_calibrated": confidence_calibrated and confidence is not None,
                        "prediction_status": "PREDICTED",
                    }
                )
            except Exception as exc:
                logger.exception("Prediction failed for parameter %s", param_name)
                any_error = True
                predicted_params.append(
                    {
                        "parameter_name": param_name,
                        "pad_index": pad_index,
                        "predicted_category": None,
                        "confidence": None,
                        "confidence_is_calibrated": False,
                        "prediction_status": "INFERENCE_ERROR",
                    }
                )
                warnings.append(f"Inference error for '{param_name}': {exc}")

        if predicted_params and all(p["prediction_status"] == "PREDICTED" for p in predicted_params):
            overall_status = "COMPLETED"
        elif any(p["prediction_status"] == "PREDICTED" for p in predicted_params):
            overall_status = "PARTIAL"
        elif any_error:
            overall_status = "INCOMPLETE_FEATURES"
        else:
            overall_status = "MODEL_NOT_CONFIGURED"

        return {
            "sample_id": sample_id,
            "model_version": model_version,
            "prediction_status": overall_status,
            "parameters": predicted_params,
            "warnings": warnings,
        }
