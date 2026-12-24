# NALAM THEDI (RG-QAUS) — System Architecture

> **Research Prototype Notice:** NALAM THEDI is an offline-first healthcare research decision-support prototype. It is not validated for clinical diagnosis or patentability claims.

## High-Level Architecture

```mermaid
flowchart LR
  UI["React + Vite + Tailwind CSS (:5173)"] -->|"Vite Proxy /api & /health"| API["FastAPI Backend (:8000)"]
  API --> DB["SQLite (data/nalam_thedi.db)"]
  API --> UP["Original Images (data/uploads/{sample_id}/)"]
  API --> ML["ml/ Pipeline (OpenCV, YOLOv8, LAB/HSV, XGBoost, Validation)"]
  ML --> MOD["Real Model Weights (data/models/)"]
  ML --> EXP["Exports (data/exports/{vision,features,predictions,decisions,reports}/)"]
```

## Layer Separation

| Layer | Location | Responsibility |
|-------|----------|----------------|
| Presentation | `frontend/src/` | Clinical laboratory dashboard, intake, acquisition, vision, features, comparison, reports, audit trail, diagnostics |
| API & Routing | `backend/app/api/` | Typed REST endpoints (`/health`, `/api/v1/*`, `/api/samples`, `/api/images`, `/api/vision`, `/api/features`, `/api/predictions`, `/api/analyser`, `/api/validation`, `/api/decision`, `/api/reports`, `/api/audit`) |
| Core & Config | `backend/app/core/` | Environment settings (`.env`), structured offline logging, standardized JSON exception handlers |
| Persistence | `backend/app/database/`, `backend/app/models/` | SQLAlchemy 2.x SQLite engine (`PRAGMA foreign_keys=ON; journal_mode=WAL`) |
| Business Services | `backend/app/services/` | Transactional sample management, secure storage, vision/feature/prediction/validation/decision/report orchestration |
| ML & Computer Vision | `ml/` | Model-independent OpenCV preprocessing & IQA, YOLOv8 detector interface, LAB/HSV colour extractor, XGBoost training/evaluation/prediction, comparator, decision engine |
| Local Storage | `data/` | `uploads/`, `models/`, `exports/` (offline-only, ignored by git) |

## Offline-First Guarantee

- Zero external font CDNs, analytics SDKs, or cloud APIs are used anywhere in `frontend/` or `backend/`.
- All images, SQLite tables, model artifacts, JSON analysis outputs, and PDF reports reside strictly on the local filesystem.
- The application continues operating normally with network access disabled once dependencies are installed.

## Data Retention & Deletion Policy

- Deleting a sample via `DELETE /api/samples/{sample_id}` transactionally deletes the `sample` row, cascades all linked SQLite child rows (`strip_record`, `image_record`, `parameter_result`, `analyser_result`, `validation_record`, `quality_event`), and removes local artifacts under `data/uploads/{sample_id}/`, `data/exports/vision/{image_id}/`, `data/exports/features/{sample_id}/`, `data/exports/predictions/{sample_id}/`, and `data/exports/decisions/{sample_id}/`.
- **Retained intentionally for traceability:** append-only `audit_logs` entries (including `SAMPLE_DELETED`) and previously generated archival PDF reports under `data/exports/reports/`.
- No patient names, phone numbers, addresses, or personal identifiers are required or stored.
