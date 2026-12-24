"""Idempotent, non-destructive dataset curation & ingestion script for NALAM THEDI.

Reads:
  - data/urine dataset kama1.xlsx (read-only)
  - data/Image_validation2-*.zip and data/Image_validation4-*.zip (read-only)

Actions:
  1. Audits all rows & image SHA-256 hashes dynamically.
  2. Quarantines cross-barcode duplicate images, column-shifted rows, duplicate
     Excel rows, unmatched images, and Excel-only rows into:
       data/exports/dataset_qa/quarantine_report.csv
  3. Ingests ONLY the clean, unambiguous matched subset into SQLite
     (sample, strip_record, image_record, analyser_result, audit_logs) and
     stores verbatim unmodified image bytes under data/uploads/{sample_id}/.
  4. Copies clean deduplicated images into data/annotation/yolo_combur10/images/raw/
     ready for YOLOv8 bounding-box annotation.
  5. Runs OpenCV preprocessing & uncalibrated IQA on every newly ingested image.

Never modifies or deletes any original .xlsx or .zip file.
"""

import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import zipfile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
for p in (str(PROJECT_ROOT), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import openpyxl
from sqlalchemy import select

from app.core.config import get_settings
from app.database.connection import SessionLocal, init_db
from app.models.entities import AnalyserResult, ImageRecord, Sample, StripRecord
from app.models.foundation import AuditLog
from app.services.image_storage_service import (
    save_original_image_bytes,
    validate_and_extract_metadata,
)
from app.services.vision_service import run_vision_analysis

PARAM_COLS = ["sg", "ph", "leu", "nit", "pro", "glu", "ket", "ubg", "bil", "ery"]
PARAM_UNITS = {
    "sg": "specific_gravity",
    "ph": "pH",
    "leu": "category",
    "nit": "category",
    "pro": "category",
    "glu": "category",
    "ket": "category",
    "ubg": "category",
    "bil": "category",
    "ery": "category",
}


def clean_barcode_from_filename(raw_name: str) -> str:
    stem = Path(raw_name).stem.strip()
    stem = re.sub(r"^Copy of\s+", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\(\d+\)$", "", stem).strip()
    return stem


def norm_barcode(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return re.sub(r"\.0$", "", str(value).strip())


def split_value_and_flag(raw_val: object) -> Tuple[str, Optional[str]]:
    if raw_val is None:
        return "", None
    text = str(raw_val).strip()
    if not text:
        return "", None
    match = re.match(r"^([A-Za-z0-9.+-]+)\s*(\*[A-Za-z]*)?\s*$", text)
    if match:
        base = match.group(1).strip().lower()
        flag = match.group(2).strip() if match.group(2) else None
        return base, (flag or None)
    return text.lower(), None


def is_shifted_row(row_dict: Dict[str, object]) -> Tuple[bool, str]:
    sg_base, _ = split_value_and_flag(row_dict.get("sg"))
    ph_base, _ = split_value_and_flag(row_dict.get("ph"))
    if sg_base:
        try:
            sg_num = float(sg_base)
            if not (0.99 <= sg_num <= 1.06):
                return True, f"SG value '{sg_base}' out of valid range (likely missing SG column shift)."
        except ValueError:
            return True, f"SG value '{sg_base}' is non-numeric."
    if ph_base:
        try:
            ph_num = float(ph_base)
            if not (4.0 <= ph_num <= 9.5):
                return True, f"pH value '{ph_base}' out of valid range."
        except ValueError:
            return True, f"pH value '{ph_base}' is non-numeric (likely column shift)."
    return False, ""


def parse_report_timestamp(date_val: object, time_val: object, fallback_iso: str) -> Tuple[str, str]:
    parsed_date: Optional[date] = None
    if isinstance(date_val, datetime):
        parsed_date = date_val.date()
    elif isinstance(date_val, date):
        parsed_date = date_val
    elif date_val is not None:
        txt = str(date_val).strip()
        m_full = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", txt)
        m_short = re.match(r"^(\d{1,2})\.(\d{1,2})$", txt)
        try:
            if m_full:
                parsed_date = date(int(m_full.group(3)), int(m_full.group(2)), int(m_full.group(1)))
            elif m_short:
                parsed_date = date(2026, int(m_short.group(2)), int(m_short.group(1)))
        except ValueError:
            parsed_date = None

    parsed_time: Optional[time] = None
    if isinstance(time_val, datetime):
        parsed_time = time_val.time()
    elif isinstance(time_val, time):
        parsed_time = time_val
    elif time_val is not None:
        txt = str(time_val).strip()
        m_t = re.match(r"^(\d{1,2}):(\d{2})", txt)
        if m_t:
            try:
                parsed_time = time(int(m_t.group(1)), int(m_t.group(2)))
            except ValueError:
                parsed_time = None

    if parsed_date and parsed_time:
        return datetime.combine(parsed_date, parsed_time, tzinfo=timezone.utc).isoformat(), "excel_date_time"
    if parsed_date:
        return datetime.combine(parsed_date, time(0, 0), tzinfo=timezone.utc).isoformat(), "excel_date_only"
    return fallback_iso, "ingestion_time_missing_excel_date"


def load_excel_dataset(xlsx_path: Path) -> Tuple[List[Dict], Dict[str, int]]:
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    headers = [str(h).strip() if h is not None else "" for h in next(rows_iter)]

    parsed_rows: List[Dict] = []
    bc_counts: Counter = Counter()
    for row_num, raw_vals in enumerate(rows_iter, start=2):
        if not any(v is not None and str(v).strip() != "" for v in raw_vals):
            continue
        row_map = {headers[i]: (raw_vals[i] if i < len(raw_vals) else None) for i in range(len(headers)) if headers[i]}
        bc = norm_barcode(row_map.get("barcode"))
        if not bc:
            continue
        row_map["_row_num"] = row_num
        row_map["_barcode"] = bc
        parsed_rows.append(row_map)
        bc_counts[bc] += 1
    wb.close()
    return parsed_rows, dict(bc_counts)


def scan_image_zips(zip_paths: List[Path]) -> Tuple[Dict[str, List[Dict]], Dict[str, List[Dict]]]:
    by_barcode: Dict[str, List[Dict]] = defaultdict(list)
    by_sha: Dict[str, List[Dict]] = defaultdict(list)

    for zp in zip_paths:
        with zipfile.ZipFile(zp, "r") as zf:
            for info in sorted(zf.infolist(), key=lambda x: x.filename):
                if info.is_dir():
                    continue
                if Path(info.filename).suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                    continue
                raw_bytes = zf.read(info.filename)
                sha = hashlib.sha256(raw_bytes).hexdigest()
                bc = clean_barcode_from_filename(info.filename)
                entry = {
                    "zip_name": zp.name,
                    "member": info.filename,
                    "filename": Path(info.filename).name,
                    "barcode": bc,
                    "sha256": sha,
                    "bytes": raw_bytes,
                }
                by_barcode[bc].append(entry)
                by_sha[sha].append(entry)

    return by_barcode, by_sha


def run_curation_and_ingestion() -> Dict:
    settings = get_settings()
    settings.ensure_data_directories()
    init_db()

    qa_dir = (settings.resolved_exports_dir / "dataset_qa").resolve()
    qa_dir.mkdir(parents=True, exist_ok=True)
    yolo_raw_imgs = (PROJECT_ROOT / "data" / "annotation" / "yolo_combur10" / "images" / "raw").resolve()
    yolo_raw_labels = (PROJECT_ROOT / "data" / "annotation" / "yolo_combur10" / "labels" / "raw").resolve()
    yolo_raw_imgs.mkdir(parents=True, exist_ok=True)
    yolo_raw_labels.mkdir(parents=True, exist_ok=True)

    xlsx_path = PROJECT_ROOT / "data" / "urine dataset kama1.xlsx"
    zip_paths = sorted((PROJECT_ROOT / "data").glob("Image_validation*.zip"))

    rows, bc_counts = load_excel_dataset(xlsx_path)
    imgs_by_bc, imgs_by_sha = scan_image_zips(zip_paths)

    # Identify cross-barcode byte-exact duplicate SHA-256 conflicts
    conflicting_barcodes = set()
    conflicting_shas = set()
    for sha, entries in imgs_by_sha.items():
        unique_bcs = {e["barcode"] for e in entries}
        if len(unique_bcs) > 1:
            conflicting_shas.add(sha)
            conflicting_barcodes.update(unique_bcs)

    quarantine: List[Dict] = []
    excel_by_bc: Dict[str, Dict] = {}

    for r in rows:
        bc = r["_barcode"]
        shifted, shift_reason = is_shifted_row(r)
        if shifted:
            quarantine.append(
                {
                    "category": "column_shifted_excel_row",
                    "barcode": bc,
                    "source": f"{xlsx_path.name}:row_{r['_row_num']}",
                    "reason": shift_reason,
                }
            )
            continue

        if bc in conflicting_barcodes:
            quarantine.append(
                {
                    "category": "cross_barcode_duplicate_image",
                    "barcode": bc,
                    "source": f"{xlsx_path.name}:row_{r['_row_num']}",
                    "reason": "Identical image SHA-256 exists under multiple different barcodes; verify true sample identity.",
                }
            )
            continue

        if bc_counts.get(bc, 0) > 1:
            quarantine.append(
                {
                    "category": "duplicate_excel_row",
                    "barcode": bc,
                    "source": f"{xlsx_path.name}:row_{r['_row_num']}",
                    "reason": f"Barcode appears {bc_counts[bc]} times in Excel; manual deduplication required.",
                }
            )
            continue

        if bc not in imgs_by_bc:
            quarantine.append(
                {
                    "category": "excel_only_no_image",
                    "barcode": bc,
                    "source": f"{xlsx_path.name}:row_{r['_row_num']}",
                    "reason": "Excel record has no matching image in Image_validation zip archives.",
                }
            )
            continue

        excel_by_bc[bc] = r

    # Record images without matching Excel rows
    all_excel_bcs = {r["_barcode"] for r in rows}
    for bc, entries in sorted(imgs_by_bc.items()):
        if bc not in all_excel_bcs:
            for e in entries:
                quarantine.append(
                    {
                        "category": "image_only_no_excel_row",
                        "barcode": bc,
                        "source": f"{e['zip_name']}:{e['filename']}",
                        "reason": "No matching barcode found in urine dataset kama1.xlsx (check for filename typo).",
                    }
                )

    # Track exact stats
    ingestion_ts_iso = datetime.now(timezone.utc).isoformat()
    ingested_samples = 0
    skipped_existing = 0
    ingested_images = 0
    skipped_same_bc_dup_imgs = 0
    ingested_refs = 0
    yolo_exported = 0
    iqa_stats = Counter()
    iqa_flags_counter = Counter()
    current_date_ctx: Optional[object] = None

    # Carry forward Date column within Excel blocks if blank
    row_dates: Dict[str, object] = {}
    for r in rows:
        if r.get("Date") not in (None, ""):
            current_date_ctx = r.get("Date")
        row_dates[r["_barcode"]] = current_date_ctx

    db = SessionLocal()
    try:
        for bc in sorted(excel_by_bc.keys()):
            r = excel_by_bc[bc]
            sample_id = f"NT-KAMA-{bc}"

            # Deduplicate identical image hashes under the same barcode (keep first)
            unique_imgs: List[Dict] = []
            seen_shas = set()
            for e in imgs_by_bc[bc]:
                if e["sha256"] in seen_shas:
                    skipped_same_bc_dup_imgs += 1
                    quarantine.append(
                        {
                            "category": "same_barcode_duplicate_hash",
                            "barcode": bc,
                            "source": f"{e['zip_name']}:{e['filename']}",
                            "reason": "Byte-exact duplicate of another image under the same barcode.",
                        }
                    )
                    continue
                seen_shas.add(e["sha256"])
                unique_imgs.append(e)

            # Export deduplicated images to YOLO annotation workspace (idempotent)
            for idx, e in enumerate(unique_imgs, start=1):
                suffix = f"_{idx}" if len(unique_imgs) > 1 else ""
                dest = yolo_raw_imgs / f"{sample_id}{suffix}.jpg"
                if not dest.exists():
                    dest.write_bytes(e["bytes"])
                    yolo_exported += 1

            # Skip SQLite insert if already ingested
            if db.scalars(select(Sample).where(Sample.sample_id == sample_id)).first() is not None:
                skipped_existing += 1
                continue

            ref_ts_iso, ts_source = parse_report_timestamp(
                row_dates.get(bc),
                r.get("Report_time"),
                ingestion_ts_iso,
            )

            strip_id = f"STR-KAMA-{bc}"
            sample = Sample(
                sample_id=sample_id,
                sample_status="reacted_captured",
                research_notes=(
                    f"Pilot dataset import from {xlsx_path.name} (row {r['_row_num']}). "
                    f"Exact Roche Combur 10 variant, lot number, and expiry date pending lab confirmation "
                    f"(sentinel expiry 1970-01-01 used). Reacted-only image; no baseline strip image. "
                    f"Excel colour={r.get('colour') or 'N/A'}, clarity={r.get('clarity') or 'N/A'}."
                ),
            )
            strip = StripRecord(
                strip_id=strip_id,
                sample_id=sample_id,
                brand="Roche",
                strip_variant="Combur 10 (pending lab confirmation)",
                lot_number="UNSPECIFIED-PILOT",
                expiry_date=date(1970, 1, 1),
            )
            db.add(sample)
            db.flush()
            db.add(strip)

            new_image_ids: List[str] = []
            for e in unique_imgs:
                meta, capture_ts, ext, _mime = validate_and_extract_metadata(
                    file_bytes=e["bytes"],
                    original_filename=e["filename"],
                    declared_content_type="image/jpeg",
                    client_capture_timestamp=ref_ts_iso,
                    client_device_info=f"pilot_zip:{e['zip_name']}",
                    capture_source="pilot_dataset_import",
                )
                meta["source_archive"] = e["zip_name"]
                rel_path, _abs_path = save_original_image_bytes(
                    sample_id=sample_id,
                    capture_stage="reacted",
                    extension=ext,
                    file_bytes=e["bytes"],
                )
                image_id = f"IMG-KAMA-{bc}" if len(unique_imgs) == 1 else f"IMG-KAMA-{bc}-{len(new_image_ids)+1}"
                db.add(
                    ImageRecord(
                        image_id=image_id,
                        strip_id=strip_id,
                        capture_stage="reacted",
                        image_path=rel_path,
                        capture_timestamp=capture_ts,
                        image_metadata=json.dumps(meta),
                        image_status="uploaded",
                    )
                )
                new_image_ids.append(image_id)
                ingested_images += 1

            # Insert all 10 parameter reference measurements from Excel
            for param in PARAM_COLS:
                raw_val = r.get(param)
                if raw_val is None or str(raw_val).strip() == "":
                    continue
                base_val, flag_note = split_value_and_flag(raw_val)
                if not base_val:
                    continue
                ref_id = f"REF-KAMA-{bc}-{param.upper()}"
                db.add(
                    AnalyserResult(
                        reference_id=ref_id,
                        sample_id=sample_id,
                        analyser_model="Pilot Reference (model pending lab confirmation)",
                        result_data=json.dumps(
                            {
                                "measurement_timestamp": ref_ts_iso,
                                "timestamp_source": ts_source,
                                "parameter_name": param,
                                "reference_result": base_val,
                                "raw_value": str(raw_val).strip(),
                                "flag_annotation": flag_note,
                                "reference_unit_or_category": PARAM_UNITS[param],
                                "authorised_by": "pilot_dataset_import",
                                "notes": (
                                    f"ref_read_sec={r.get('reference_reading_time(sec)')}, "
                                    f"img_cap_sec={r.get('image_captured_time(sec)')}"
                                ),
                            }
                        ),
                        source_type="excel_pilot_import",
                    )
                )
                ingested_refs += 1

            db.add(
                AuditLog(
                    action="SAMPLE_REGISTERED",
                    entity_type="sample",
                    entity_id=sample_id,
                    actor="dataset_ingestion",
                    details=(
                        f"Ingested clean pilot sample {sample_id} from {xlsx_path.name} "
                        f"with {len(new_image_ids)} reacted image(s) and Excel reference values."
                    ),
                )
            )
            db.commit()
            ingested_samples += 1

            # Run real OpenCV preprocessing & uncalibrated IQA on each ingested image
            for img_id in new_image_ids:
                vis_res = run_vision_analysis(db, img_id)
                iqa_stats[vis_res.quality_assessment.quality_status] += 1
                for fl in vis_res.quality_assessment.quality_flags:
                    iqa_flags_counter[fl] += 1
    finally:
        db.close()

    # Write quarantine CSV report
    q_csv_path = qa_dir / "quarantine_report.csv"
    with open(q_csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["category", "barcode", "source", "reason"])
        writer.writeheader()
        for item in quarantine:
            writer.writerow(item)

    summary = {
        "source_excel": xlsx_path.name,
        "source_zips": [zp.name for zp in zip_paths],
        "ingested_samples": ingested_samples,
        "skipped_existing_samples": skipped_existing,
        "ingested_images": ingested_images,
        "skipped_same_barcode_duplicate_images": skipped_same_bc_dup_imgs,
        "ingested_reference_records": ingested_refs,
        "yolo_raw_images_exported": yolo_exported,
        "quarantine_count": len(quarantine),
        "quarantine_by_category": dict(Counter(q["category"] for q in quarantine)),
        "iqa_status_counts": dict(iqa_stats),
        "iqa_flag_counts": dict(iqa_flags_counter.most_common()),
        "quarantine_report_csv": "data/exports/dataset_qa/quarantine_report.csv",
        "yolo_workspace": "data/annotation/yolo_combur10/",
        "draft_parameter_dictionary": "data/config/parameter_dictionary.draft.json",
    }

    (qa_dir / "ingestion_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    result = run_curation_and_ingestion()
    print(json.dumps(result, indent=2))
