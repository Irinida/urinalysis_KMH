"""Prompt 10 Final QA — End-to-End Integration & Failure-Condition Tests.

Covers:
1. Full 14-step workflow (sample -> Roche strip -> baseline -> reacted -> IQA ->
   YOLOv8 gate -> colour feature extraction -> baseline pairing -> prediction gate ->
   analyser import -> validation comparison -> quality decision -> PDF report -> audit trail).
2. All requested failure conditions:
   - Missing baseline image
   - Blurred image
   - Incorrect / unsupported image format
   - Truncated / interrupted image upload (must reject cleanly with zero orphaned files!)
   - Missing YOLO weights (data/models/best.pt)
   - Missing prediction model
   - Incomplete pad detection
   - Duplicate analyser records
   - Missing analyser reference
   - Invalid sample ID & path traversal attempts
   - Incompatible parameter units
3. Deletion & retention behaviour:
   - Deleting a sample cleans up data/uploads/{sample_id}/ and data/exports/{vision,features,predictions,decisions}/
   - Retains append-only audit_logs and archival PDF reports.
"""

import io
import sys
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT, get_settings
from app.database.connection import Base, get_db
from app.main import app

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.validation.decision_engine import evaluate_result_decision


def _future_date() -> str:
    return (date.today() + timedelta(days=120)).isoformat()


def _make_clear_strip_png() -> bytes:
    img = np.full((300, 800, 3), (75, 80, 85), dtype=np.uint8)
    cv2.rectangle(img, (90, 105), (710, 195), (235, 235, 235), -1)
    cv2.rectangle(img, (90, 105), (710, 195), (30, 30, 30), 2)
    for i in range(10):
        px = 116 + i * 58
        cv2.rectangle(img, (px, 122), (px + 40, 178), (80 + i * 12, 180 - i * 8, 120 + i * 6), -1)
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).save(buf, format="PNG")
    return buf.getvalue()


def _make_blurred_strip_png() -> bytes:
    img = np.full((300, 800, 3), (75, 80, 85), dtype=np.uint8)
    cv2.rectangle(img, (90, 105), (710, 195), (235, 235, 235), -1)
    blurred = cv2.GaussianBlur(img, (35, 35), 12)
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(blurred, cv2.COLOR_BGR2RGB)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def qa_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "qa.db"
    upload_dir = tmp_path / "uploads"
    models_dir = tmp_path / "models"
    exports_dir = tmp_path / "exports"
    for d in (upload_dir, models_dir, exports_dir):
        d.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(upload_dir))
    monkeypatch.setattr(settings, "models_dir", str(models_dir))
    monkeypatch.setattr(settings, "exports_dir", str(exports_dir))

    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, upload_dir, exports_dir
    app.dependency_overrides.clear()
    engine.dispose()


def test_complete_e2e_workflow_and_cleanup_on_delete(qa_env) -> None:
    client, upload_dir, exports_dir = qa_env

    # 1–2. Register coded sample with Roche strip record (no patient identifiers required)
    sr = client.post(
        "/api/samples",
        json={
            "sample_id": "NT-QA-FULL-01",
            "research_notes": "QA full integration pass",
            "strip": {
                "brand": "Roche",
                "strip_variant": "Combur 10 Test M",
                "lot_number": "QA-LOT-10",
                "expiry_date": _future_date(),
            },
        },
    )
    assert sr.status_code == 201
    strip_id = sr.json()["strips"][0]["strip_id"]

    # 3. Upload baseline image
    clear_png = _make_clear_strip_png()
    b_up = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-QA-FULL-01", "strip_id": strip_id, "capture_stage": "baseline"},
        files={"file": ("baseline.png", clear_png, "image/png")},
    )
    assert b_up.status_code == 201
    b_id = b_up.json()["image_id"]

    # 4. Upload reacted image
    r_up = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-QA-FULL-01", "strip_id": strip_id, "capture_stage": "reacted"},
        files={"file": ("reacted.png", clear_png, "image/png")},
    )
    assert r_up.status_code == 201
    r_id = r_up.json()["image_id"]

    # 5–6. Run IQA & YOLOv8 ten-pad detection (honest missing model check)
    vis = client.post(f"/api/vision/analyze/{r_id}")
    assert vis.status_code == 200
    assert vis.json()["quality_assessment"]["quality_status"] == "pass"
    assert vis.json()["detection"]["detection_status"] == "model_not_configured"
    assert vis.json()["detection"]["detected_pad_count"] == 0

    # 7–8. Feature extraction (honest no_detected_pads since best.pt missing)
    feat = client.post(f"/api/features/extract/{r_id}")
    assert feat.status_code == 200
    assert feat.json()["extraction_status"] == "no_detected_pads"

    # 9. Prediction request (honest MODEL_NOT_CONFIGURED)
    pred = client.post("/api/predictions/analyze/NT-QA-FULL-01")
    assert pred.status_code == 200
    assert pred.json()["prediction_status"] == "MODEL_NOT_CONFIGURED"

    # 10. Import analyser reference measurements via CSV
    csv_data = (
        "sample_id,analyser_model,measurement_timestamp,parameter_name,reference_result,reference_unit_or_category\n"
        "NT-QA-FULL-01,LabAnalyser,2026-12-22T10:00:00Z,Protein,negative,category\n"
        "NT-QA-FULL-01,LabAnalyser,2026-12-22T10:00:00Z,Glucose,120,mg/dL\n"
    )
    imp = client.post(
        "/api/analyser/import",
        files={"file": ("qa.csv", csv_data.encode("utf-8"), "text/csv")},
    )
    assert imp.status_code == 200
    assert imp.json()["imported_count"] == 2

    # 11. Compare results (AI missing since no real model)
    cmp_res = client.post("/api/validation/compare/NT-QA-FULL-01")
    assert cmp_res.status_code == 200
    assert cmp_res.json()["summary"]["AI_RESULT_MISSING"] == 2

    # 12. Quality-gated decision engine
    dec = client.post("/api/decision/evaluate/NT-QA-FULL-01")
    assert dec.status_code == 200
    assert dec.json()["decision_status"] == "MODEL_NOT_CONFIGURED"
    assert dec.json()["calibration_eligibility"]["auto_retrain_permitted"] is False

    # 13. Generate research PDF report & verify disclaimer / valid PDF header
    rep = client.post("/api/reports/generate/NT-QA-FULL-01")
    assert rep.status_code == 201
    pdf_bytes = client.get(rep.json()["download_url"]).content
    assert pdf_bytes.startswith(b"%PDF-")

    # 14. Verify full audit trail
    aud = client.get("/api/audit", params={"sample_id": "NT-QA-FULL-01"}).json()
    actions = {item["action"] for item in aud["items"]}
    assert {
        "SAMPLE_REGISTERED",
        "IMAGE_UPLOADED",
        "VISION_ANALYZED",
        "PREDICTION_REQUESTED",
        "ANALYSER_REFERENCE_IMPORTED",
        "VALIDATION_COMPARISON_RUN",
        "QUALITY_DECISION_EVALUATED",
        "REPORT_GENERATED",
    }.issubset(actions)

    # Confirm deletion removes local upload/export artifacts cleanly while keeping audit & archival PDF
    del_resp = client.delete("/api/samples/NT-QA-FULL-01")
    assert del_resp.status_code == 200
    assert not (upload_dir / "NT-QA-FULL-01").exists()
    assert not (exports_dir / "vision" / r_id).exists()
    assert not (exports_dir / "features" / "NT-QA-FULL-01").exists()
    assert not (exports_dir / "predictions" / "NT-QA-FULL-01").exists()
    assert not (exports_dir / "decisions" / "NT-QA-FULL-01").exists()
    # Archival PDF and audit logs retained
    assert (exports_dir / "reports" / rep.json()["filename"]).exists()
    retained_audit = client.get("/api/audit", params={"sample_id": "NT-QA-FULL-01"}).json()
    assert any(item["action"] == "SAMPLE_DELETED" for item in retained_audit["items"])


def test_qa_failure_conditions(qa_env) -> None:
    client, upload_dir, _exports_dir = qa_env

    # Invalid sample ID / path traversal
    assert client.post("/api/samples", json={"sample_id": "../bad", "strip": {"brand": "Roche", "strip_variant": "Combur 10", "lot_number": "L1", "expiry_date": _future_date()}}).status_code == 422

    sr = client.post(
        "/api/samples",
        json={
            "sample_id": "NT-QA-FAIL-01",
            "strip": {"brand": "Roche", "strip_variant": "Combur 10 Test M", "lot_number": "QF1", "expiry_date": _future_date()},
        },
    )
    strip_id = sr.json()["strips"][0]["strip_id"]

    # Interrupted / truncated PNG upload -> rejected safely with zero files saved
    full_png = _make_clear_strip_png()
    truncated_png = full_png[: len(full_png) // 3]
    trunc_resp = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-QA-FAIL-01", "strip_id": strip_id, "capture_stage": "reacted"},
        files={"file": ("interrupted.png", truncated_png, "image/png")},
    )
    assert trunc_resp.status_code == 400
    assert not (upload_dir / "NT-QA-FAIL-01").exists()

    # Incorrect image format (PDF disguised or SVG)
    svg_resp = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-QA-FAIL-01", "strip_id": strip_id, "capture_stage": "reacted"},
        files={"file": ("strip.svg", b"<svg></svg>", "image/svg+xml")},
    )
    assert svg_resp.status_code == 415

    # Blurred image -> quality_status = review, BLUR_DETECTED, decision = RECAPTURE_REQUIRED
    blur_resp = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-QA-FAIL-01", "strip_id": strip_id, "capture_stage": "reacted"},
        files={"file": ("blur.png", _make_blurred_strip_png(), "image/png")},
    )
    assert blur_resp.status_code == 201
    blur_id = blur_resp.json()["image_id"]
    vis_blur = client.post(f"/api/vision/analyze/{blur_id}").json()
    assert vis_blur["quality_assessment"]["quality_status"] == "review"
    assert "BLUR_DETECTED" in vis_blur["quality_assessment"]["quality_flags"]
    assert client.post("/api/decision/evaluate/NT-QA-FAIL-01").json()["decision_status"] == "RECAPTURE_REQUIRED"

    # Duplicate analyser record rejected (409)
    entry = {
        "sample_id": "NT-QA-FAIL-01",
        "analyser_model": "RefModel",
        "measurement_timestamp": "2026-12-22T12:00:00Z",
        "parameter_name": "Nitrite",
        "reference_result": "negative",
        "reference_unit_or_category": "category",
    }
    assert client.post("/api/analyser/manual-entry", json=entry).status_code == 201
    assert client.post("/api/analyser/manual-entry", json=entry).status_code == 409

    # Incomplete pad detection -> decision engine enforces RECAPTURE_REQUIRED
    incomplete_dec = evaluate_result_decision(
        sample_id="NT-QA-FAIL-01",
        identity_verified=True,
        has_images=True,
        quality_status="pass",
        quality_flags=[],
        detection_status="incomplete_detection",
        detected_pad_count=8,
        feature_status="extracted",
        baseline_available=False,
        prediction_status="INCOMPLETE_FEATURES",
        model_version="xgb-test",
        predicted_parameters=[],
        validation_summary={},
    )
    assert incomplete_dec["decision_status"] == "RECAPTURE_REQUIRED"
    assert incomplete_dec["baseline_available"] is False

    # Missing analyser reference on valid prediction -> REFERENCE_NOT_AVAILABLE (not invalidated)
    missing_ref_dec = evaluate_result_decision(
        sample_id="NT-QA-FAIL-01",
        identity_verified=True,
        has_images=True,
        quality_status="pass",
        quality_flags=[],
        detection_status="detected_complete",
        detected_pad_count=10,
        feature_status="extracted",
        baseline_available=True,
        prediction_status="COMPLETED",
        model_version="xgb-test",
        predicted_parameters=[],
        validation_summary={"total": 0},
    )
    assert missing_ref_dec["decision_status"] == "REFERENCE_NOT_AVAILABLE"

    # Incompatible parameter units -> MANUAL_VERIFICATION_REQUIRED (never agreement)
    incompat_dec = evaluate_result_decision(
        sample_id="NT-QA-FAIL-01",
        identity_verified=True,
        has_images=True,
        quality_status="pass",
        quality_flags=[],
        detection_status="detected_complete",
        detected_pad_count=10,
        feature_status="extracted",
        baseline_available=True,
        prediction_status="COMPLETED",
        model_version="xgb-test",
        predicted_parameters=[],
        validation_summary={"total": 1, "NOT_COMPARABLE": 1},
    )
    assert incompat_dec["decision_status"] == "MANUAL_VERIFICATION_REQUIRED"
    assert "INCOMPATIBLE_REFERENCE_UNITS" in incompat_dec["failed_checks"]
