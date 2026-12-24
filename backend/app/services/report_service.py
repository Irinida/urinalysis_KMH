"""Offline PDF Research Report Generator for NALAM THEDI (RG-QAUS).

Uses Matplotlib's Agg PdfPages backend (already installed offline) to produce
clean multi-page A4 research reports with full traceability and the mandatory
prototype disclaimer.
"""

import os
import secrets
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.entities import Sample, StripRecord
from app.models.foundation import AuditLog
from app.services.analyser_service import (
    get_analyser_records_for_sample,
    get_validation_records_for_sample,
)
from app.services.decision_service import get_sample_decision
from app.services.feature_service import get_sample_features
from app.services.image_storage_service import validate_safe_sample_id
from app.services.prediction_service import get_latest_sample_prediction
from app.services.vision_service import get_vision_results

MANDATORY_DISCLAIMER = (
    "This is a research decision-support prototype. Outputs are not a confirmed "
    "clinical diagnosis and require appropriate professional review."
)

NAVY = "#0F2942"
TEAL = "#0D9488"
SLATE = "#475569"
BORDER = "#CBD5E1"


def _reports_root() -> Path:
    root = (get_settings().resolved_exports_dir / "reports").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _new_page(page_num: int, sample_id: str):
    fig = plt.figure(figsize=(8.27, 11.69))  # A4 portrait
    ax = fig.add_axes([0.06, 0.06, 0.88, 0.88])
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)

    # Header bar
    fig.patches.append(
        plt.Rectangle((0.06, 0.915), 0.88, 0.045, transform=fig.transFigure, facecolor=NAVY, edgecolor="none")
    )
    fig.text(0.075, 0.938, "NALAM THEDI — RG-QAUS Research Report", color="white", fontsize=11, fontweight="bold", va="center")
    fig.text(0.925, 0.938, f"Sample: {sample_id}", color="#99F6E4", fontsize=9, fontweight="bold", ha="right", va="center", family="monospace")

    # Footer disclaimer
    fig.text(0.06, 0.042, MANDATORY_DISCLAIMER, color="#92400E", fontsize=7.2, fontweight="bold")
    fig.text(0.94, 0.025, f"Page {page_num}", color=SLATE, fontsize=7.5, ha="right")
    return fig, ax


def _write_lines(ax, y: float, lines: List[str], size: float = 8.4, color: str = "#1E293B", step: float = 0.021, wrap_width: int = 96) -> float:
    for line in lines:
        wrapped = textwrap.wrap(line, width=wrap_width) or [""]
        for sub in wrapped:
            ax.text(0.01, y, sub, fontsize=size, color=color, va="top")
            y -= step
    return y


def _write_heading(ax, y: float, title: str) -> float:
    ax.plot([0.0, 1.0], [y - 0.008, y - 0.008], color=TEAL, linewidth=1.2)
    ax.text(0.01, y + 0.002, title, fontsize=10, fontweight="bold", color=NAVY, va="bottom")
    return y - 0.024


def generate_sample_pdf_report(db: Session, sample_id: str) -> Dict:
    """Gather all sample records & analyses and write a structured offline PDF report."""
    safe_sid = validate_safe_sample_id(sample_id)
    sample = db.scalars(
        select(Sample)
        .where(Sample.sample_id == safe_sid)
        .options(selectinload(Sample.strips).selectinload(StripRecord.images))
    ).first()
    if sample is None:
        raise AppError(f"Sample '{sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    generated_at = datetime.now(timezone.utc)
    ts_token = generated_at.strftime("%Y%m%dT%H%M%SZ")
    report_id = f"RPT-{ts_token}-{secrets.token_hex(2).upper()}"
    filename = f"{safe_sid}_{ts_token}_{secrets.token_hex(2).upper()}.pdf"
    out_path = (_reports_root() / filename).resolve()

    strips = sample.strips or []
    all_images = [img for st in strips for img in st.images]

    vision_entries = []
    for img in all_images:
        try:
            vision_entries.append((img, get_vision_results(img.image_id)))
        except AppError:
            vision_entries.append((img, None))

    feat_res = get_sample_features(db, safe_sid)
    analyser_res = get_analyser_records_for_sample(db, safe_sid)
    val_res = get_validation_records_for_sample(db, safe_sid)

    try:
        pred_res = get_latest_sample_prediction(safe_sid)
    except AppError:
        pred_res = None

    try:
        dec_res = get_sample_decision(safe_sid)
    except AppError:
        dec_res = None

    warnings_list: List[str] = []
    if pred_res:
        warnings_list.extend(pred_res.warnings)
    if dec_res:
        warnings_list.extend(dec_res.warnings)

    with PdfPages(out_path) as pdf:
        # PAGE 1: Sample metadata, images, IQA, pad detection, colour features summary
        fig, ax = _new_page(1, safe_sid)
        y = 0.94

        # Disclaimer box
        ax.add_patch(plt.Rectangle((0.0, y - 0.045), 1.0, 0.052, facecolor="#FEF3C7", edgecolor="#F59E0B", linewidth=0.8))
        ax.text(0.015, y - 0.01, "RESEARCH PROTOTYPE DISCLAIMER", fontsize=7.8, fontweight="bold", color="#92400E", va="top")
        ax.text(0.015, y - 0.026, MANDATORY_DISCLAIMER, fontsize=7.5, color="#78350F", va="top")
        y -= 0.075

        y = _write_heading(ax, y, "1. Sample & Reagent Strip Metadata")
        meta_lines = [
            f"Sample ID: {sample.sample_id}    |    Status: {sample.sample_status}    |    Report ID: {report_id}",
            f"Registered At: {sample.created_at.isoformat()}    |    Generated At: {generated_at.isoformat()}",
            f"Research Notes: {sample.research_notes or 'None recorded.'}",
        ]
        for st in strips:
            meta_lines.append(
                f"Strip {st.strip_id}: {st.brand} {st.strip_variant} | Lot: {st.lot_number} | Expiry: {st.expiry_date.isoformat()}"
            )
        y = _write_lines(ax, y, meta_lines) - 0.015

        y = _write_heading(ax, y, "2. Capture Timestamps, Image Quality & Pad Detection")
        if not all_images:
            y = _write_lines(ax, y, ["No baseline or reacted strip images attached to this sample."]) - 0.015
        else:
            for img, vis in vision_entries[:6]:
                ts = img.capture_timestamp.isoformat() if img.capture_timestamp else "N/A"
                if vis is None:
                    lines = [f"- {img.image_id} [{img.capture_stage.upper()}] | Captured: {ts} | Vision Analysis: Not run"]
                else:
                    qa = vis.quality_assessment
                    det = vis.detection
                    lines = [
                        f"- {img.image_id} [{img.capture_stage.upper()}] | Captured: {ts} | Quality: {qa.quality_status} (score=null, uncalibrated)",
                        f"  Flags: {', '.join(qa.quality_flags) if qa.quality_flags else 'None'} | Detection: {det.detection_status} ({det.detected_pad_count}/{det.expected_pad_count} pads)",
                    ]
                y = _write_lines(ax, y, lines, size=7.9, step=0.019)
            y -= 0.015

        y = _write_heading(ax, y, "3. Baseline-Referenced Colour Analysis Features")
        if not feat_res.items:
            y = _write_lines(ax, y, ["No pad-level colour feature sets have been extracted for this sample."]) - 0.01
        else:
            for fset in feat_res.items[:4]:
                y = _write_lines(
                    ax,
                    y,
                    [
                        f"- Image {fset.image_id} [{fset.capture_stage}] | Status: {fset.extraction_status} | "
                        f"Version: {fset.processing_version} | Pads: {fset.pad_count} | Baseline Paired: {fset.paired_pad_count}"
                    ],
                    size=7.9,
                    step=0.019,
                )
                for pf in fset.pad_features[:10]:
                    diff_txt = (
                        f"dL={pf.color_difference.delta_l:.2f}, da={pf.color_difference.delta_a:.2f}, "
                        f"db={pf.color_difference.delta_b:.2f}, dE76={pf.color_difference.delta_e_76:.2f}, "
                        f"dE00={pf.color_difference.delta_e_2000:.2f}"
                        if pf.color_difference
                        else pf.comparison_status
                    )
                    y = _write_lines(
                        ax,
                        y,
                        [
                            f"    Pad {pf.pad_index:02d}: LAB=({pf.lab_features.median_l:.1f}, {pf.lab_features.median_a:.1f}, "
                            f"{pf.lab_features.median_b:.1f}) | HSV=({pf.hsv_features.median_h:.1f}deg, "
                            f"{pf.hsv_features.median_s:.1f}%, {pf.hsv_features.median_v:.1f}%) | {diff_txt}"
                        ],
                        size=7.1,
                        step=0.016,
                    )
                    if y < 0.14:
                        break
        pdf.savefig(fig)
        plt.close(fig)

        # PAGE 2: Predictions, Analyser Comparison, Decision Status, Limitations & Warnings
        fig2, ax2 = _new_page(2, safe_sid)
        y2 = 0.94

        y2 = _write_heading(ax2, y2, "4. AI Predictions & Model Version")
        if pred_res is None:
            y2 = _write_lines(ax2, y2, ["Prediction status: Not executed. Model version: none."]) - 0.015
        else:
            p_lines = [
                f"Model Version: {pred_res.model_version}    |    Prediction Status: {pred_res.prediction_status}",
                f"Source Image: {pred_res.source_image_id or 'none'}    |    Strip ID: {pred_res.strip_id or 'none'}",
            ]
            if not pred_res.parameters:
                p_lines.append("No parameter predictions produced (no fake/mock predictions are generated).")
            else:
                for p in pred_res.parameters:
                    conf_str = (
                        f"{p.confidence * 100:.1f}% (calibrated)"
                        if p.confidence_is_calibrated and p.confidence is not None
                        else "null (uncalibrated)"
                    )
                    p_lines.append(
                        f"  Pad {p.pad_index:02d} {p.parameter_name}: {p.predicted_category or '—'} | Conf: {conf_str} | Status: {p.prediction_status}"
                    )
            y2 = _write_lines(ax2, y2, p_lines, size=8.0, step=0.019) - 0.015

        y2 = _write_heading(ax2, y2, "5. Automated Analyser Reference Comparison")
        if not analyser_res.items and not val_res.records:
            y2 = _write_lines(ax2, y2, ["No automated analyser reference records or comparison snapshots exist for this sample."]) - 0.015
        else:
            s = val_res.summary
            c_lines = [
                f"Reference Records: {analyser_res.total} | Comparison Rule: {val_res.rule_version}",
                f"Summary: AGREEMENT={s.get('AGREEMENT',0)}, DISCREPANCY={s.get('DISCREPANCY',0)}, "
                f"NOT_COMPARABLE={s.get('NOT_COMPARABLE',0)}, AI_MISSING={s.get('AI_RESULT_MISSING',0)}, "
                f"REF_MISSING={s.get('REFERENCE_MISSING',0)}, PENDING_REVIEW={s.get('PENDING_REVIEW',0)}",
            ]
            for rec in val_res.records[:15]:
                c_lines.append(
                    f"  - {rec.parameter_name}: AI={rec.ai_value or '—'} vs Analyser={rec.analyser_value or '—'} "
                    f"=> {rec.agreement_status} (Review: {rec.review_status})"
                )
            y2 = _write_lines(ax2, y2, c_lines, size=7.8, step=0.0185) - 0.015

        y2 = _write_heading(ax2, y2, "6. Quality-Gated Decision & Calibration Eligibility")
        if dec_res is None:
            y2 = _write_lines(ax2, y2, ["Decision evaluation has not been executed for this sample."]) - 0.015
        else:
            cal = dec_res.calibration_eligibility
            d_lines = [
                f"Decision Status: {dec_res.decision_status}    |    Engine: {dec_res.engine_version}",
                f"Reference Comparison Status: {dec_res.reference_comparison_status}    |    Baseline Available: {dec_res.baseline_available}",
                f"Required Next Action: {dec_res.required_next_action}",
                f"Failed Checks: {', '.join(dec_res.failed_checks) if dec_res.failed_checks else 'None'}",
                f"Calibration Research Eligible: {cal.eligible_for_future_calibration} | Researcher Approved: {cal.researcher_approved} | Auto-Retrain: {cal.auto_retrain_permitted}",
            ]
            for r in dec_res.reasons[:6]:
                d_lines.append(f"  Reason: {r}")
            y2 = _write_lines(ax2, y2, d_lines, size=7.9, step=0.019) - 0.015

        y2 = _write_heading(ax2, y2, "7. Limitations, Warnings & Integrity Notes")
        lim_lines = [
            "- Image quality thresholds are uncalibrated engineering defaults requiring empirical calibration.",
            "- Uncalibrated model probabilities are never presented as calibrated confidence scores.",
            "- Automated analyser measurements are reference values only, not infallible ground truth.",
            "- No patient names, phone numbers, addresses, or personal identifiers are stored in this report.",
        ]
        for w in warnings_list[:6]:
            lim_lines.append(f"- Warning: {w}")
        _write_lines(ax2, y2, lim_lines, size=7.9, step=0.019, color="#334155")

        pdf.savefig(fig2)
        plt.close(fig2)

    file_size = os.path.getsize(out_path)
    try:
        db.add(
            AuditLog(
                action="REPORT_GENERATED",
                entity_type="sample",
                entity_id=safe_sid,
                actor="local_user",
                details=f"Generated research PDF report {filename} ({file_size} bytes).",
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "report_id": report_id,
        "sample_id": safe_sid,
        "filename": filename,
        "file_size_bytes": file_size,
        "generated_at": generated_at.isoformat(),
        "download_url": f"/api/reports/download/{filename}",
        "disclaimer": MANDATORY_DISCLAIMER,
    }


def list_generated_reports() -> List[Dict]:
    root = _reports_root()
    items = []
    for path in sorted(root.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True):
        stat = path.stat()
        sample_part = path.stem.split("_")[0] if "_" in path.stem else "UNKNOWN"
        items.append(
            {
                "filename": path.name,
                "sample_id": sample_part,
                "file_size_bytes": stat.st_size,
                "generated_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "download_url": f"/api/reports/download/{path.name}",
            }
        )
    return items


def resolve_report_pdf_path(filename: str) -> Path:
    if not filename or ".." in filename or "/" in filename or "\\" in filename or not filename.lower().endswith(".pdf"):
        raise AppError("Invalid report filename.", status_code=400, code="INVALID_FILENAME")
    root = _reports_root()
    target = (root / filename).resolve()
    if not target.is_relative_to(root) or not target.exists() or not target.is_file():
        raise AppError("Report PDF not found.", status_code=404, code="REPORT_NOT_FOUND")
    return target
