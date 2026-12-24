# NALAM THEDI — Reference-Guided Quality-Adaptive Urinalysis System (RG-QAUS)

An **offline-first healthcare research prototype** for de-identified Roche Combur 10 reagent-strip urinalysis workflows.

> **Disclaimer:** *This is a research decision-support prototype. Outputs are not a confirmed clinical diagnosis and require appropriate professional review.* No clinical accuracy, regulatory readiness, or patentability claims are made. No fake AI predictions or fabricated detections are generated.

---

## Implemented Modules

1. **Project Foundation & Diagnostics** — FastAPI backend, SQLite (SQLAlchemy 2.x, foreign keys + WAL), `.env` config, health-check endpoints, React + Vite + Tailwind CSS laboratory dashboard.
2. **Sample Management** — Full CRUD for coded samples (`NT-YYYYMMDD-NNNN`) and linked Roche strip records, search/filter, cascade delete with local file cleanup, de-identification safeguards.
3. **Urine Strip Image Acquisition** — Camera capture + file upload for `baseline` and `reacted` stages, verbatim original byte preservation (SHA-256), safe generated filenames, strict path-traversal & MIME/header validation, optional EXIF extraction.
4. **Computer Vision & Ten-Pad Detection** — OpenCV preprocessing working copy, 8-dimension uncalibrated Image Quality Assessment (`quality_score: null`), safe YOLOv8 detector interface (`data/models/best.pt`), pad extraction & annotation on separate copies.
5. **Baseline-Referenced Colour Intelligence** — Border-excluded median + IQR/MAD extraction in float32 CIE L*a*b* and circular HSV, same-strip pad matching, CIE76 `ΔE76` & CIEDE2000 `ΔE00`, honest missing-baseline handling.
6. **Urinalysis AI Prediction Engine (XGBoost)** — Configurable 10-parameter dictionary template (requires lab confirmation), leakage-free group-split training & evaluation scripts (`ml/training/`), strict `MODEL_NOT_CONFIGURED` gating when real trained models are absent.
7. **Automated Analyser Reference Comparison** — Configurable CSV import + authorised manual entry, duplicate protection, unit/category compatibility checks (`NOT_COMPARABLE`), 6 agreement statuses, never overwrites AI predictions.
8. **Quality-Gated Result Verification Engine** — 6 deterministic decision statuses, configurable rules, strict calibration-eligibility safeguards (`researcher_approved: false`, `auto_retrain_permitted: false`).
9. **Research Dashboard, PDF Reports & Append-Only Audit History** — Live DB KPI counters, enriched Sample Records table, 10-section Sample Detail page, offline multi-page A4 PDF reports (Matplotlib `PdfPages`), read-only append-only audit trail with manual review recording.

---

## Documentation Index

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System design, offline guarantee, retention policy
- [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) — Complete REST endpoint reference
- [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — SQLite ER diagram, tables, constraints
- [docs/ML_PIPELINE.md](docs/ML_PIPELINE.md) — OpenCV, YOLOv8, LAB/HSV, XGBoost training/inference, current model state
- [docs/VALIDATION_PLAN.md](docs/VALIDATION_PLAN.md) — Calibration & validation protocol
- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — Operator workflow & troubleshooting
- [docs/vision_calibration.md](docs/vision_calibration.md) — IQA threshold calibration guide

---

## Exact Commands to Run Locally (Offline)

### 1. Start FastAPI Backend
```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
- API root: `http://127.0.0.1:8000/`
- OpenAPI docs: `http://127.0.0.1:8000/docs`

### 2. Start React Frontend
```powershell
cd frontend
npm install   # first time only
npm run dev
```
- Web UI: **`http://localhost:5173`** (proxies `/api` and `/health` to `http://127.0.0.1:8000`)

### 3. Run Automated Tests & Frontend Build
```powershell
# Backend tests (isolated temporary SQLite DBs & temp upload/export dirs)
cd backend
python -m pytest -v

# Frontend production build
cd frontend
npm run build
```

### 4. Optional ML Training Dependencies
```powershell
pip install -r ml/requirements-ml.txt
```

---

## Data Deletion & Retention Policy

- `DELETE /api/samples/{sample_id}` deletes the sample row, cascades all linked SQLite child rows, and removes local files under `data/uploads/{sample_id}/`, `data/exports/vision/{image_id}/`, `data/exports/features/{sample_id}/`, `data/exports/predictions/{sample_id}/`, and `data/exports/decisions/{sample_id}/`.
- Append-only `audit_logs` entries and archival PDF reports under `data/exports/reports/` are intentionally retained for research traceability.
- No patient identifiers are required or stored anywhere in the application.

---

## End-to-End Demonstration Procedure

1. Open `http://localhost:5173` and verify **API Connected** and **SQLite Connected** on the **Dashboard**.
2. Open **Register Sample**, confirm the auto-generated coded ID, select a Roche strip variant, enter a lot number and future expiry date, and submit.
3. Open **Image Acquisition**, select the sample & strip, upload a **Baseline** image and a **Reacted** image, preview, and confirm each save.
4. Open **Image Analysis**, select the reacted image, and click **Run Vision Analysis** to inspect uncalibrated quality flags (`quality_score: null`) and honest YOLOv8 status (`model_not_configured` if `data/models/best.pt` is absent).
5. Open **Colour Features**, select the image, and click **Extract Features** to verify pad-level LAB/HSV extraction (or honest `no_detected_pads` status).
6. Open **Sample Records → View**, click **Run Prediction** in **AI Predictions** to confirm `MODEL_NOT_CONFIGURED` gating.
7. Open **Analyser Comparison**, enter or CSV-import reference measurements (try a duplicate to verify `409` protection), and click **Run Comparison**.
8. Return to **Sample Detail**, click **Evaluate Decision** to inspect the quality-gated verdict and calibration eligibility (`auto_retrain: false`).
9. Record a manual review under **Audit History** tab, then click **PDF Report** and download the generated multi-page A4 PDF.
10. Open **Audit History** in the sidebar to inspect the complete read-only append-only event log.
