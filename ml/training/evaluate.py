"""CLI evaluation script computing metrics on an independent held-out test set.

Evaluates:
- Accuracy
- Precision (macro & weighted)
- Recall (macro & weighted)
- F1 score (macro & weighted)
- Confusion matrix with ordered class labels
- Per-parameter performance summary
"""

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

from ml.training.preprocessing import transform_features


def evaluate_predictions(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    class_labels: List[str],
) -> Dict:
    """Compute classification metrics and confusion matrix for one parameter."""
    label_indices = list(range(len(class_labels)))
    cm = confusion_matrix(y_true, y_pred, labels=label_indices)

    return {
        "sample_count": int(len(y_true)),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision_macro": round(float(precision_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "precision_weighted": round(float(precision_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "recall_macro": round(float(recall_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "recall_weighted": round(float(recall_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "f1_macro": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "f1_weighted": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "class_labels": list(class_labels),
        "confusion_matrix": cm.tolist(),
    }


def evaluate_model_package(
    manifest_path: Path,
    test_data_path: Path,
    report_path: Path,
    parameter_column: str = "parameter_name",
    label_column: str = "label",
) -> Dict:
    if importlib.util.find_spec("xgboost") is None:
        raise RuntimeError(
            "Package 'xgboost' is not installed. Install via: pip install -r ml/requirements-ml.txt"
        )
    import xgboost as xgb

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pkg_dir = manifest_path.parent
    df_test_all = pd.read_csv(test_data_path)
    feature_cols = manifest["feature_columns"]
    means_map = manifest["preprocessing"]["means"]
    stds_map = manifest["preprocessing"]["stds"]

    per_parameter: Dict[str, Dict] = {}
    for param_name, meta in manifest["parameter_models"].items():
        subset = df_test_all[df_test_all[parameter_column] == param_name].copy()
        if subset.empty:
            continue

        classes = list(meta["classes"])
        label_to_idx = {lbl: i for i, lbl in enumerate(classes)}
        subset = subset[subset[label_column].astype(str).isin(label_to_idx)].copy()
        if subset.empty:
            continue

        x_test = transform_features(subset, feature_cols, means_map[param_name], stds_map[param_name])
        y_true = np.array([label_to_idx[str(v)] for v in subset[label_column]], dtype=np.int32)

        clf = xgb.XGBClassifier()
        clf.load_model(str(pkg_dir / meta["artifact_file"]))
        y_pred = clf.predict(x_test)

        per_parameter[param_name] = evaluate_predictions(y_true, y_pred, classes)

    report = {
        "model_version": manifest["model_version"],
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "test_dataset": str(test_data_path),
        "confidence_calibrated": bool(manifest.get("confidence_calibrated", False)),
        "per_parameter_performance": per_parameter,
        "disclaimer": (
            "Research evaluation on held-out test split only. "
            "Not validated for clinical diagnosis or treatment decisions."
        ),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate trained XGBoost urinalysis models.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--test-data", type=Path, required=True)
    parser.add_argument("--report-out", type=Path, default=Path("data/exports/evaluation_report.json"))
    args = parser.parse_args()

    report = evaluate_model_package(args.manifest, args.test_data, args.report_out)
    print(f"Evaluation report written to {args.report_out} ({len(report['per_parameter_performance'])} parameter(s)).")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
