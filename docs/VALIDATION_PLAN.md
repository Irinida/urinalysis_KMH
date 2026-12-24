# NALAM THEDI (RG-QAUS) — Validation & Calibration Plan

## 1. Non-Clinical Research Scope
NALAM THEDI is a research prototype. No clinical accuracy, diagnostic sensitivity/specificity, regulatory compliance, or patentability claims are made.

## 2. Planned Laboratory Confirmation Prerequisites
Before training or running live validation studies:
1. Obtain manufacturer package insert for the exact Roche Combur 10 variant used by the hospital laboratory.
2. Populate and sign off all 10 entries in a copy of `ml/prediction/parameter_dictionary.template.json` (`confirmed_by_laboratory: true`).
3. Confirm the exact automated urinalysis analyser model, CSV export headers, units, and any verified method-equivalence mappings.

## 3. Image Quality Threshold Calibration
1. Collect representative pilot strip images (baseline and reacted) across target lighting and camera devices.
2. Double-label image suitability (acceptable vs. recapture: blur, glare, exposure, misalignment, truncation).
3. Analyse logged `quality_assessment.metrics` distributions to select ROC-informed operating points.
4. Keep `quality_score: null` until validated on a held-out dataset.

## 4. Model Training & Evaluation Protocol
- **Dataset splitting:** Strictly group-level (`sample_id` or patient-independent group) via `ml/training/preprocessing.py` so multiple images of the same strip never span train, validation, and test splits.
- **Metrics:** Per-parameter accuracy, macro/weighted precision, recall, F1 score, and full confusion matrix on an independent held-out test set (`ml/training/evaluate.py`).
- **Confidence calibration:** Raw probabilities are withheld (`confidence: null`) until Brier score / reliability diagrams / temperature or isotonic calibration are verified on validation data and checked on the held-out set.

## 5. Analyser Comparison Safeguards
- Analyser measurements are treated as reference data for review, **never** infallible ground truth.
- Incompatible units/categories are flagged `NOT_COMPARABLE` rather than forced into agreement/discrepancy.
- AI predictions are never overwritten by analyser results.
- Calibration eligibility requires all 5 criteria (`identity_verified`, `images_pass_quality_checks`, `analyser_reference_valid_and_compatible`, `comparison_complete`, and explicit `researcher_approved`). Automatic retraining is permanently disabled (`auto_retrain_permitted: false`).
