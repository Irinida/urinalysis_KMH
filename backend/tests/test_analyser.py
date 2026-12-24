"""Automated tests for Automated Analyser Reference Data and Validation Comparison."""

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT
from app.database.connection import Base, get_db
from app.main import app
from app.models.entities import ParameterResult
from app.models.foundation import AuditLog

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.validation.comparator import compare_parameter_result


def _future_date() -> str:
    return (date.today() + timedelta(days=90)).isoformat()


@pytest.fixture()
def analyser_env(tmp_path: Path):
    db_path = tmp_path / "test_analyser.db"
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


def _create_sample(client: TestClient, sample_id: str) -> str:
    resp = client.post(
        "/api/samples",
        json={
            "sample_id": sample_id,
            "strip": {
                "brand": "Roche",
                "strip_variant": "Combur 10 Test M",
                "lot_number": "LOT-ANL-01",
                "expiry_date": _future_date(),
            },
        },
    )
    assert resp.status_code == 201
    return resp.json()["strips"][0]["strip_id"]


def test_comparator_all_statuses_and_unit_compatibility() -> None:
    # AGREEMENT
    r_agree = compare_parameter_result(
        sample_id="S1",
        parameter_name="Nitrite",
        ai_value="negative",
        ai_prediction_status="PREDICTED",
        ai_unit_or_category="strip_category",
        analyser_value="Negative",
        analyser_unit_or_category="category",
    )
    assert r_agree["agreement_status"] == "AGREEMENT"
    assert r_agree["discrepancy"] is False

    # DISCREPANCY
    r_disc = compare_parameter_result(
        sample_id="S1",
        parameter_name="Protein",
        ai_value="1+",
        ai_prediction_status="PREDICTED",
        ai_unit_or_category="strip_category",
        analyser_value="negative",
        analyser_unit_or_category="category",
    )
    assert r_disc["agreement_status"] == "DISCREPANCY"
    assert r_disc["discrepancy"] is True

    # NOT_COMPARABLE (incompatible quantitative mg/dL vs strip category)
    r_nc = compare_parameter_result(
        sample_id="S1",
        parameter_name="Glucose",
        ai_value="1+",
        ai_prediction_status="PREDICTED",
        ai_unit_or_category="strip_category",
        analyser_value="150",
        analyser_unit_or_category="mg/dL",
    )
    assert r_nc["agreement_status"] == "NOT_COMPARABLE"
    assert r_nc["discrepancy"] is False

    # REFERENCE_MISSING
    r_rm = compare_parameter_result(
        sample_id="S1",
        parameter_name="Ketones",
        ai_value="negative",
        ai_prediction_status="PREDICTED",
        ai_unit_or_category="strip_category",
        analyser_value=None,
        analyser_unit_or_category=None,
    )
    assert r_rm["agreement_status"] == "REFERENCE_MISSING"

    # AI_RESULT_MISSING
    r_am = compare_parameter_result(
        sample_id="S1",
        parameter_name="Bilirubin",
        ai_value=None,
        ai_prediction_status=None,
        ai_unit_or_category=None,
        analyser_value="negative",
        analyser_unit_or_category="category",
    )
    assert r_am["agreement_status"] == "AI_RESULT_MISSING"

    # PENDING_REVIEW (incomplete prediction)
    r_pr = compare_parameter_result(
        sample_id="S1",
        parameter_name="pH",
        ai_value="6.0",
        ai_prediction_status="INCOMPLETE_FEATURES",
        ai_unit_or_category="strip_category",
        analyser_value="6.0",
        analyser_unit_or_category="category",
    )
    assert r_pr["agreement_status"] == "PENDING_REVIEW"

    # Matching physical/specific-gravity units and *_category compatibility
    r_ph = compare_parameter_result(
        sample_id="S1",
        parameter_name="ph",
        ai_value="6.0",
        ai_prediction_status="PREDICTED",
        ai_unit_or_category="pH",
        analyser_value="6.0",
        analyser_unit_or_category="pH",
    )
    assert r_ph["agreement_status"] == "AGREEMENT"

    r_sg = compare_parameter_result(
        sample_id="S1",
        parameter_name="sg",
        ai_value="1.025",
        ai_prediction_status="PREDICTED",
        ai_unit_or_category="specific_gravity",
        analyser_value="1.02",
        analyser_unit_or_category="specific_gravity",
    )
    assert r_sg["agreement_status"] == "DISCREPANCY"
    assert r_sg["discrepancy"] is True

    r_cat = compare_parameter_result(
        sample_id="S1",
        parameter_name="pro",
        ai_value="trace",
        ai_prediction_status="PREDICTED",
        ai_unit_or_category="mg/dL_category",
        analyser_value="trace",
        analyser_unit_or_category="category",
    )
    assert r_cat["agreement_status"] == "AGREEMENT"

    # Quantitative mg/dL vs mg/dL_category remains NOT_COMPARABLE
    r_quant_nc = compare_parameter_result(
        sample_id="S1",
        parameter_name="glu",
        ai_value="1+",
        ai_prediction_status="PREDICTED",
        ai_unit_or_category="mg/dL_category",
        analyser_value="150",
        analyser_unit_or_category="mg/dL",
    )
    assert r_quant_nc["agreement_status"] == "NOT_COMPARABLE"


def test_manual_entry_duplicate_and_validation(analyser_env) -> None:
    client, _sf = analyser_env
    _create_sample(client, "NT-ANL-01")

    payload = {
        "sample_id": "NT-ANL-01",
        "analyser_model": "LabAnalyser-X",
        "measurement_timestamp": "2026-12-22T09:30:00Z",
        "parameter_name": "Protein",
        "reference_result": "negative",
        "reference_unit_or_category": "category",
    }

    r1 = client.post("/api/analyser/manual-entry", json=payload)
    assert r1.status_code == 201
    assert r1.json()["source_type"] == "manual_entry"

    # Duplicate must return 409
    r_dup = client.post("/api/analyser/manual-entry", json=payload)
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == "DUPLICATE_REFERENCE_RECORD"

    # Unknown sample returns 404
    missing_payload = {**payload, "sample_id": "NT-NOPE-999"}
    assert client.post("/api/analyser/manual-entry", json=missing_payload).status_code == 404

    # Blank field returns 422
    bad_payload = {**payload, "reference_result": "   "}
    assert client.post("/api/analyser/manual-entry", json=bad_payload).status_code == 422

    listed = client.get("/api/analyser/sample/NT-ANL-01")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_csv_import_handles_valid_duplicates_missing_and_custom_mapping(analyser_env) -> None:
    client, _sf = analyser_env
    _create_sample(client, "NT-CSV-01")

    csv_text = (
        "SID,Model,Timestamp,Param,Val,Unit\n"
        "NT-CSV-01,RefUnit-1,2026-12-22T10:00:00Z,Protein,1+,category\n"
        "NT-CSV-01,RefUnit-1,2026-12-22T10:00:00Z,Protein,1+,category\n"  # duplicate
        "NT-CSV-01,RefUnit-1,2026-12-22T10:00:00Z,Glucose,,mg/dL\n"       # missing value
        "NT-MISSING,RefUnit-1,2026-12-22T10:00:00Z,Nitrite,neg,category\n" # unknown sample
        "NT-CSV-01,RefUnit-1,not-a-date,Blood,neg,category\n"             # invalid timestamp
    )
    mapping_json = (
        '{"sample_id":"SID","analyser_model":"Model","measurement_timestamp":"Timestamp",'
        '"parameter_name":"Param","reference_result":"Val","reference_unit_or_category":"Unit"}'
    )
    resp = client.post(
        "/api/analyser/import",
        data={"column_mapping": mapping_json},
        files={"file": ("ref.csv", csv_text.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 200
    res = resp.json()
    assert res["imported_count"] == 1
    assert res["duplicate_count"] == 1
    assert res["rejected_count"] == 3


def test_validation_compare_does_not_overwrite_ai_and_logs_audit(analyser_env) -> None:
    client, session_factory = analyser_env
    strip_id = _create_sample(client, "NT-CMP-01")

    # Seed AI parameter_result rows (simulating output from a trained model)
    with session_factory() as db:
        db.add_all(
            [
                ParameterResult(
                    result_id="RES-T1",
                    strip_id=strip_id,
                    parameter_name="Nitrite",
                    predicted_value="negative",
                    prediction_status="PREDICTED",
                    model_version="xgb-test",
                ),
                ParameterResult(
                    result_id="RES-T2",
                    strip_id=strip_id,
                    parameter_name="Protein",
                    predicted_value="1+",
                    prediction_status="PREDICTED",
                    model_version="xgb-test",
                ),
                ParameterResult(
                    result_id="RES-T3",
                    strip_id=strip_id,
                    parameter_name="Glucose",
                    predicted_value="1+",
                    prediction_status="PREDICTED",
                    model_version="xgb-test",
                ),
                ParameterResult(
                    result_id="RES-T4",
                    strip_id=strip_id,
                    parameter_name="Ketones",
                    predicted_value="negative",
                    prediction_status="PREDICTED",
                    model_version="xgb-test",
                ),
            ]
        )
        db.commit()

    # Add analyser reference entries: match Nitrite, disagree Protein, incompatible unit Glucose, extra Bilirubin
    entries = [
        ("Nitrite", "negative", "category"),
        ("Protein", "negative", "category"),
        ("Glucose", "150", "mg/dL"),
        ("Bilirubin", "negative", "category"),
    ]
    for param, val, unit in entries:
        r = client.post(
            "/api/analyser/manual-entry",
            json={
                "sample_id": "NT-CMP-01",
                "analyser_model": "RefModel",
                "measurement_timestamp": "2026-12-22T11:00:00Z",
                "parameter_name": param,
                "reference_result": val,
                "reference_unit_or_category": unit,
            },
        )
        assert r.status_code == 201

    cmp_resp = client.post("/api/validation/compare/NT-CMP-01")
    assert cmp_resp.status_code == 200
    cdata = cmp_resp.json()
    by_param = {rec["parameter_name"]: rec for rec in cdata["records"]}

    assert by_param["Nitrite"]["agreement_status"] == "AGREEMENT"
    assert by_param["Protein"]["agreement_status"] == "DISCREPANCY"
    assert by_param["Protein"]["discrepancy"] is True
    assert by_param["Glucose"]["agreement_status"] == "NOT_COMPARABLE"
    assert by_param["Ketones"]["agreement_status"] == "REFERENCE_MISSING"
    assert by_param["Bilirubin"]["agreement_status"] == "AI_RESULT_MISSING"

    # Confirm AI prediction Protein was NOT overwritten!
    with session_factory() as db:
        ai_protein = db.scalar(select(ParameterResult).where(ParameterResult.result_id == "RES-T2"))
        assert ai_protein is not None and ai_protein.predicted_value == "1+"
        actions = list(db.scalars(select(AuditLog.action).where(AuditLog.entity_id == "NT-CMP-01")).all())
        assert "ANALYSER_REFERENCE_ADDED" in actions
        assert "VALIDATION_COMPARISON_RUN" in actions

    # Confirm GET /api/validation/sample/{sample_id} returns persisted snapshot
    get_val = client.get("/api/validation/sample/NT-CMP-01")
    assert get_val.status_code == 200
    assert get_val.json()["summary"]["total"] == 5
