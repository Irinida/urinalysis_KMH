"""Foundation API and database connectivity tests."""

from fastapi.testclient import TestClient

from app.main import app


def test_root_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert "NALAM THEDI" in payload["service"]
    assert payload["phase"] == "foundation"


def test_liveness_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["version"] == "0.1.0"


def test_detailed_v1_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["offline_mode"] is True
    assert payload["database"]["connected"] is True
    assert payload["ml_models"]["model_loaded"] is False
    assert len(payload["directories"]) == 3


def test_database_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health/db")
    assert response.status_code == 200
    payload = response.json()
    assert payload["connected"] is True
    assert payload["engine"] == "sqlite"
    expected_tables = {
        "sample",
        "strip_record",
        "image_record",
        "parameter_result",
        "analyser_result",
        "validation_record",
        "quality_event",
        "model_version",
        "audit_logs",
    }
    assert expected_tables.issubset(set(payload["tables"]))


def test_system_overview_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/system/overview")
    assert response.status_code == 200
    payload = response.json()
    assert payload["counts"]["registered_samples"] >= 0
    assert payload["ml_models"]["model_loaded"] is False
    assert isinstance(payload["ml_stack"], list)
    assert any(pkg["name"] == "opencv-python" for pkg in payload["ml_stack"])
    assert any(pkg["name"] == "ultralytics" for pkg in payload["ml_stack"])
    assert any(pkg["name"] == "xgboost" for pkg in payload["ml_stack"])


def test_not_found_error_format() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/non-existent-route")
    assert response.status_code == 404
    payload = response.json()
    assert payload["error"]["code"] == "NOT_FOUND"
    assert payload["error"]["path"] == "/api/v1/non-existent-route"
