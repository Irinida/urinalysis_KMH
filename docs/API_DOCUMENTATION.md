# NALAM THEDI (RG-QAUS) — API Documentation

Interactive OpenAPI documentation is served locally at **`http://127.0.0.1:8000/docs`** when FastAPI is running.

All error responses use the standardized JSON envelope:
```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable explanation",
    "path": "/api/...",
    "timestamp": "2026-12-22T09:00:00+00:00"
  }
}
```

## System Health & Overview
| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/` | Root metadata and links |
| `GET` | `/health` | Lightweight liveness check |
| `GET` | `/api/v1/health` | Detailed API, SQLite, storage directory, and `data/models/` artifact health |
| `GET` | `/api/v1/health/db` | SQLite connectivity (`SELECT 1`) and table list |
| `GET` | `/api/v1/system/overview` | Live dashboard KPI counts, ML stack probe, and recent audit events |

## Sample Management (`/api/samples`)
| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/samples/next-id` | Preview next auto-generated coded sample ID (`NT-YYYYMMDD-NNNN`) |
| `POST` | `/api/samples` | Create coded `SAMPLE` + Roche `STRIP_RECORD` atomically (`201`, `409` duplicate, `422` validation) |
| `GET` | `/api/samples` | List samples (`?search=`, `?status=`, `?limit=`, `?offset=`) with derived workflow statuses |
| `GET` | `/api/samples/{sample_id}` | Full sample detail with linked strips, images, results, references, validations, quality events, and audit logs |
| `PUT` | `/api/samples/{sample_id}` | Update sample status, research notes, and/or strip metadata |
| `DELETE` | `/api/samples/{sample_id}` | Cascade-delete sample + linked local upload/export artifacts; retains `audit_logs` and archival PDFs |

## Image Acquisition (`/api/images`)
| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/images/upload` | Multipart upload (`sample_id`, `strip_id`, `capture_stage`: `baseline`/`reacted`, `file`: JPEG/PNG/WebP ≤15 MB) |
| `GET` | `/api/images/{image_id}` | Image metadata, EXIF availability, SHA-256, and `file_url` |
| `GET` | `/api/images/{image_id}/file` | Serve exact unmodified stored image bytes (`X-Content-Type-Options: nosniff`) |
| `GET` | `/api/images/sample/{sample_id}` | List baseline and reacted images linked to a sample |
| `DELETE` | `/api/images/{image_id}` | Delete image record and stored file safely |

## Computer Vision & Ten-Pad Detection (`/api/vision`)
| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/vision/analyze/{image_id}` | Run OpenCV preprocessing, uncalibrated IQA (`quality_score: null`), YOLOv8 detection (`model_not_configured` if `best.pt` absent), and pad extraction |
| `GET` | `/api/vision/results/{image_id}` | Retrieve persisted vision analysis JSON |
| `GET` | `/api/vision/artifacts/{image_id}/{path}` | Safely serve `annotated.png` or `pads/pad_XX.png` |

## Colour Feature Extraction (`/api/features`)
| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/features/extract/{image_id}` | Extract border-excluded median/IQR/MAD CIE L*a*b* and circular HSV features; pair with same-strip baseline if available |
| `GET` | `/api/features/sample/{sample_id}` | Retrieve all extracted feature sets for a sample |

## AI Prediction Engine (`/api/predictions`)
| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/predictions/model-status` | Check real trained XGBoost manifest and `xgboost` package availability |
| `POST` | `/api/predictions/analyze/{sample_id}` | Run real trained model prediction or return `MODEL_NOT_CONFIGURED` (never fabricates predictions) |
| `GET` | `/api/predictions/sample/{sample_id}` | Retrieve latest prediction record |

## Automated Analyser Reference & Validation (`/api/analyser`, `/api/validation`)
| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/analyser/import` | Configurable CSV import (`file`, optional `analyser_model`, `column_mapping` JSON) |
| `POST` | `/api/analyser/manual-entry` | Authorised manual reference entry (`409` on duplicate) |
| `GET` | `/api/analyser/sample/{sample_id}` | List analyser reference records for a sample |
| `POST` | `/api/validation/compare/{sample_id}` | Compare AI predictions vs compatible analyser references without overwriting AI outputs |
| `GET` | `/api/validation/sample/{sample_id}` | Retrieve stored validation comparison snapshot |

## Quality-Gated Decision Engine (`/api/decision`)
| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/decision/evaluate/{sample_id}` | Evaluate all 6 decision statuses and calibration research eligibility |
| `GET` | `/api/decision/{sample_id}` | Retrieve latest decision evaluation |

## Research Reports (`/api/reports`) & Audit History (`/api/audit`)
| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/reports/generate/{sample_id}` | Generate multi-page A4 PDF research report with mandatory disclaimer |
| `GET` | `/api/reports` | List generated local PDF reports |
| `GET` | `/api/reports/download/{filename}` | Download PDF securely (`application/pdf`, `nosniff`) |
| `GET` | `/api/audit` | Chronological read-only append-only audit trail (`?action=`, `?sample_id=`, `?limit=`, `?offset=`) |
| `POST` | `/api/audit/manual-review` | Append a qualified manual review record (`MANUAL_REVIEW_RECORDED`) |

No `PUT`, `PATCH`, or `DELETE` endpoints exist for `/api/audit`.
