"""Automated tests covering every decision path and calibration safeguard."""

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT, get_settings
from app.database.connection import Base, get_db
from app.main import app
from app.models.foundation import AuditLog

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.validation.decision_engine import (
    DecisionRuleConfig,
    evaluate_calibration_eligibility,
    evaluate_result_decision,
)


def _base_kwargs(**overrides) -> dict:
    kwargs = {
        "sample_id": "NT-DEC-01",
        "identity_verified": True,
        "has_images": True,
        "quality_status": "pass",
        "quality_flags": [],
        "detection_status": "detected_complete",
        "detected_pad_count": 10,
        "feature_status": "extracted",
        "baseline_available": True,
        "prediction_status": "COMPLETED",
        "model_version": "xgb-1.0.0",
        "predicted_parameters": [
            {
                "parameter_name": "P1",
                "predicted_category": "neg",
                "confidence": 0.92,
                "confidence_is_calibrated": True,
                "prediction_status": "PREDICTED",
            }
        ],
        "validation_summary": {
            "total": 1,
            "AGREEMENT": 1,
            "DISCREPANCY": 0,
            "NOT_COMPARABLE": 0,
            "REFERENCE_MISSING": 0,
            "AI_RESULT_MISSING": 0,
            "PENDING_REVIEW": 0,
        },
        "researcher_approved": False,
        "config": DecisionRuleConfig(min_calibrated_confidence=0.7),
    }
    kwargs.update(overrides)
    return kwargs


def test_all_six_decision_statuses() -> None:
    # 1. READY_FOR_PROFESSIONAL_REVIEW (both 10 reagent pads and 11 including COMP pad accepted)
    ready = evaluate_result_decision(**_base_kwargs())
    assert ready["decision_status"] == "READY_FOR_PROFESSIONAL_REVIEW"
    assert ready["failed_checks"] == []
    assert ready["calibration_eligibility"]["researcher_approved"] is False
    assert ready["calibration_eligibility"]["eligible_for_future_calibration"] is False
    assert ready["calibration_eligibility"]["auto_retrain_permitted"] is False

    ready_11 = evaluate_result_decision(**_base_kwargs(detected_pad_count=11))
    assert ready_11["decision_status"] == "READY_FOR_PROFESSIONAL_REVIEW"
    assert ready_11["failed_checks"] == []

    # 2. INVALID_ANALYSIS (missing identity / no images / detection error)
    assert evaluate_result_decision(**_base_kwargs(identity_verified=False))["decision_status"] == "INVALID_ANALYSIS"
    assert evaluate_result_decision(**_base_kwargs(has_images=False))["decision_status"] == "INVALID_ANALYSIS"
    assert evaluate_result_decision(**_base_kwargs(detection_status="inference_error"))["decision_status"] == "INVALID_ANALYSIS"

    # 3. RECAPTURE_REQUIRED (blur / glare / missing pads)
    blur = evaluate_result_decision(**_base_kwargs(quality_status="review", quality_flags=["BLUR_DETECTED"]))
    assert blur["decision_status"] == "RECAPTURE_REQUIRED"
    assert "IMAGE_QUALITY_REVIEW" in blur["failed_checks"]

    missing_pads = evaluate_result_decision(**_base_kwargs(detection_status="incomplete_detection", detected_pad_count=7))
    assert missing_pads["decision_status"] == "RECAPTURE_REQUIRED"
    assert "PAD_DETECTION_INCOMPLETE" in missing_pads["failed_checks"]

    # 4. MODEL_NOT_CONFIGURED (missing YOLO or XGBoost weights)
    no_yolo = evaluate_result_decision(
        **_base_kwargs(detection_status="model_not_configured", detected_pad_count=0, prediction_status="MODEL_NOT_CONFIGURED")
    )
    assert no_yolo["decision_status"] == "MODEL_NOT_CONFIGURED"

    # 5. MANUAL_VERIFICATION_REQUIRED (discrepancy, incompatible units, low calibrated confidence)
    disc = evaluate_result_decision(
        **_base_kwargs(
            validation_summary={
                "total": 1, "AGREEMENT": 0, "DISCREPANCY": 1,
                "NOT_COMPARABLE": 0, "REFERENCE_MISSING": 0, "AI_RESULT_MISSING": 0, "PENDING_REVIEW": 0,
            }
        )
    )
    assert disc["decision_status"] == "MANUAL_VERIFICATION_REQUIRED"
    assert "ANALYSER_DISCREPANCY" in disc["failed_checks"]

    not_comp = evaluate_result_decision(
        **_base_kwargs(
            validation_summary={
                "total": 1, "AGREEMENT": 0, "DISCREPANCY": 0,
                "NOT_COMPARABLE": 1, "REFERENCE_MISSING": 0, "AI_RESULT_MISSING": 0, "PENDING_REVIEW": 0,
            }
        )
    )
    assert not_comp["decision_status"] == "MANUAL_VERIFICATION_REQUIRED"
    assert "INCOMPATIBLE_REFERENCE_UNITS" in not_comp["failed_checks"]

    low_conf = evaluate_result_decision(
        **_base_kwargs(
            predicted_parameters=[
                {
                    "parameter_name": "P1",
                    "predicted_category": "neg",
                    "confidence": 0.45,
                    "confidence_is_calibrated": True,
                    "prediction_status": "PREDICTED",
                }
            ]
        )
    )
    assert low_conf["decision_status"] == "MANUAL_VERIFICATION_REQUIRED"
    assert "LOW_CALIBRATED_CONFIDENCE" in low_conf["failed_checks"]

    # 6. REFERENCE_NOT_AVAILABLE (valid prediction, missing analyser reference -> NOT invalidated!)
    no_ref = evaluate_result_decision(
        **_base_kwargs(
            validation_summary={
                "total": 1, "AGREEMENT": 0, "DISCREPANCY": 0,
                "NOT_COMPARABLE": 0, "REFERENCE_MISSING": 1, "AI_RESULT_MISSING": 0, "PENDING_REVIEW": 0,
            }
        )
    )
    assert no_ref["decision_status"] == "REFERENCE_NOT_AVAILABLE"
    assert no_ref["reference_comparison_status"] == "REFERENCE_MISSING"


def test_uncalibrated_confidence_and_missing_baseline_rules() -> None:
    res = evaluate_result_decision(
        **_base_kwargs(
            baseline_available=False,
            predicted_parameters=[
                {
                    "parameter_name": "P1",
                    "predicted_category": "neg",
                    "confidence": None,
                    "confidence_is_calibrated": False,
                    "prediction_status": "PREDICTED",
                }
            ],
            config=DecisionRuleConfig(require_baseline_for_ready=True),
        )
    )
    assert res["decision_status"] == "MANUAL_VERIFICATION_REQUIRED"
    assert "BASELINE_REQUIRED" in res["failed_checks"]
    assert any("uncalibrated" in w.lower() for w in res["warnings"])
    assert any("baseline" in w.lower() for w in res["warnings"])


def test_calibration_eligibility_requires_all_five_safeguards() -> None:
    eligible = evaluate_calibration_eligibility(
        identity_verified=True,
        images_pass_quality=True,
        reference_valid_and_compatible=True,
        comparison_complete=True,
        researcher_approved=True,
    )
    assert eligible["eligible_for_future_calibration"] is True
    assert eligible["auto_retrain_permitted"] is False
    assert eligible["blockers"] == []

    blocked = evaluate_calibration_eligibility(
        identity_verified=True,
        images_pass_quality=True,
        reference_valid_and_compatible=True,
        comparison_complete=True,
        researcher_approved=False,
    )
    assert blocked["eligible_for_future_calibration"] is False
    assert len(blocked["blockers"]) == 1


@pytest.fixture()
def decision_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "test_decision.db"
    exports_dir = tmp_path / "exports"
    models_dir = tmp_path / "models"
    exports_dir.mkdir()
    models_dir.mkdir()

    settings = get_settings()
    monkeypatch.setattr(settings, "exports_dir", str(exports_dir))
    monkeypatch.setattr(settings, "models_dir", str(models_dir))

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
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def test_decision_api_evaluate_and_get(decision_env) -> None:
    client, session_factory = decision_env
    future = (date.today() + timedelta(days=90)).isoformat()
    sr = client.post(
        "/api/samples",
        json={
            "sample_id": "NT-DECAPI-01",
            "strip": {
                "brand": "Roche",
                "strip_variant": "Combur 10 Test M",
                "lot_number": "LOT-DEC-01",
                "expiry_date": future,
            },
        },
    )
    assert sr.status_code == 201

    # No images uploaded -> INVALID_ANALYSIS
    eval_resp = client.post("/api/decision/evaluate/NT-DECAPI-01")
    assert eval_resp.status_code == 200
    data = eval_resp.json()
    assert data["decision_status"] == "INVALID_ANALYSIS"
    assert "NO_IMAGES_AVAILABLE" in data["failed_checks"]
    assert data["calibration_eligibility"]["auto_retrain_permitted"] is False

    # GET retrieves stored decision
    get_resp = client.get("/api/decision/NT-DECAPI-01")
    assert get_resp.status_code == 200
    assert get_resp.json()["sample_id"] == "NT-DECAPI-01"

    # Audit log written
    with session_factory() as db:
        actions = list(db.scalars(select(AuditLog.action).where(AuditLog.entity_id == "NT-DECAPI-01")).all())
        assert "QUALITY_DECISION_EVALUATED" in actions

    # Missing sample returns 404
    assert client.post("/api/decision/evaluate/NT-MISSING").status_code == 404
    assert client.get("/api/decision/NT-MISSING").status_code == 404
