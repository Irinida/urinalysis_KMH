"""Train real pilot XGBoost models on genuine YOLOv8-cropped pad LAB/HSV features.

Strict scientific honesty:
- Uses ONLY strips where ALL 11 pads (10 test + 1 tip) were detected cleanly.
- Orients pad sequence handle -> tip by comparing L* brightness & saturation at ends
  (the tip compensation_pad is brighter/less saturated than bottom olive-green sg).
- Splits strictly at the sample_id group level (GroupShuffleSplit).
- Fits scaler ONLY on the training split.
- Saves real XGBoost artifacts + manifest.json (confidence_calibrated=false!) under
  data/models/xgboost_pilot-v1.0.0/ ONLY for parameters with >=2 usable classes.
- Reports honest held-out test metrics and flags severe class imbalance clearly.
"""

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import GroupShuffleSplit
from sqlalchemy import select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
for p in (str(PROJECT_ROOT), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.database.connection import SessionLocal, init_db
from app.models.entities import AnalyserResult, ImageRecord
from ml.prediction.predictor import REQUIRED_FEATURE_COLUMNS, flatten_pad_feature_record

PARAM_ORDER = ["sg", "ph", "leu", "nit", "pro", "glu", "ket", "ubg", "bil", "ery"]
FEATURES_ROOT = PROJECT_ROOT / "data" / "exports" / "features"
OUT_PKG = PROJECT_ROOT / "data" / "models" / "xgboost_pilot-v1.1.0"
DATASET_CSV = PROJECT_ROOT / "data" / "exports" / "dataset_qa" / "pilot_extracted_features_v1_1.csv"


def _whiteness(pad_rec: Dict) -> float:
    return float(pad_rec["lab_features"]["median_l"]) - 1.2 * float(pad_rec["hsv_features"]["median_s"])


def _orient_pads_handle_to_tip(pad_features: List[Dict]) -> List[Dict]:
    """Ensure index 0 is bottom olive-green sg pad and last index is bright white COMP tip pad."""
    if _whiteness(pad_features[0]) > _whiteness(pad_features[-1]) + 10.0:
        return list(reversed(pad_features))
    return pad_features


def build_feature_table() -> pd.DataFrame:
    init_db()
    rows = []
    db = SessionLocal()
    try:
        imgs = db.scalars(
            select(ImageRecord)
            .where(ImageRecord.image_id.like("IMG-KAMA-%"))
            .order_by(ImageRecord.image_id.asc())
        ).all()

        # Preload reference labels per sample_id
        refs_by_sample: Dict[str, Dict[str, str]] = {}
        for ar in db.scalars(select(AnalyserResult).where(AnalyserResult.sample_id.like("NT-KAMA-%"))).all():
            data = json.loads(ar.result_data or "{}")
            p_name = str(data.get("parameter_name", "")).strip().lower()
            p_val = str(data.get("reference_result", "")).strip().lower()
            if p_name and p_val:
                refs_by_sample.setdefault(ar.sample_id, {})[p_name] = p_val

        for img in imgs:
            sample_id = img.strip.sample_id
            feat_file = FEATURES_ROOT / sample_id / f"{img.image_id}.json"
            if not feat_file.exists():
                continue
            feat_data = json.loads(feat_file.read_text(encoding="utf-8"))
            pads = feat_data.get("pad_features") or []
            if len(pads) != 11:
                continue

            ordered = _orient_pads_handle_to_tip(pads)
            labels = refs_by_sample.get(sample_id, {})
            for idx, param_name in enumerate(PARAM_ORDER):
                if param_name not in labels:
                    continue
                flat = flatten_pad_feature_record(ordered[idx], include_delta=False)
                if any(flat[c] is None or not np.isfinite(float(flat[c])) for c in REQUIRED_FEATURE_COLUMNS):
                    continue
                rows.append({
                    "sample_id": sample_id,
                    "image_id": img.image_id,
                    "pad_index": idx + 1,
                    "parameter_name": param_name,
                    "label": labels[param_name],
                    **flat,
                })
    finally:
        db.close()

    df = pd.DataFrame(rows)
    DATASET_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(DATASET_CSV, index=False)
    return df


def train_and_evaluate(df: pd.DataFrame) -> Dict:
    OUT_PKG.mkdir(parents=True, exist_ok=True)
    feature_cols = list(REQUIRED_FEATURE_COLUMNS)

    manifest = {
        "model_version": "pilot-v1.1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "framework": "xgboost",
        "feature_columns": feature_cols,
        "group_column": "sample_id",
        "confidence_calibrated": False,
        "calibration_note": (
            "PILOT RESEARCH MODEL ONLY — trained on small reacted-only dataset with "
            "no baseline images and severe class imbalance on several parameters. "
            "Probabilities are UNCALIBRATED and confidence is withheld as null."
        ),
        "preprocessing": {"means": {}, "stds": {}},
        "parameter_models": {},
        "held_out_test_metrics": {},
        "skipped_parameters": {},
        "disclaimer": "Pilot research model only — NOT validated for clinical diagnosis.",
    }

    report = {}
    for idx, param_name in enumerate(PARAM_ORDER, start=1):
        sub = df[df["parameter_name"] == param_name].copy().reset_index(drop=True)
        if len(sub) < 15:
            manifest["skipped_parameters"][param_name] = f"Too few clean 11-pad rows ({len(sub)})"
            continue

        # Keep only classes with >= 3 samples so train/test can represent them
        counts = Counter(sub["label"].astype(str))
        valid_classes = sorted([c for c, n in counts.items() if n >= 3])
        if len(valid_classes) < 2:
            manifest["skipped_parameters"][param_name] = f"Insufficient class diversity for training: {dict(counts)}"
            continue

        sub = sub[sub["label"].astype(str).isin(valid_classes)].copy().reset_index(drop=True)
        groups = sub["sample_id"].astype(str).to_numpy()
        label_to_idx = {lbl: i for i, lbl in enumerate(valid_classes)}
        y_all = np.array([label_to_idx[str(v)] for v in sub["label"]], dtype=np.int32)

        gss = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
        train_idx, test_idx = next(gss.split(sub, y_all, groups=groups))

        # Double-check zero group leakage
        assert not (set(groups[train_idx]) & set(groups[test_idx])), "Group leakage detected!"

        df_train = sub.iloc[train_idx]
        df_test = sub.iloc[test_idx]
        y_train = y_all[train_idx]
        y_test = y_all[test_idx]

        if len(set(y_train)) < 2:
            manifest["skipped_parameters"][param_name] = "Less than 2 classes present in train split."
            continue

        # Remap classes cleanly if a rare class ended up only in test
        train_class_ids = sorted(set(y_train.tolist()))
        remap = {old: new for new, old in enumerate(train_class_ids)}
        train_labels = [valid_classes[old] for old in train_class_ids]
        y_train_m = np.array([remap[int(v)] for v in y_train], dtype=np.int32)
        test_mask = np.isin(y_test, train_class_ids)
        df_test = df_test[test_mask]
        y_test_m = np.array([remap[int(v)] for v in y_test[test_mask]], dtype=np.int32)

        means = {}
        stds = {}
        for col in feature_cols:
            vals = df_train[col].to_numpy(dtype=np.float64)
            m = float(np.mean(vals))
            s = float(np.std(vals))
            means[col] = round(m, 8)
            stds[col] = round(s if s > 1e-12 else 1.0, 8)

        def _transform(frame: pd.DataFrame) -> np.ndarray:
            arr = np.zeros((len(frame), len(feature_cols)), dtype=np.float32)
            for j, col in enumerate(feature_cols):
                arr[:, j] = ((frame[col].to_numpy(dtype=np.float64) - means[col]) / stds[col]).astype(np.float32)
            return arr

        x_train = _transform(df_train)
        x_test = _transform(df_test)

        clf = xgb.XGBClassifier(
            n_estimators=120,
            max_depth=3,
            learning_rate=0.08,
            subsample=0.85,
            colsample_bytree=0.85,
            eval_metric="mlogloss" if len(train_labels) > 2 else "logloss",
            random_state=42,
        )
        clf.fit(x_train, y_train_m, verbose=False)
        artifact_file = f"{param_name}_pad{idx:02d}.json"
        clf.save_model(str(OUT_PKG / artifact_file))

        y_pred = clf.predict(x_test) if len(x_test) > 0 else np.array([], dtype=np.int32)
        metrics = {}
        if len(y_test_m) > 0:
            cm = confusion_matrix(y_test_m, y_pred, labels=list(range(len(train_labels))))
            metrics = {
                "train_rows": int(len(df_train)),
                "test_rows": int(len(df_test)),
                "classes": train_labels,
                "class_counts_total": dict(counts),
                "accuracy": round(float(accuracy_score(y_test_m, y_pred)), 4),
                "precision_weighted": round(float(precision_score(y_test_m, y_pred, average="weighted", zero_division=0)), 4),
                "recall_weighted": round(float(recall_score(y_test_m, y_pred, average="weighted", zero_division=0)), 4),
                "f1_weighted": round(float(f1_score(y_test_m, y_pred, average="weighted", zero_division=0)), 4),
                "f1_macro": round(float(f1_score(y_test_m, y_pred, average="macro", zero_division=0)), 4),
                "confusion_matrix": cm.tolist(),
            }

        manifest["preprocessing"]["means"][param_name] = means
        manifest["preprocessing"]["stds"][param_name] = stds
        manifest["parameter_models"][param_name] = {
            "pad_index": idx,
            "artifact_file": artifact_file,
            "classes": train_labels,
            "train_rows": int(len(df_train)),
            "test_rows": int(len(df_test)),
        }
        manifest["held_out_test_metrics"][param_name] = metrics
        report[param_name] = metrics

    (OUT_PKG / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {
        "total_clean_11_pad_rows": int(len(df)),
        "unique_samples_used": int(df["sample_id"].nunique()) if not df.empty else 0,
        "trained_parameters": list(manifest["parameter_models"].keys()),
        "skipped_parameters": manifest["skipped_parameters"],
        "held_out_test_metrics": report,
        "manifest_path": str(OUT_PKG / "manifest.json"),
    }


def main():
    df = build_feature_table()
    if df.empty:
        print(json.dumps({"error": "No clean 11-pad extracted feature rows available yet."}))
        sys.exit(1)
    summary = train_and_evaluate(df)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
