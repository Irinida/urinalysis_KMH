# NALAM THEDI (RG-QAUS) — ML & Computer Vision Pipeline

## Pipeline Overview

1. **Preprocessing (`ml/preprocessing/image_preprocessor.py`)**
   - Opens original image read-only with EXIF orientation correction (`ImageOps.exif_transpose`).
   - Operates strictly on an in-memory working copy (resizing, CLAHE LAB lightness inspection copy, blur Laplacian variance, luminance/exposure ratios, HSV glare pixel fraction, Canny + Otsu border-safe strip localisation).
2. **Image Quality Assessment (`ml/preprocessing/quality_assessment.py`, `config.py`)**
   - Flags `LOW_RESOLUTION`, `BLUR_DETECTED`, `OVEREXPOSURE`, `UNDEREXPOSURE`, `GLARE_DETECTED`, `STRIP_NOT_CLEARLY_VISIBLE`, `MISALIGNED_STRIP`, `POSSIBLE_OBSTRUCTION_OR_TRUNCATION`, and `ORIENTATION_CORRECTED_FROM_EXIF`.
   - Returns `quality_score: null` and `thresholds_calibrated: false`. See `docs/vision_calibration.md` for experimental calibration steps.
3. **Ten-Pad Detection & Extraction (`ml/detection/pad_detector.py`, `pad_extractor.py`)**
   - Loads Ultralytics YOLOv8 weights strictly from `data/models/best.pt`.
   - When missing, returns `detection_status: "model_not_configured"`, `detected_pad_count: 0`, `detections: []` (zero fabricated boxes).
   - When present, maps boxes back to original resolution, orders pads along the strip axis (`1..N`), saves an annotated copy, and crops each pad to `data/exports/vision/{image_id}/pads/pad_XX.png`.
4. **Colour Intelligence (`ml/features/colour_extractor.py`, `baseline_comparison.py`)**
   - Trims pad borders (`border_margin_ratio=0.18` default) to exclude housing/background pixels.
   - Extracts robust medians + IQR/MAD/std in float32 **CIE L\*a\*b\*** (`L*`: 0–100, `a*/b*`: −127–127) and **circular HSV** (`H`: 0–360°, `S/V`: 0–100%).
   - Pairs reacted pads strictly with baseline pads of the **exact same `sample_id`, `strip_id`, `pad_index`, and `class_label`**, computing `ΔL*`, `Δa*`, `Δb*`, `CIE76 ΔE76`, `CIEDE2000 ΔE00`, circular `ΔH°`, `ΔS`, and `ΔV`.
   - When baseline is absent, marks `baseline_available: false` / `comparison_status: "baseline_unavailable"` with no fabricated baseline values.
5. **Prediction Engine (`ml/prediction/predictor.py`, `parameter_dictionary.py`)**
   - Requires a laboratory-confirmed parameter dictionary (`ml/prediction/parameter_dictionary.template.json` starts with `confirmed_by_laboratory: false`).
   - Requires a real XGBoost model package (`manifest.json` + artifact files) in `data/models/`.
   - Validates feature completeness and finiteness before inference.
   - Returns `confidence: null` unless `manifest.confidence_calibrated` is explicitly validated `true`.
6. **Leakage-Free Training & Evaluation (`ml/training/`)**
   - `config.py`: `TrainingConfig`
   - `preprocessing.py`: `GroupShuffleSplit` on `sample_id`/subject group (zero group overlap guaranteed across train/val/test); scaler fit strictly on training split.
   - `train.py`: Trains per-parameter `XGBClassifier` models from real labelled data and saves `manifest.json` + `held_out_test_split.csv`.
   - `evaluate.py`: Reports accuracy, macro/weighted precision, recall, F1 score, confusion matrix, and per-parameter metrics on the independent held-out test set.

## Current Model Artifacts Present

- **`data/models/best.pt` (YOLOv8):** **Not present** (directory empty except `.gitkeep`).
- **XGBoost parameter model package (`data/models/*/manifest.json`):** **Not present**.
- **`xgboost` Python package:** **Not installed** in the current environment (`pip install -r ml/requirements-ml.txt` when ready to train).
