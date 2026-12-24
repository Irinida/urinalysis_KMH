"""CLI training script for per-parameter XGBoost urinalysis strip classifiers.

Requires REAL labelled research data and a laboratory-confirmed parameter dictionary.
Never fabricates synthetic clinical training data.

Usage:
    python -m ml.training.train \
        --data path/to/labelled_features.csv \
        --dictionary path/to/confirmed_parameter_dictionary.json \
        --output-dir data/models \
        --version xgb-1.0.0 \
        --group-column sample_id
"""

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from ml.prediction.parameter_dictionary import (
    load_parameter_dictionary,
    validate_parameter_dictionary,
)
from ml.training.config import TrainingConfig
from ml.training.evaluate import evaluate_predictions
from ml.training.preprocessing import (
    fit_scaler,
    group_split_indices,
    transform_features,
)


def train_models(
    data_path: Path,
    dictionary_path: Path,
    output_dir: Path,
    config: TrainingConfig,
) -> Path:
    if importlib.util.find_spec("xgboost") is None:
        raise RuntimeError(
            "Package 'xgboost' is not installed. Install via: pip install -r ml/requirements-ml.txt"
        )
    import xgboost as xgb

    param_dict = load_parameter_dictionary(dictionary_path)
    dict_ok, dict_issues = validate_parameter_dictionary(param_dict)
    if not dict_ok:
        raise ValueError(f"Unconfirmed or invalid parameter dictionary: {'; '.join(dict_issues)}")

    if data_path.suffix.lower() == ".csv":
        df = pd.read_csv(data_path)
    elif data_path.suffix.lower() in {".jsonl", ".json"}:
        df = pd.read_json(data_path, lines=data_path.suffix.lower() == ".jsonl")
    else:
        raise ValueError("Dataset must be .csv, .json, or .jsonl.")

    required_meta = {
        config.group_column,
        config.label_column,
        config.pad_index_column,
        config.parameter_column,
    }
    missing_meta = required_meta - set(df.columns)
    if missing_meta:
        raise ValueError(f"Dataset missing required metadata columns: {sorted(missing_meta)}")

    model_pkg_dir = output_dir / f"xgboost_{config.model_version}"
    model_pkg_dir.mkdir(parents=True, exist_ok=True)

    feature_cols = config.feature_columns
    manifest = {
        "model_version": config.model_version,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "framework": "xgboost",
        "feature_columns": feature_cols,
        "group_column": config.group_column,
        "confidence_calibrated": False,
        "calibration_note": (
            "Raw XGBoost probabilities are NOT calibrated confidence scores. "
            "Set confidence_calibrated=true only after formal held-out calibration evaluation."
        ),
        "parameter_dictionary": param_dict,
        "preprocessing": {"means": {}, "stds": {}},
        "parameter_models": {},
        "held_out_test_metrics": {},
        "disclaimer": "Research evaluation only. Not validated for clinical diagnosis.",
    }

    test_records = []

    for param_entry in param_dict["parameters"]:
        param_name = param_entry["parameter_name"]
        pad_index = int(param_entry["pad_index"])
        subset = df[df[config.parameter_column] == param_name].copy().reset_index(drop=True)
        if subset.empty:
            print(f"[SKIP] No labelled rows for parameter '{param_name}'.")
            continue

        groups = subset[config.group_column].astype(str).to_numpy()
        train_idx, val_idx, test_idx = group_split_indices(
            groups,
            val_size=config.val_size,
            test_size=config.test_size,
            random_seed=config.random_seed,
        )

        df_train = subset.iloc[train_idx].copy()
        df_val = subset.iloc[val_idx].copy()
        df_test = subset.iloc[test_idx].copy()

        classes = sorted(df_train[config.label_column].astype(str).unique().tolist())
        if len(classes) < 2:
            print(f"[SKIP] Parameter '{param_name}' has <2 classes in training split.")
            continue

        label_to_idx = {label: i for i, label in enumerate(classes)}
        df_val = df_val[df_val[config.label_column].astype(str).isin(label_to_idx)].copy()
        df_test = df_test[df_test[config.label_column].astype(str).isin(label_to_idx)].copy()

        means, stds = fit_scaler(df_train, feature_cols)
        x_train = transform_features(df_train, feature_cols, means, stds)
        y_train = np.array([label_to_idx[str(v)] for v in df_train[config.label_column]], dtype=np.int32)

        x_val = transform_features(df_val, feature_cols, means, stds) if not df_val.empty else None
        y_val = (
            np.array([label_to_idx[str(v)] for v in df_val[config.label_column]], dtype=np.int32)
            if not df_val.empty
            else None
        )

        clf = xgb.XGBClassifier(**config.xgb_params)
        if x_val is not None and y_val is not None and len(y_val) > 0:
            clf.fit(x_train, y_train, eval_set=[(x_val, y_val)], verbose=False)
        else:
            clf.fit(x_train, y_train, verbose=False)

        safe_slug = "".join(c.lower() if c.isalnum() else "_" for c in param_name).strip("_")
        artifact_file = f"{safe_slug}_pad{pad_index:02d}.json"
        clf.save_model(str(model_pkg_dir / artifact_file))

        manifest["preprocessing"]["means"][param_name] = means
        manifest["preprocessing"]["stds"][param_name] = stds
        manifest["parameter_models"][param_name] = {
            "pad_index": pad_index,
            "artifact_file": artifact_file,
            "classes": classes,
            "train_rows": int(len(df_train)),
            "val_rows": int(len(df_val)),
            "test_rows": int(len(df_test)),
            "train_groups": int(len(np.unique(groups[train_idx]))),
            "val_groups": int(len(np.unique(groups[val_idx]))),
            "test_groups": int(len(np.unique(groups[test_idx]))),
        }

        if not df_test.empty:
            x_test = transform_features(df_test, feature_cols, means, stds)
            y_test = np.array([label_to_idx[str(v)] for v in df_test[config.label_column]], dtype=np.int32)
            y_pred = clf.predict(x_test)
            manifest["held_out_test_metrics"][param_name] = evaluate_predictions(
                y_true=y_test,
                y_pred=y_pred,
                class_labels=classes,
            )
            test_records.append(df_test)

    manifest_path = model_pkg_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    if test_records:
        held_out_df = pd.concat(test_records, ignore_index=True)
        held_out_df.to_csv(model_pkg_dir / "held_out_test_split.csv", index=False)

    print(f"Saved model package and manifest to: {model_pkg_dir}")
    return manifest_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Train leakage-free XGBoost urinalysis strip models.")
    parser.add_argument("--data", type=Path, required=True, help="Labelled research dataset (.csv/.json/.jsonl)")
    parser.add_argument("--dictionary", type=Path, required=True, help="Confirmed parameter dictionary JSON")
    parser.add_argument("--output-dir", type=Path, default=Path("data/models"))
    parser.add_argument("--version", type=str, default="xgb-0.1.0")
    parser.add_argument("--group-column", type=str, default="sample_id")
    parser.add_argument("--no-delta", action="store_true", help="Exclude baseline-referenced Delta features")
    args = parser.parse_args()

    cfg = TrainingConfig(
        model_version=args.version,
        group_column=args.group_column,
        include_delta_features=not args.no_delta,
    )
    train_models(args.data, args.dictionary, args.output_dir, cfg)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
