"""Automated tests for pad-level LAB/HSV colour feature extraction and baseline comparison."""

import io
import json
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
from app.models.entities import StripRecord

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.features.baseline_comparison import (
    compare_pad_features,
    compute_delta_e_2000,
    compute_delta_e_76,
)
from ml.features.colour_extractor import (
    _circular_median_degrees,
    extract_pad_colour_features,
)


def _encode_png(bgr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).save(buf, format="PNG")
    return buf.getvalue()


def _future_date() -> str:
    return (date.today() + timedelta(days=120)).isoformat()


@pytest.fixture()
def features_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "test_features.db"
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
        yield client, exports_dir, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _seed_vision_analysis_with_crops(
    exports_dir: Path,
    sample_id: str,
    strip_id: str,
    image_id: str,
    capture_stage: str,
    pad_colors_bgr: list[tuple[int, int, int]],
) -> None:
    """Seed vision analysis JSON + real cropped pad PNG files inside the temp export dir."""
    vis_dir = exports_dir / "vision" / image_id
    pads_dir = vis_dir / "pads"
    pads_dir.mkdir(parents=True, exist_ok=True)

    cropped_pads = []
    for idx, bgr_color in enumerate(pad_colors_bgr, start=1):
        pad_img = np.full((60, 60, 3), bgr_color, dtype=np.uint8)
        # Add dark border frame to verify border trimming excludes edge pixels
        cv2.rectangle(pad_img, (0, 0), (59, 59), (15, 15, 15), 4)
        crop_file = pads_dir / f"pad_{idx:02d}.png"
        cv2.imwrite(str(crop_file), pad_img)
        cropped_pads.append(
            {
                "pad_index": idx,
                "bbox": [idx * 70, 10, idx * 70 + 60, 70],
                "class_label": "pad",
                "confidence": 0.95,
                "crop_path": str(crop_file),
                "crop_url": f"/api/vision/artifacts/{image_id}/pads/pad_{idx:02d}.png",
                "crop_width": 60,
                "crop_height": 60,
            }
        )

    analysis_payload = {
        "sample_id": sample_id,
        "strip_id": strip_id,
        "image_id": image_id,
        "capture_stage": capture_stage,
        "analyzed_at": "2026-12-22T08:00:00+00:00",
        "quality_assessment": {
            "quality_status": "pass",
            "quality_score": None,
            "quality_flags": [],
            "recommendation": "OK",
            "thresholds_calibrated": False,
            "thresholds_used": {},
            "metrics": {},
        },
        "detection": {
            "sample_id": sample_id,
            "image_id": image_id,
            "detected_pad_count": len(cropped_pads),
            "expected_pad_count": 10,
            "detections": [],
            "detection_status": "detected_complete",
            "model_path": "test",
            "message": "Seeded test crops",
        },
        "cropped_pads": cropped_pads,
        "annotated_image_url": None,
        "original_image_url": f"/api/images/{image_id}/file",
        "original_image_preserved": True,
    }
    (vis_dir / "analysis.json").write_text(json.dumps(analysis_payload), encoding="utf-8")


def _create_sample_and_image(client: TestClient, sample_id: str, stage: str = "reacted") -> tuple[str, str]:
    s_resp = client.post(
        "/api/samples",
        json={
            "sample_id": sample_id,
            "strip": {
                "brand": "Roche",
                "strip_variant": "Combur 10 Test M",
                "lot_number": "LOT-FEAT-01",
                "expiry_date": _future_date(),
            },
        },
    )
    assert s_resp.status_code == 201
    strip_id = s_resp.json()["strips"][0]["strip_id"]
    img_bytes = _encode_png(np.full((120, 320, 3), (120, 160, 140), dtype=np.uint8))
    img_resp = client.post(
        "/api/images/upload",
        data={"sample_id": sample_id, "strip_id": strip_id, "capture_stage": stage},
        files={"file": (f"{stage}.png", img_bytes, "image/png")},
    )
    assert img_resp.status_code == 201
    return strip_id, img_resp.json()["image_id"]


def test_robust_colour_extraction_excludes_borders_and_glare() -> None:
    # True interior colour: teal-green BGR (140, 170, 80)
    pad = np.full((80, 80, 3), (140, 170, 80), dtype=np.uint8)
    # Bright red border (must be trimmed away by 18% margin!)
    cv2.rectangle(pad, (0, 0), (79, 79), (0, 0, 255), 8)
    # Small specular white glare dot in interior (must not distort median!)
    cv2.rectangle(pad, (36, 36), (44, 44), (255, 255, 255), -1)

    feats = extract_pad_colour_features(pad, border_margin_ratio=0.18)
    pure_feats = extract_pad_colour_features(np.full((80, 80, 3), (140, 170, 80), dtype=np.uint8))

    assert abs(feats["lab_features"]["median_l"] - pure_feats["lab_features"]["median_l"]) < 0.5
    assert abs(feats["lab_features"]["median_a"] - pure_feats["lab_features"]["median_a"]) < 0.5
    assert abs(feats["lab_features"]["median_b"] - pure_feats["lab_features"]["median_b"]) < 0.5
    assert feats["sampling_stats"]["outlier_pixels_excluded"] > 0
    assert feats["sampling_stats"]["pixel_count_interior"] < feats["sampling_stats"]["pixel_count_total"]


def test_circular_hue_median_handles_red_wraparound() -> None:
    angles = np.array([356.0, 358.0, 359.0, 1.0, 2.0, 4.0])
    med = _circular_median_degrees(angles)
    # Distance from 0° must be small (definitely not ~180°!)
    assert min(med, 360.0 - med) <= 4.0


def test_invalid_pad_image_rejected() -> None:
    with pytest.raises(ValueError):
        extract_pad_colour_features(np.array([], dtype=np.uint8))
    with pytest.raises(ValueError):
        extract_pad_colour_features(np.zeros((20, 20), dtype=np.uint8))
    with pytest.raises(ValueError):
        extract_pad_colour_features(np.zeros((2, 2, 3), dtype=np.uint8))


def test_delta_e_and_matching_guards() -> None:
    assert compute_delta_e_76(0, 0, 0) == 0.0
    assert compute_delta_e_2000(50, 10, -20, 50, 10, -20) == pytest.approx(0.0, abs=1e-9)

    lab_a = {"median_l": 80.0, "median_a": -5.0, "median_b": 10.0}
    lab_b = {"median_l": 65.0, "median_a": 12.0, "median_b": 25.0}
    hsv_a = {"median_h": 355.0, "median_s": 20.0, "median_v": 80.0}
    hsv_b = {"median_h": 5.0, "median_s": 45.0, "median_v": 65.0}

    diff = compare_pad_features(
        baseline_strip_id="STR-1",
        reacted_strip_id="STR-1",
        baseline_pad_index=1,
        reacted_pad_index=1,
        baseline_lab=lab_a,
        baseline_hsv=hsv_a,
        reacted_lab=lab_b,
        reacted_hsv=hsv_b,
        baseline_label="pad",
        reacted_label="pad",
    )
    assert diff["delta_l"] == pytest.approx(-15.0)
    assert diff["delta_a"] == pytest.approx(17.0)
    assert diff["delta_b"] == pytest.approx(15.0)
    assert diff["delta_e_76"] > 0
    assert diff["delta_e_2000"] > 0
    assert diff["delta_h"] == pytest.approx(10.0)  # 5 - 355 wrapped cleanly!

    # Different strips MUST be rejected
    with pytest.raises(ValueError, match="different strips"):
        compare_pad_features(
            baseline_strip_id="STR-1",
            reacted_strip_id="STR-2",
            baseline_pad_index=1,
            reacted_pad_index=1,
            baseline_lab=lab_a,
            baseline_hsv=hsv_a,
            reacted_lab=lab_b,
            reacted_hsv=hsv_b,
        )

    # Mismatched pad index MUST be rejected
    with pytest.raises(ValueError, match="mismatched pad indices"):
        compare_pad_features(
            baseline_strip_id="STR-1",
            reacted_strip_id="STR-1",
            baseline_pad_index=1,
            reacted_pad_index=2,
            baseline_lab=lab_a,
            baseline_hsv=hsv_a,
            reacted_lab=lab_b,
            reacted_hsv=hsv_b,
        )

    # Mismatched pad class label MUST be rejected
    with pytest.raises(ValueError, match="mismatched pad labels"):
        compare_pad_features(
            baseline_strip_id="STR-1",
            reacted_strip_id="STR-1",
            baseline_pad_index=1,
            reacted_pad_index=1,
            baseline_lab=lab_a,
            baseline_hsv=hsv_a,
            reacted_lab=lab_b,
            reacted_hsv=hsv_b,
            baseline_label="glucose",
            reacted_label="protein",
        )


def test_missing_baseline_and_paired_extraction_api(features_env) -> None:
    client, exports_dir, _sf = features_env
    strip_id, reacted_img_id = _create_sample_and_image(client, "NT-FEAT-01", stage="reacted")

    # 1. Calling before vision analysis returns 400
    assert client.post(f"/api/features/extract/{reacted_img_id}").status_code == 400

    # 2. Seed reacted vision crops WITHOUT any baseline -> baseline_unavailable
    _seed_vision_analysis_with_crops(
        exports_dir,
        sample_id="NT-FEAT-01",
        strip_id=strip_id,
        image_id=reacted_img_id,
        capture_stage="reacted",
        pad_colors_bgr=[(60, 180, 90), (200, 120, 60)],
    )
    missing_resp = client.post(f"/api/features/extract/{reacted_img_id}")
    assert missing_resp.status_code == 200
    missing_data = missing_resp.json()
    assert missing_data["extraction_status"] == "extracted"
    assert missing_data["baseline_available"] is False
    assert missing_data["paired_pad_count"] == 0
    assert missing_data["pad_count"] == 2
    assert missing_data["pad_features"][0]["comparison_status"] == "baseline_unavailable"
    assert missing_data["pad_features"][0]["color_difference"] is None

    # 3. Upload & extract matching baseline image on SAME strip
    img_bytes = _encode_png(np.full((120, 320, 3), (220, 220, 220), dtype=np.uint8))
    base_upload = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-FEAT-01", "strip_id": strip_id, "capture_stage": "baseline"},
        files={"file": ("baseline.png", img_bytes, "image/png")},
    )
    assert base_upload.status_code == 201
    base_img_id = base_upload.json()["image_id"]

    _seed_vision_analysis_with_crops(
        exports_dir,
        sample_id="NT-FEAT-01",
        strip_id=strip_id,
        image_id=base_img_id,
        capture_stage="baseline",
        pad_colors_bgr=[(220, 220, 220), (210, 215, 220)],
    )
    base_resp = client.post(f"/api/features/extract/{base_img_id}")
    assert base_resp.status_code == 200
    assert base_resp.json()["pad_features"][0]["comparison_status"] == "is_baseline_reference"

    # 4. Re-extract reacted image -> now paired with same-strip baseline!
    paired_resp = client.post(f"/api/features/extract/{reacted_img_id}")
    assert paired_resp.status_code == 200
    paired_data = paired_resp.json()
    assert paired_data["baseline_available"] is True
    assert paired_data["baseline_image_id"] == base_img_id
    assert paired_data["paired_pad_count"] == 2
    first_pad = paired_data["pad_features"][0]
    assert first_pad["comparison_status"] == "paired_with_baseline"
    assert first_pad["baseline_lab_features"] is not None
    assert first_pad["color_difference"]["delta_e_76"] > 0
    assert first_pad["color_difference"]["delta_e_2000"] > 0

    # 5. GET /api/features/sample/{sample_id} returns both images
    sample_resp = client.get("/api/features/sample/NT-FEAT-01")
    assert sample_resp.status_code == 200
    assert sample_resp.json()["total_images"] == 2
    assert sample_resp.json()["baseline_image_count"] == 1
    assert sample_resp.json()["reacted_image_count"] == 1
    assert sample_resp.json()["paired_pad_count"] == 2


def test_different_strip_not_paired_and_no_pads_honest_response(features_env) -> None:
    client, exports_dir, session_factory = features_env
    strip_1, base_img_id = _create_sample_and_image(client, "NT-STRIP-ISO", stage="baseline")
    _seed_vision_analysis_with_crops(
        exports_dir, "NT-STRIP-ISO", strip_1, base_img_id, "baseline", [(220, 220, 220)]
    )
    assert client.post(f"/api/features/extract/{base_img_id}").status_code == 200

    # Add a SECOND distinct strip under the same sample
    with session_factory() as db:
        db.add(
            StripRecord(
                strip_id="STR-SECOND-01",
                sample_id="NT-STRIP-ISO",
                brand="Roche",
                strip_variant="Combur 10 Test M",
                lot_number="LOT-SECOND",
                expiry_date=date.today() + timedelta(days=90),
            )
        )
        db.commit()

    img_bytes = _encode_png(np.full((120, 320, 3), (80, 120, 200), dtype=np.uint8))
    r_upload = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-STRIP-ISO", "strip_id": "STR-SECOND-01", "capture_stage": "reacted"},
        files={"file": ("reacted_s2.png", img_bytes, "image/png")},
    )
    assert r_upload.status_code == 201
    reacted_s2_id = r_upload.json()["image_id"]
    _seed_vision_analysis_with_crops(
        exports_dir, "NT-STRIP-ISO", "STR-SECOND-01", reacted_s2_id, "reacted", [(80, 120, 200)]
    )

    s2_resp = client.post(f"/api/features/extract/{reacted_s2_id}")
    assert s2_resp.status_code == 200
    assert s2_resp.json()["baseline_available"] is False
    assert s2_resp.json()["paired_pad_count"] == 0
    assert s2_resp.json()["pad_features"][0]["comparison_status"] == "baseline_unavailable"

    # Also test image with zero detected pads (real missing model workflow)
    _st, nopad_img_id = _create_sample_and_image(client, "NT-NOPADS-01", stage="reacted")
    assert client.post(f"/api/vision/analyze/{nopad_img_id}").status_code == 200
    np_resp = client.post(f"/api/features/extract/{nopad_img_id}")
    assert np_resp.status_code == 200
    assert np_resp.json()["extraction_status"] == "no_detected_pads"
    assert np_resp.json()["pad_count"] == 0
    assert np_resp.json()["pad_features"] == []
    assert np_resp.json()["baseline_available"] is False
