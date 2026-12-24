"""Automated tests for PDF Research Reports, Append-Only Audit History, and Enriched Dashboard Counts."""

import io
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.connection import Base, get_db
from app.main import app


def _future_date() -> str:
    return (date.today() + timedelta(days=90)).isoformat()


def _make_blurred_png() -> bytes:
    img = np.full((240, 640, 3), (80, 80, 80), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def full_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "test_reports.db"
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
        yield client
    app.dependency_overrides.clear()
    engine.dispose()


def test_end_to_end_report_audit_and_dashboard_counts(full_env: TestClient) -> None:
    client = full_env

    # 1. Register sample
    sr = client.post(
        "/api/samples",
        json={
            "sample_id": "NT-RPT-01",
            "research_notes": "Full pipeline report verification",
            "strip": {
                "brand": "Roche",
                "strip_variant": "Combur 10 Test M",
                "lot_number": "LOT-RPT-01",
                "expiry_date": _future_date(),
            },
        },
    )
    assert sr.status_code == 201
    strip_id = sr.json()["strips"][0]["strip_id"]

    # 2. Upload image, run vision (will flag quality_review), run prediction, analyser entry, comparison, decision
    ir = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-RPT-01", "strip_id": strip_id, "capture_stage": "reacted"},
        files={"file": ("strip.png", _make_blurred_png(), "image/png")},
    )
    assert ir.status_code == 201
    image_id = ir.json()["image_id"]

    assert client.post(f"/api/vision/analyze/{image_id}").status_code == 200
    assert client.post("/api/features/extract/" + image_id).status_code == 200
    assert client.post("/api/predictions/analyze/NT-RPT-01").status_code == 200
    assert client.post(
        "/api/analyser/manual-entry",
        json={
            "sample_id": "NT-RPT-01",
            "analyser_model": "RefModel-1",
            "measurement_timestamp": "2026-12-22T09:00:00Z",
            "parameter_name": "Protein",
            "reference_result": "negative",
            "reference_unit_or_category": "category",
        },
    ).status_code == 201
    assert client.post("/api/validation/compare/NT-RPT-01").status_code == 200
    assert client.post("/api/decision/evaluate/NT-RPT-01").status_code == 200

    # 3. Record manual review
    mr = client.post(
        "/api/audit/manual-review",
        json={
            "sample_id": "NT-RPT-01",
            "reviewer": "reviewer_01",
            "outcome": "recapture_requested",
            "notes": "Low contrast blank capture flagged as expected.",
        },
    )
    assert mr.status_code == 201
    assert mr.json()["action"] == "MANUAL_REVIEW_RECORDED"

    # 4. Generate PDF report
    rep_resp = client.post("/api/reports/generate/NT-RPT-01")
    assert rep_resp.status_code == 201
    rep = rep_resp.json()
    assert rep["filename"].endswith(".pdf")
    assert "research decision-support prototype" in rep["disclaimer"].lower()

    # List & download PDF
    list_rep = client.get("/api/reports")
    assert list_rep.status_code == 200
    assert any(r["filename"] == rep["filename"] for r in list_rep.json())

    dl_resp = client.get(rep["download_url"])
    assert dl_resp.status_code == 200
    assert dl_resp.headers["content-type"] == "application/pdf"
    assert dl_resp.headers["x-content-type-options"] == "nosniff"
    assert dl_resp.content.startswith(b"%PDF-")

    # Path traversal blocked
    assert client.get("/api/reports/download/..secret.pdf").status_code == 400

    # 5. Verify enriched dashboard counts come from real records
    ov = client.get("/api/v1/system/overview").json()["counts"]
    assert ov["registered_samples"] == 1
    assert ov["samples_with_images"] == 1
    assert ov["completed_image_analyses"] == 1
    assert ov["invalid_image_records"] == 1
    assert ov["manual_review_required"] == 1
    assert ov["pending_analyser_comparisons"] == 0

    # 6. Verify enriched sample summary statuses
    summary_item = client.get("/api/samples").json()["items"][0]
    assert summary_item["image_acquisition_status"] == "reacted_only"
    assert summary_item["analysis_status"] == "quality_review"
    assert summary_item["analyser_comparison_status"] == "AI_RESULT_MISSING"
    assert summary_item["final_review_status"] == "RECAPTURE_REQUIRED"

    # 7. Verify append-only audit trail includes all lifecycle events & disallows mutation/deletion
    audit_res = client.get("/api/audit", params={"sample_id": "NT-RPT-01"}).json()
    actions = {item["action"] for item in audit_res["items"]}
    assert {
        "SAMPLE_REGISTERED",
        "IMAGE_UPLOADED",
        "VISION_ANALYZED",
        "PREDICTION_REQUESTED",
        "ANALYSER_REFERENCE_ADDED",
        "VALIDATION_COMPARISON_RUN",
        "QUALITY_DECISION_EVALUATED",
        "MANUAL_REVIEW_RECORDED",
        "REPORT_GENERATED",
    }.issubset(actions)
    assert audit_res["append_only"] is True
    assert client.delete("/api/audit").status_code in (404, 405)
    assert client.put("/api/audit/1", json={}).status_code in (404, 405)
