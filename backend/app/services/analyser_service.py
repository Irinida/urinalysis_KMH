"""Service for Automated Analyser Reference Data and Validation Comparison.

Guarantees:
- Never overwrites AI predictions (`parameter_result`).
- Never modifies model calibration automatically.
- Prevents duplicate reference entries.
- Logs every imported record and comparison in `audit_logs`.
- Treats analyser measurements as reference data for review, not infallible ground truth.
"""

import csv
import io
import json
import secrets
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT
from app.core.exceptions import AppError
from app.models.entities import AnalyserResult, ParameterResult, Sample, StripRecord, ValidationRecord
from app.models.foundation import AuditLog
from app.schemas.analyser import (
    AnalyserRecordResponse,
    CsvImportResponse,
    CsvRowError,
    ManualAnalyserEntryRequest,
    SampleAnalyserResponse,
    ValidationCompareResponse,
    ValidationRecordResponse,
)
from app.services.image_storage_service import validate_safe_sample_id

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.validation.comparator import (
    COMPARISON_RULE_VERSION,
    compare_parameter_result,
    summarize_comparisons,
)

DEFAULT_COLUMN_MAPPING: Dict[str, str] = {
    "sample_id": "sample_id",
    "analyser_model": "analyser_model",
    "measurement_timestamp": "measurement_timestamp",
    "parameter_name": "parameter_name",
    "reference_result": "reference_result",
    "reference_unit_or_category": "reference_unit_or_category",
}

PARAM_DICT_CANDIDATES = (
    PROJECT_ROOT / "data" / "config" / "parameter_dictionary.combur10m.json",
    PROJECT_ROOT / "data" / "config" / "parameter_dictionary.json",
)


def _load_parameter_units() -> Dict[str, str]:
    """Load laboratory-confirmed parameter units from parameter dictionary config."""
    for path in PARAM_DICT_CANDIDATES:
        if not path.exists() or not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not payload.get("confirmed_by_laboratory"):
            continue
        units: Dict[str, str] = {}
        for entry in payload.get("parameters", []):
            name = str(entry.get("parameter_name", "")).strip().lower()
            unit = str(entry.get("units", "")).strip()
            if name and unit:
                units[name] = unit
        return units
    return {}


def _gen_id(prefix: str) -> str:
    tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"{prefix}-{tag}-{secrets.token_hex(3).upper()}"


def _parse_iso_timestamp(raw: str) -> datetime:
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Measurement timestamp is empty.")
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    parsed = datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _decode_result_data(raw: Optional[str]) -> Dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _to_analyser_response(row: AnalyserResult) -> AnalyserRecordResponse:
    data = _decode_result_data(row.result_data)
    return AnalyserRecordResponse(
        reference_id=row.reference_id,
        sample_id=row.sample_id,
        analyser_model=row.analyser_model,
        imported_at=row.imported_at,
        source_type=row.source_type,
        measurement_timestamp=data.get("measurement_timestamp"),
        parameter_name=data.get("parameter_name"),
        reference_result=data.get("reference_result"),
        reference_unit_or_category=data.get("reference_unit_or_category"),
        authorised_by=data.get("authorised_by"),
        notes=data.get("notes"),
    )


def _duplicate_exists(
    db: Session,
    *,
    sample_id: str,
    analyser_model: str,
    parameter_name: str,
    reference_result: str,
    reference_unit_or_category: str,
    measurement_timestamp_iso: str,
) -> bool:
    existing_rows = db.scalars(
        select(AnalyserResult).where(AnalyserResult.sample_id == sample_id)
    ).all()
    for row in existing_rows:
        data = _decode_result_data(row.result_data)
        if (
            row.analyser_model.strip().lower() == analyser_model.strip().lower()
            and str(data.get("parameter_name", "")).strip().lower() == parameter_name.strip().lower()
            and str(data.get("reference_result", "")).strip().lower() == reference_result.strip().lower()
            and str(data.get("reference_unit_or_category", "")).strip().lower()
            == reference_unit_or_category.strip().lower()
            and str(data.get("measurement_timestamp", "")).strip() == measurement_timestamp_iso
        ):
            return True
    return False


def create_manual_entry(db: Session, payload: ManualAnalyserEntryRequest) -> AnalyserRecordResponse:
    """Validate and insert one manually entered authorised analyser reference record."""
    safe_sample_id = validate_safe_sample_id(payload.sample_id)
    sample = db.scalars(select(Sample).where(Sample.sample_id == safe_sample_id)).first()
    if sample is None:
        raise AppError(f"Sample '{payload.sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    ts_utc = payload.measurement_timestamp
    if ts_utc.tzinfo is None:
        ts_utc = ts_utc.replace(tzinfo=timezone.utc)
    else:
        ts_utc = ts_utc.astimezone(timezone.utc)
    ts_iso = ts_utc.isoformat()

    if _duplicate_exists(
        db,
        sample_id=safe_sample_id,
        analyser_model=payload.analyser_model,
        parameter_name=payload.parameter_name,
        reference_result=payload.reference_result,
        reference_unit_or_category=payload.reference_unit_or_category,
        measurement_timestamp_iso=ts_iso,
    ):
        raise AppError(
            f"Duplicate analyser reference record for sample '{safe_sample_id}' "
            f"and parameter '{payload.parameter_name}' at {ts_iso}.",
            status_code=409,
            code="DUPLICATE_REFERENCE_RECORD",
        )

    ref_id = _gen_id("REF")
    result_data = {
        "measurement_timestamp": ts_iso,
        "parameter_name": payload.parameter_name,
        "reference_result": payload.reference_result,
        "reference_unit_or_category": payload.reference_unit_or_category,
        "authorised_by": payload.authorised_by or "authorised_lab_user",
        "notes": payload.notes,
    }
    record = AnalyserResult(
        reference_id=ref_id,
        sample_id=safe_sample_id,
        analyser_model=payload.analyser_model,
        result_data=json.dumps(result_data),
        source_type="manual_entry",
    )

    try:
        db.add(record)
        db.add(
            AuditLog(
                action="ANALYSER_REFERENCE_ADDED",
                entity_type="sample",
                entity_id=safe_sample_id,
                actor=payload.authorised_by or "authorised_lab_user",
                details=(
                    f"Manual analyser reference {ref_id}: {payload.parameter_name}="
                    f"{payload.reference_result} ({payload.reference_unit_or_category}) "
                    f"from {payload.analyser_model}."
                ),
            )
        )
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise

    return _to_analyser_response(record)


def import_analyser_csv(
    db: Session,
    *,
    csv_bytes: bytes,
    default_analyser_model: Optional[str] = None,
    column_mapping: Optional[Dict[str, str]] = None,
    authorised_by: str = "authorised_lab_user",
) -> CsvImportResponse:
    """Import analyser reference rows from a CSV using configurable column mapping."""
    if not csv_bytes:
        raise AppError("Uploaded CSV file is empty.", status_code=400, code="EMPTY_FILE")

    try:
        text = csv_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError("CSV file must be UTF-8 encoded.", status_code=400, code="INVALID_ENCODING") from exc

    mapping = {**DEFAULT_COLUMN_MAPPING, **(column_mapping or {})}
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise AppError("CSV file has no header row.", status_code=400, code="INVALID_CSV")

    imported: List[AnalyserRecordResponse] = []
    errors: List[CsvRowError] = []
    duplicate_count = 0

    for row_num, row in enumerate(reader, start=2):
        raw_sid = (row.get(mapping["sample_id"]) or "").strip()
        raw_param = (row.get(mapping["parameter_name"]) or "").strip()
        raw_val = (row.get(mapping["reference_result"]) or "").strip()
        raw_unit = (row.get(mapping["reference_unit_or_category"]) or "").strip()
        raw_model = (row.get(mapping["analyser_model"]) or default_analyser_model or "").strip()
        raw_ts = (row.get(mapping["measurement_timestamp"]) or "").strip()

        if not raw_sid or not raw_param or not raw_val or not raw_unit or not raw_model or not raw_ts:
            errors.append(
                CsvRowError(
                    row_number=row_num,
                    reason="Missing one or more required fields (sample_id, analyser_model, measurement_timestamp, parameter_name, reference_result, reference_unit_or_category).",
                    raw_sample_id=raw_sid or None,
                    raw_parameter=raw_param or None,
                )
            )
            continue

        try:
            safe_sid = validate_safe_sample_id(raw_sid)
        except AppError:
            errors.append(CsvRowError(row_number=row_num, reason=f"Invalid sample_id '{raw_sid}'.", raw_sample_id=raw_sid, raw_parameter=raw_param))
            continue

        if db.scalars(select(Sample.sample_id).where(Sample.sample_id == safe_sid)).first() is None:
            errors.append(CsvRowError(row_number=row_num, reason=f"Sample '{safe_sid}' does not exist.", raw_sample_id=safe_sid, raw_parameter=raw_param))
            continue

        try:
            ts_iso = _parse_iso_timestamp(raw_ts).isoformat()
        except ValueError:
            errors.append(CsvRowError(row_number=row_num, reason=f"Invalid measurement_timestamp '{raw_ts}'. Use ISO-8601 format.", raw_sample_id=safe_sid, raw_parameter=raw_param))
            continue

        if _duplicate_exists(
            db,
            sample_id=safe_sid,
            analyser_model=raw_model,
            parameter_name=raw_param,
            reference_result=raw_val,
            reference_unit_or_category=raw_unit,
            measurement_timestamp_iso=ts_iso,
        ):
            duplicate_count += 1
            errors.append(CsvRowError(row_number=row_num, reason=f"Duplicate reference record skipped for '{safe_sid}' / '{raw_param}'.", raw_sample_id=safe_sid, raw_parameter=raw_param))
            continue

        ref_id = _gen_id("REF")
        rec = AnalyserResult(
            reference_id=ref_id,
            sample_id=safe_sid,
            analyser_model=raw_model,
            result_data=json.dumps(
                {
                    "measurement_timestamp": ts_iso,
                    "parameter_name": raw_param,
                    "reference_result": raw_val,
                    "reference_unit_or_category": raw_unit,
                    "authorised_by": authorised_by,
                }
            ),
            source_type="csv_import",
        )
        db.add(rec)
        db.add(
            AuditLog(
                action="ANALYSER_REFERENCE_IMPORTED",
                entity_type="sample",
                entity_id=safe_sid,
                actor=authorised_by,
                details=f"CSV import {ref_id}: {raw_param}={raw_val} ({raw_unit}) from {raw_model}.",
            )
        )
        db.flush()
        imported.append(_to_analyser_response(rec))

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return CsvImportResponse(
        imported_count=len(imported),
        duplicate_count=duplicate_count,
        rejected_count=len(errors) - duplicate_count,
        imported_records=imported,
        errors=errors,
        column_mapping_used=mapping,
    )


def get_analyser_records_for_sample(db: Session, sample_id: str) -> SampleAnalyserResponse:
    safe_sample_id = validate_safe_sample_id(sample_id)
    sample = db.scalars(select(Sample).where(Sample.sample_id == safe_sample_id)).first()
    if sample is None:
        raise AppError(f"Sample '{sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    rows = db.scalars(
        select(AnalyserResult)
        .where(AnalyserResult.sample_id == safe_sample_id)
        .order_by(AnalyserResult.imported_at.desc(), AnalyserResult.reference_id.desc())
    ).all()
    items = [_to_analyser_response(row) for row in rows]
    return SampleAnalyserResponse(sample_id=safe_sample_id, total=len(items), items=items)


def _load_latest_ai_parameters(db: Session, sample_id: str) -> Dict[str, ParameterResult]:
    """Retrieve latest AI parameter predictions linked to sample strips (never modified)."""
    rows = db.scalars(
        select(ParameterResult)
        .join(StripRecord, ParameterResult.strip_id == StripRecord.strip_id)
        .where(StripRecord.sample_id == sample_id)
    ).all()
    result_map: Dict[str, ParameterResult] = {}
    for row in rows:
        result_map[row.parameter_name.strip().lower()] = row
    return result_map


def compare_sample_against_analyser(
    db: Session,
    sample_id: str,
    confirmed_equivalences: Optional[Dict[str, str]] = None,
) -> ValidationCompareResponse:
    """Compare AI predictions and matched analyser references; persist VALIDATION_RECORD rows."""
    safe_sample_id = validate_safe_sample_id(sample_id)
    sample = db.scalars(select(Sample).where(Sample.sample_id == safe_sample_id)).first()
    if sample is None:
        raise AppError(f"Sample '{sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    ai_by_param = _load_latest_ai_parameters(db, safe_sample_id)

    ref_rows = db.scalars(
        select(AnalyserResult)
        .where(AnalyserResult.sample_id == safe_sample_id)
        .order_by(AnalyserResult.imported_at.desc())
    ).all()
    ref_by_param: Dict[str, Tuple[str, str, str]] = {}
    display_names: Dict[str, str] = {}

    for row in ref_rows:
        data = _decode_result_data(row.result_data)
        p_name = str(data.get("parameter_name", "")).strip()
        if not p_name:
            continue
        key = p_name.lower()
        display_names.setdefault(key, p_name)
        if key not in ref_by_param:
            ref_by_param[key] = (
                str(data.get("reference_result", "")),
                str(data.get("reference_unit_or_category", "")),
                row.analyser_model,
            )

    for key, ai_row in ai_by_param.items():
        display_names.setdefault(key, ai_row.parameter_name)

    all_keys = sorted(set(ai_by_param.keys()) | set(ref_by_param.keys()))
    param_units = _load_parameter_units()
    compared_raw: List[Dict] = []
    response_records: List[ValidationRecordResponse] = []

    try:
        # Clear prior validation snapshot for this sample before storing fresh comparison
        prior_vals = db.scalars(
            select(ValidationRecord).where(ValidationRecord.sample_id == safe_sample_id)
        ).all()
        for pv in prior_vals:
            db.delete(pv)
        db.flush()

        for key in all_keys:
            param_display = display_names[key]
            ai_row = ai_by_param.get(key)
            ref_tuple = ref_by_param.get(key)

            comp = compare_parameter_result(
                sample_id=safe_sample_id,
                parameter_name=param_display,
                ai_value=ai_row.predicted_value if ai_row else None,
                ai_prediction_status=ai_row.prediction_status if ai_row else None,
                ai_unit_or_category=param_units.get(key, "strip_category") if ai_row else None,
                analyser_value=ref_tuple[0] if ref_tuple else None,
                analyser_unit_or_category=ref_tuple[1] if ref_tuple else None,
                confirmed_equivalences=confirmed_equivalences,
            )
            compared_raw.append(comp)

            val_id = _gen_id("VAL")
            review_status = (
                "REVIEW_REQUIRED"
                if comp["agreement_status"] in ("DISCREPANCY", "NOT_COMPARABLE", "PENDING_REVIEW")
                else "NO_ACTION_REQUIRED"
                if comp["agreement_status"] == "AGREEMENT"
                else "AWAITING_DATA"
            )

            db.add(
                ValidationRecord(
                    validation_id=val_id,
                    sample_id=safe_sample_id,
                    parameter_name=param_display,
                    ai_value=comp["ai_value"],
                    analyser_value=comp["analyser_value"],
                    agreement_status=comp["agreement_status"],
                    comparison_notes=comp["comparison_notes"],
                )
            )
            response_records.append(
                ValidationRecordResponse(
                    validation_id=val_id,
                    sample_id=safe_sample_id,
                    parameter_name=param_display,
                    ai_value=comp["ai_value"],
                    analyser_value=comp["analyser_value"],
                    agreement_status=comp["agreement_status"],
                    discrepancy=comp["discrepancy"],
                    comparison_notes=comp["comparison_notes"],
                    review_status=review_status,
                )
            )

        summary = summarize_comparisons(compared_raw)
        db.add(
            AuditLog(
                action="VALIDATION_COMPARISON_RUN",
                entity_type="sample",
                entity_id=safe_sample_id,
                actor="system_validation",
                details=(
                    f"Compared {summary['total']} parameter(s): agreement={summary['AGREEMENT']}, "
                    f"discrepancy={summary['DISCREPANCY']}, not_comparable={summary['NOT_COMPARABLE']}, "
                    f"missing_ai={summary['AI_RESULT_MISSING']}, missing_ref={summary['REFERENCE_MISSING']}."
                ),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return ValidationCompareResponse(
        sample_id=safe_sample_id,
        compared_at=datetime.now(timezone.utc),
        rule_version=COMPARISON_RULE_VERSION,
        summary=summary,
        records=response_records,
    )


def get_validation_records_for_sample(db: Session, sample_id: str) -> ValidationCompareResponse:
    safe_sample_id = validate_safe_sample_id(sample_id)
    sample = db.scalars(select(Sample).where(Sample.sample_id == safe_sample_id)).first()
    if sample is None:
        raise AppError(f"Sample '{sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    rows = db.scalars(
        select(ValidationRecord)
        .where(ValidationRecord.sample_id == safe_sample_id)
        .order_by(ValidationRecord.parameter_name.asc())
    ).all()

    raw_list = []
    resp_list = []
    for row in rows:
        is_disc = row.agreement_status == "DISCREPANCY"
        raw_list.append({"agreement_status": row.agreement_status, "discrepancy": is_disc})
        review_status = (
            "REVIEW_REQUIRED"
            if row.agreement_status in ("DISCREPANCY", "NOT_COMPARABLE", "PENDING_REVIEW")
            else "NO_ACTION_REQUIRED"
            if row.agreement_status == "AGREEMENT"
            else "AWAITING_DATA"
        )
        resp_list.append(
            ValidationRecordResponse(
                validation_id=row.validation_id,
                sample_id=row.sample_id,
                parameter_name=row.parameter_name,
                ai_value=row.ai_value,
                analyser_value=row.analyser_value,
                agreement_status=row.agreement_status,
                discrepancy=is_disc,
                comparison_notes=row.comparison_notes,
                review_status=review_status,
            )
        )

    return ValidationCompareResponse(
        sample_id=safe_sample_id,
        compared_at=datetime.now(timezone.utc),
        rule_version=COMPARISON_RULE_VERSION,
        summary=summarize_comparisons(raw_list),
        records=resp_list,
    )
