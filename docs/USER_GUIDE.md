# NALAM THEDI (RG-QAUS) — User Guide

## Starting the Application Locally (Offline)

### Terminal 1 — FastAPI Backend
```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- API root: `http://127.0.0.1:8000/`
- Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`

### Terminal 2 — React Frontend
```powershell
cd frontend
npm run dev
```
- Dashboard URL: **`http://localhost:5173`**

---

## Step-by-Step Laboratory Workflow

1. **Dashboard:** Confirm top-right badge shows **API Connected** and SQLite shows **Connected**. All 6 KPI cards reflect live database records.
2. **Register Sample:** Use the auto-generated coded Sample ID (`NT-YYYYMMDD-NNNN`). Select the Roche strip variant, enter Lot Number and non-past Expiry Date, add optional research notes (never patient names/phones/addresses), and click **Register Sample**.
3. **Image Acquisition:** Select the Sample ID and Strip ID, choose **Baseline (Unused)** or **Reacted**, capture with the device camera or upload a JPEG/PNG/WebP (≤15 MB), review the preview, and click **Confirm & Save Image**. Multiple images per stage are supported; original bytes are preserved untouched.
4. **Image Analysis:** Select the sample and image, click **Run Vision Analysis**. Inspect uncalibrated quality flags (`quality_score: null`) and YOLOv8 detection status (`model_not_configured` until `data/models/best.pt` is supplied).
5. **Colour Features:** Select the sample and analyzed image, click **Extract Features**. View border-excluded median CIE L*a*b*, circular HSV features, pad crops, and baseline vs reacted ΔE76 / ΔE00 comparisons.
6. **Sample Detail → AI Predictions:** Click **Run Prediction** to invoke a configured XGBoost model package (or confirm `MODEL_NOT_CONFIGURED` honestly when weights are absent).
7. **Analyser Comparison:** Select the sample, enter authorised reference readings via **Manual Entry** or **CSV Import** (configurable column mapping), and click **Run Comparison**. Discrepancies and `NOT_COMPARABLE` units are flagged cleanly without overwriting AI outputs.
8. **Sample Detail → Final Decision:** Click **Evaluate Decision** to run the quality-gated decision engine and inspect calibration eligibility safeguards.
9. **Sample Detail → Audit History (Manual Review):** Optionally record a qualified reviewer outcome (`MANUAL_REVIEW_RECORDED`).
10. **Reports:** Select the sample and click **Generate PDF Report** (or click **PDF Report** inside Sample Detail) to create and download a multi-page A4 offline PDF report with the mandatory prototype disclaimer.
11. **Audit History:** Browse the read-only chronological append-only trail across all lifecycle events, filterable by action or Sample ID.
12. **Settings:** Run live diagnostics across `/health`, `/api/v1/health`, and `/api/v1/health/db`.

## Troubleshooting
- **Camera unavailable:** Grant browser camera permission or use **Upload Image File**.
- **`MODEL_NOT_CONFIGURED`:** Expected until real trained YOLOv8 (`data/models/best.pt`) and XGBoost (`data/models/*/manifest.json`) artifacts are placed locally.
- **`xgboost` not installed:** Run `pip install -r ml/requirements-ml.txt` before executing `ml/training/train.py`.
