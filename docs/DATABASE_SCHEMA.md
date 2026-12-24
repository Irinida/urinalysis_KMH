# NALAM THEDI (RG-QAUS) — Database Schema

Engine: **SQLite 3** (`data/nalam_thedi.db`), accessed via **SQLAlchemy 2.x** with:
- `PRAGMA foreign_keys=ON;`
- `PRAGMA journal_mode=WAL;`

## Entity Relationship Diagram

```mermaid
erDiagram
  sample ||--o{ strip_record : has
  strip_record ||--o{ image_record : captures
  strip_record ||--o{ parameter_result : yields
  sample ||--o{ analyser_result : links
  sample ||--o{ validation_record : compares
  sample ||--o{ quality_event : logs
```

## Core Tables (`backend/app/models/entities.py`)

| Table | Primary Key | Foreign Keys | Key Constraints & Purpose |
|-------|-------------|--------------|---------------------------|
| `sample` | `sample_id` | — | Coded de-identified urine sample; `CHECK sample_status IN ('registered','baseline_captured','reacted_captured','analyzed','flagged','reviewed','archived')` |
| `strip_record` | `strip_id` | `sample_id → sample.sample_id (CASCADE)` | Roche strip metadata (`brand`, `strip_variant`, `lot_number`, `expiry_date`); unique `(sample_id, brand, strip_variant, lot_number, expiry_date)` |
| `image_record` | `image_id` | `strip_id → strip_record.strip_id (CASCADE)` | Baseline/reacted image metadata; `CHECK capture_stage IN ('baseline','reacted')`; unique `(strip_id, capture_stage, image_path)` |
| `parameter_result` | `result_id` | `strip_id → strip_record.strip_id (CASCADE)` | Real AI model predictions only; unique `(strip_id, parameter_name, model_version)` |
| `analyser_result` | `reference_id` | `sample_id → sample.sample_id (CASCADE)` | Matched automated analyser reference records (`csv_import` / `manual_entry`) |
| `validation_record` | `validation_id` | `sample_id → sample.sample_id (CASCADE)` | AI vs analyser comparison snapshots and agreement statuses |
| `quality_event` | `event_id` | `sample_id → sample.sample_id (CASCADE)` | Quality review flags and decision gate warnings |
| `model_version` | `model_id` | — | Registry for verified trained models; unique `(model_name, version)` |

## Audit Trail (`backend/app/models/foundation.py`)

| Table | Primary Key | Purpose |
|-------|-------------|---------|
| `audit_logs` | `id` (autoincrement) | Append-only chronological audit trail (`action`, `entity_type`, `entity_id`, `actor`, `details`, `created_at`). Not cascaded on sample deletion. |

Legacy Prompt 01 foundation tables (`samples`, `reagent_strips`) remain harmlessly unused in SQLite for backward compatibility without breaking prior migrations.

## Deletion & Retention Rules

- Sample deletion cascades through SQLite foreign keys and deletes linked `data/uploads/{sample_id}/` and `data/exports/{vision,features,predictions,decisions}/` artifacts.
- `audit_logs` rows and archival PDF files in `data/exports/reports/` are retained for research traceability.
