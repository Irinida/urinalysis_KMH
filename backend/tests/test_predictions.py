"""Automated tests for Urinalysis AI Prediction Engine, parameter dictionary, and training utilities."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT, get_settings
from app.database.connection import Base, get_db
from app.main import app
from app.models.entities import ParameterResult
from app.models.foundation import AuditLog

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.prediction.parameter_dictionary import (
    TEMPLATE_PATH,
    load_parameter_dictionary,
    validate_parameter_dictionary,
)
from ml.prediction.predictor import (
    UrinalysisPredictor,
    discover_valid_model_manifest,
    validate_feature_vector,
)
from ml.training.evaluate import evaluate_predictions
from ml.training.preprocessing import (
    fit_scaler,
    group_split_indices,
    transform_features,
    validate_no_group_leakage,
)


def _future_date() -> str:
    return (date.today() + timedelta(days=90)).isoformat()


@pytest.fixture()
def pred_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "test_pred.db"
    models_dir = tmp_path / "models"
    exports_dir = tmp_path / "exports"
    models_dir.mkdir(parents=True, exist_ok=True)
    exports_dir.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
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
        yield client, models_dir, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def test_template_dictionary_requires_lab_confirmation() -> None:
    template = load_parameter_dictionary(TEMPLATE_PATH)
    ok, issues = validate_parameter_dictionary(template)
    assert ok is False
    assert any("confirmed_by_laboratory" in msg for msg in issues)

    confirmed = {
        "brand": "Roche",
        "strip_variant": "Test Variant",
        "confirmed_by_laboratory": True,
        "parameters": [
            {
                "pad_index": i,
                "parameter_name": f"Param_{i}",
                "units": "unit",
                "categories": ["cat_a", "cat_b"],
            }
            for i in range(1, 11)
        ],
    }
    ok2, issues2 = validate_parameter_dictionary(confirmed)
    assert ok2 is True
    assert issues2 == []


def test_missing_model_returns_model_not_configured_and_no_fake_rows(pred_env) -> None:
    client, _models_dir, session_factory = pred_env

    # Model status check
    status_resp = client.get("/api/predictions/model-status")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "MODEL_NOT_CONFIGURED"
    assert status_resp.json()["configured"] is False
    assert status_resp.json()["confidence_calibrated"] is False

    # Create sample
    s_resp = client.post(
        "/api/samples",
        json={
            "sample_id": "NT-PRED-01",
            "strip": {
                "brand": "Roche",
                "strip_variant": "Combur 10 Test M",
                "lot_number": "LOT-PRD-01",
                "expiry_date": _future_date(),
            },
        },
    )
    assert s_resp.status_code == 201

    # Invoke prediction API
    pred_resp = client.post("/api/predictions/analyze/NT-PRED-01")
    assert pred_resp.status_code == 200
    payload = pred_resp.json()
    assert payload["sample_id"] == "NT-PRED-01"
    assert payload["model_version"] == "none"
    assert payload["prediction_status"] == "MODEL_NOT_CONFIGURED"
    assert payload["parameters"] == []
    assert len(payload["warnings"]) >= 1

    # Verify latest record retrievable
    get_resp = client.get("/api/predictions/sample/NT-PRED-01")
    assert get_resp.status_code == 200
    assert get_resp.json()["prediction_status"] == "MODEL_NOT_CONFIGURED"

    # Ensure zero fake parameter_result rows were written & audit recorded
    with session_factory() as db:
        assert list(db.scalars(select(ParameterResult)).all()) == []
        actions = list(db.scalars(select(AuditLog.action).where(AuditLog.entity_id == "NT-PRED-01")).all())
        assert "PREDICTION_REQUESTED" in actions

    # Non-existent sample returns 404
    assert client.post("/api/predictions/analyze/NT-MISSING").status_code == 404


def test_feature_vector_validation_rejects_invalid_values() -> None:
    cols = ["lab_median_l", "lab_median_a"]
    ok, issues = validate_feature_vector({"lab_median_l": 50.0, "lab_median_a": -2.5}, cols)
    assert ok is True
    assert issues == []

    # Missing
    assert validate_feature_vector({"lab_median_l": 50.0}, cols)[0] is False
    # None
    assert validate_feature_vector({"lab_median_l": None, "lab_median_a": 1.0}, cols)[0] is False
    # NaN / Inf
    assert validate_feature_vector({"lab_median_l": float("nan"), "lab_median_a": 1.0}, cols)[0] is False
    assert validate_feature_vector({"lab_median_l": float("inf"), "lab_median_a": 1.0}, cols)[0] is False
    # Non-numeric
    assert validate_feature_vector({"lab_median_l": "abc", "lab_median_a": 1.0}, cols)[0] is False


def test_corrupt_or_incomplete_manifest_rejected(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "xgboost_bad"
    pkg_dir.mkdir()
    (pkg_dir / "manifest.json").write_text(json.dumps({"model_version": "0.1"}), encoding="utf-8")

    found_dir, found_manifest, issues = discover_valid_model_manifest(tmp_path)
    assert found_dir is None
    assert found_manifest is None
    assert len(issues) >= 1

    # Also test manifest referencing nonexistent artifact file
    (pkg_dir / "manifest.json").write_text(
        json.dumps(
            {
                "model_version": "0.1",
                "feature_columns": ["lab_median_l"],
                "parameter_models": {"P1": {"pad_index": 1, "artifact_file": "missing.json", "classes": ["a", "b"]}},
            }
        ),
        encoding="utf-8",
    )
    predictor = UrinalysisPredictor(tmp_path)
    status = predictor.get_model_status()
    assert status["status"] == "MODEL_NOT_CONFIGURED"
    assert status["configured"] is False


def test_group_split_prevents_sample_leakage_and_scaler_checks() -> None:
    # 12 samples, each with 3 repeated images (36 rows total)
    groups = np.repeat([f"S{i:02d}" for i in range(12)], 3)
    train_idx, val_idx, test_idx = group_split_indices(groups, val_size=0.15, test_size=0.25, random_seed=7)

    # Assert strict zero group overlap
    validate_no_group_leakage(groups[train_idx], groups[val_idx], groups[test_idx])
    assert len(train_idx) + len(val_idx) + len(test_idx) == len(groups)

    # Intentional leakage must raise ValueError
    with pytest.raises(ValueError, match="Data leakage detected"):
        validate_no_group_leakage(np.array(["S1"]), np.array(["S1"]), np.array(["S2"]))

    # Scaler fit & transform
    df_train = pd.DataFrame({"f1": [10.0, 20.0, 30.0], "f2": [1.0, 2.0, 3.0]})
    means, stds = fit_scaler(df_train, ["f1", "f2"])
    x_scaled = transform_features(df_train, ["f1", "f2"], means, stds)
    assert x_scaled.shape == (3, 2)
    assert abs(float(np.mean(x_scaled[:, 0]))) < 1e-5

    # Missing value at transform time rejected
    df_bad = pd.DataFrame({"f1": [10.0, np.nan], "f2": [1.0, 2.0]})
    with pytest.raises(ValueError, match="missing or non-finite"):
        transform_features(df_bad, ["f1", "f2"], means, stds)


def test_evaluate_predictions_metrics_and_confusion_matrix() -> None:
    y_true = np.array([0, 0, 1, 1, 2, 2])
    y_pred = np.array([0, 1, 1, 1, 2, 2])
    metrics = evaluate_predictions(y_true, y_pred, ["neg", "low", "high"])
    assert metrics["sample_count"] == 6
    assert metrics["accuracy"] == pytest.approx(5 / 6, abs=1e-3)
    assert metrics["class_labels"] == ["neg", "low", "high"]
    assert metrics["confusion_matrix"] == [[1, 1, 0], [0, 2, 0], [0, 0, 2]]
