"""Automated tests for Sample Management APIs, validation, transactions, and DB integrity."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.database.connection import Base, get_db
from app.main import app
from app.models.entities import (
    AnalyserResult,
    ImageRecord,
    ParameterResult,
    QualityEvent,
    Sample,
    StripRecord,
    ValidationRecord,
)
from app.models.foundation import AuditLog


@pytest.fixture()
def test_db_session_factory(tmp_path: Path):
    """Create an isolated temporary SQLite database with foreign keys enabled."""
    db_path = tmp_path / "test_nalam_thedi.db"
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

    yield TestingSessionLocal

    engine.dispose()


@pytest.fixture()
def client(test_db_session_factory):
    """FastAPI TestClient wired to the isolated test SQLite database."""

    def _override_get_db():
        db = test_db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _future_date(days: int = 180) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def _valid_payload(**overrides) -> dict:
    payload = {
        "research_notes": "Ambient fluorescent light 500 lux, control batch.",
        "strip": {
            "brand": "Roche",
            "strip_variant": "Combur 10 Test M",
            "lot_number": "LOT-2026-A1",
            "expiry_date": _future_date(),
        },
    }
    payload.update(overrides)
    return payload


def test_next_sample_id_preview(client: TestClient) -> None:
    response = client.get("/api/samples/next-id")
    assert response.status_code == 200
    sample_id = response.json()["sample_id"]
    today_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    assert sample_id == f"NT-{today_tag}-0001"


def test_register_and_retrieve_sample_auto_id(client: TestClient) -> None:
    create_resp = client.post("/api/samples", json=_valid_payload())
    assert create_resp.status_code == 201
    created = create_resp.json()

    sample_id = created["sample_id"]
    assert sample_id.startswith("NT-")
    assert created["sample_status"] == "registered"
    assert created["research_notes"] == "Ambient fluorescent light 500 lux, control batch."
    assert len(created["strips"]) == 1
    assert created["strips"][0]["brand"] == "Roche"
    assert created["strips"][0]["strip_variant"] == "Combur 10 Test M"
    assert created["strips"][0]["lot_number"] == "LOT-2026-A1"
    assert len(created["audit_logs"]) == 1
    assert created["audit_logs"][0]["action"] == "SAMPLE_REGISTERED"

    # Retrieve single sample
    detail_resp = client.get(f"/api/samples/{sample_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["sample_id"] == sample_id

    # Preview next ID should increment
    next_id_resp = client.get("/api/samples/next-id")
    assert next_id_resp.status_code == 200
    assert next_id_resp.json()["sample_id"] != sample_id


def test_list_and_search_samples(client: TestClient) -> None:
    s1 = client.post("/api/samples", json=_valid_payload(sample_id="NT-ALPHA-001")).json()
    s2 = client.post(
        "/api/samples",
        json=_valid_payload(sample_id="NT-BETA-002", sample_status="flagged"),
    ).json()

    all_resp = client.get("/api/samples")
    assert all_resp.status_code == 200
    assert all_resp.json()["total"] == 2

    search_resp = client.get("/api/samples", params={"search": "alpha"})
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1
    assert search_resp.json()["items"][0]["sample_id"] == s1["sample_id"]

    status_resp = client.get("/api/samples", params={"status": "flagged"})
    assert status_resp.status_code == 200
    assert status_resp.json()["total"] == 1
    assert status_resp.json()["items"][0]["sample_id"] == s2["sample_id"]


def test_duplicate_sample_id_rejected(client: TestClient) -> None:
    first = client.post("/api/samples", json=_valid_payload(sample_id="NT-DUP-001"))
    assert first.status_code == 201

    duplicate = client.post("/api/samples", json=_valid_payload(sample_id="nt-dup-001"))
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "DUPLICATE_SAMPLE_ID"


def test_update_sample_and_strip_metadata(client: TestClient) -> None:
    created = client.post("/api/samples", json=_valid_payload(sample_id="NT-UPD-001")).json()
    strip_id = created["strips"][0]["strip_id"]

    update_resp = client.put(
        "/api/samples/NT-UPD-001",
        json={
            "sample_status": "reviewed",
            "research_notes": "Updated after quality verification.",
            "strip": {
                "strip_id": strip_id,
                "lot_number": "LOT-2026-B9",
            },
        },
    )
    assert update_resp.status_code == 200
    updated = update_resp.json()
    assert updated["sample_status"] == "reviewed"
    assert updated["research_notes"] == "Updated after quality verification."
    assert updated["strips"][0]["lot_number"] == "LOT-2026-B9"
    assert any(log["action"] == "SAMPLE_UPDATED" for log in updated["audit_logs"])


def test_delete_sample_cascades_and_keeps_audit(client: TestClient, test_db_session_factory) -> None:
    created = client.post("/api/samples", json=_valid_payload(sample_id="NT-DEL-001")).json()
    strip_id = created["strips"][0]["strip_id"]

    # Attach child records across all linked tables directly to test FK cascades
    with test_db_session_factory() as db:
        db.add(
            ImageRecord(
                image_id="IMG-001",
                strip_id=strip_id,
                capture_stage="baseline",
                image_path="data/uploads/baseline_test.png",
            )
        )
        db.add(
            ParameterResult(
                result_id="RES-001",
                strip_id=strip_id,
                parameter_name="Protein",
                prediction_status="not_available",
            )
        )
        db.add(
            AnalyserResult(
                reference_id="REF-001",
                sample_id="NT-DEL-001",
                analyser_model="Roche Urisys 1100",
                source_type="manual",
            )
        )
        db.add(
            ValidationRecord(
                validation_id="VAL-001",
                sample_id="NT-DEL-001",
                parameter_name="Protein",
                agreement_status="pending",
            )
        )
        db.add(
            QualityEvent(
                event_id="QE-001",
                sample_id="NT-DEL-001",
                event_type="lighting_check",
                description="Initial check.",
            )
        )
        db.commit()

    delete_resp = client.delete("/api/samples/NT-DEL-001")
    assert delete_resp.status_code == 200
    assert delete_resp.json()["deleted"] is True

    # Confirm 404 on subsequent get
    assert client.get("/api/samples/NT-DEL-001").status_code == 404

    # Confirm child rows cascaded and deletion audit log retained
    with test_db_session_factory() as db:
        assert db.scalar(select(Sample).where(Sample.sample_id == "NT-DEL-001")) is None
        assert db.scalar(select(StripRecord).where(StripRecord.strip_id == strip_id)) is None
        assert db.scalar(select(ImageRecord).where(ImageRecord.image_id == "IMG-001")) is None
        assert db.scalar(select(ParameterResult).where(ParameterResult.result_id == "RES-001")) is None
        assert db.scalar(select(AnalyserResult).where(AnalyserResult.reference_id == "REF-001")) is None
        assert db.scalar(select(ValidationRecord).where(ValidationRecord.validation_id == "VAL-001")) is None
        assert db.scalar(select(QualityEvent).where(QualityEvent.event_id == "QE-001")) is None
        audit_actions = list(
            db.scalars(select(AuditLog.action).where(AuditLog.entity_id == "NT-DEL-001")).all()
        )
        assert "SAMPLE_REGISTERED" in audit_actions
        assert "SAMPLE_DELETED" in audit_actions


def test_invalid_inputs_return_validation_errors(client: TestClient) -> None:
    # Past expiry date
    past_payload = _valid_payload()
    past_payload["strip"]["expiry_date"] = (date.today() - timedelta(days=1)).isoformat()
    assert client.post("/api/samples", json=past_payload).status_code == 422

    # Invalid lot number
    bad_lot_payload = _valid_payload()
    bad_lot_payload["strip"]["lot_number"] = "!"
    assert client.post("/api/samples", json=bad_lot_payload).status_code == 422

    # Invalid sample_id characters
    assert client.post("/api/samples", json=_valid_payload(sample_id="bad id!")).status_code == 422

    # Invalid sample_status
    assert client.post("/api/samples", json=_valid_payload(sample_status="unknown_state")).status_code == 422

    # Non-existent sample lookup / update / delete
    assert client.get("/api/samples/NT-DOES-NOT-EXIST").status_code == 404
    assert client.put("/api/samples/NT-DOES-NOT-EXIST", json={"sample_status": "reviewed"}).status_code == 404
    assert client.delete("/api/samples/NT-DOES-NOT-EXIST").status_code == 404


def test_image_capture_stage_constraint(client: TestClient, test_db_session_factory) -> None:
    created = client.post("/api/samples", json=_valid_payload(sample_id="NT-IMG-001")).json()
    strip_id = created["strips"][0]["strip_id"]

    with test_db_session_factory() as db:
        db.add(
            ImageRecord(
                image_id="IMG-STAGE-OK-1",
                strip_id=strip_id,
                capture_stage="baseline",
                image_path="data/uploads/b.png",
            )
        )
        db.add(
            ImageRecord(
                image_id="IMG-STAGE-OK-2",
                strip_id=strip_id,
                capture_stage="reacted",
                image_path="data/uploads/r.png",
            )
        )
        db.commit()

        db.add(
            ImageRecord(
                image_id="IMG-STAGE-BAD",
                strip_id=strip_id,
                capture_stage="invalid_stage",
                image_path="data/uploads/x.png",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
