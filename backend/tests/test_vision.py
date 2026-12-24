"""Automated tests for OpenCV preprocessing, IQA, YOLOv8 interface, pad extraction, and vision APIs."""

import hashlib
import io
import sys
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.config import PROJECT_ROOT, get_settings
from app.database.connection import Base, get_db
from app.main import app
from app.models.entities import QualityEvent
from app.models.foundation import AuditLog

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.detection.pad_detector import (
    YoloPadDetector,
    _sort_detections_along_strip,
    draw_detections_on_copy,
)
from ml.detection.pad_extractor import extract_detected_pads
from ml.preprocessing.config import QualityThresholds
from ml.preprocessing.image_preprocessor import preprocess_and_measure
from ml.preprocessing.quality_assessment import assess_image_quality


def _make_clear_strip_bgr(width: int = 800, height: int = 300) -> np.ndarray:
    """Create a sharp synthetic strip image with 10 high-contrast reagent pads on a neutral background."""
    img = np.full((height, width, 3), (75, 80, 85), dtype=np.uint8)
    # White plastic strip centered well away from borders
    strip_x1, strip_y1, strip_x2, strip_y2 = 90, 105, 710, 195
    cv2.rectangle(img, (strip_x1, strip_y1), (strip_x2, strip_y2), (235, 235, 235), -1)
    cv2.rectangle(img, (strip_x1, strip_y1), (strip_x2, strip_y2), (30, 30, 30), 2)

    pad_colors = [
        (190, 210, 220),
        (140, 200, 160),
        (90, 170, 210),
        (160, 120, 200),
        (60, 180, 190),
        (120, 190, 90),
        (180, 150, 70),
        (80, 110, 200),
        (170, 200, 100),
        (110, 110, 210),
    ]
    pad_w, pad_h = 40, 56
    gap = 18
    start_x = strip_x1 + 26
    pad_y = strip_y1 + 17
    for idx, color in enumerate(pad_colors):
        px = start_x + idx * (pad_w + gap)
        cv2.rectangle(img, (px, pad_y), (px + pad_w, pad_y + pad_h), color, -1)
        cv2.rectangle(img, (px, pad_y), (px + pad_w, pad_y + pad_h), (40, 40, 40), 1)
    return img


def _encode_png(bgr: np.ndarray) -> bytes:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    return buf.getvalue()


def _encode_jpeg_with_orientation(bgr: np.ndarray, orientation_tag: int) -> bytes:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)
    exif = pil_img.getexif()
    exif[274] = orientation_tag  # EXIF Orientation
    buf = io.BytesIO()
    pil_img.save(buf, format="JPEG", exif=exif.tobytes(), quality=95)
    return buf.getvalue()


def _future_date() -> str:
    return (date.today() + timedelta(days=90)).isoformat()


@pytest.fixture()
def vision_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "test_vision.db"
    upload_dir = tmp_path / "uploads"
    models_dir = tmp_path / "models"
    exports_dir = tmp_path / "exports"
    for d in (upload_dir, models_dir, exports_dir):
        d.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(upload_dir))
    monkeypatch.setattr(settings, "models_dir", str(models_dir))
    monkeypatch.setattr(settings, "exports_dir", str(exports_dir))
    monkeypatch.setattr(settings, "yolo_model_filename", "best.pt")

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
        yield client, tmp_path, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def _upload_sample_and_image(client: TestClient, sample_id: str, image_bytes: bytes, filename: str, mime: str) -> str:
    s_resp = client.post(
        "/api/samples",
        json={
            "sample_id": sample_id,
            "strip": {
                "brand": "Roche",
                "strip_variant": "Combur 10 Test M",
                "lot_number": "LOT-VIS-01",
                "expiry_date": _future_date(),
            },
        },
    )
    assert s_resp.status_code == 201
    strip_id = s_resp.json()["strips"][0]["strip_id"]
    img_resp = client.post(
        "/api/images/upload",
        data={"sample_id": sample_id, "strip_id": strip_id, "capture_stage": "reacted"},
        files={"file": (filename, image_bytes, mime)},
    )
    assert img_resp.status_code == 201
    return img_resp.json()["image_id"]


def test_clear_strip_passes_iqa_and_reports_missing_model_honestly(vision_env) -> None:
    client, _tmp, _sf = vision_env
    clear_bytes = _encode_png(_make_clear_strip_bgr())
    original_sha = hashlib.sha256(clear_bytes).hexdigest()

    image_id = _upload_sample_and_image(client, "NT-VIS-CLEAR-01", clear_bytes, "clear.png", "image/png")

    resp = client.post(f"/api/vision/analyze/{image_id}")
    assert resp.status_code == 200
    data = resp.json()

    assert data["quality_assessment"]["quality_status"] == "pass"
    assert data["quality_assessment"]["quality_score"] is None
    assert data["quality_assessment"]["thresholds_calibrated"] is False
    assert data["quality_assessment"]["quality_flags"] == []

    det = data["detection"]
    assert det["sample_id"] == "NT-VIS-CLEAR-01"
    assert det["image_id"] == image_id
    assert det["detection_status"] == "model_not_configured"
    assert det["detected_pad_count"] == 0
    assert det["detections"] == []
    assert data["cropped_pads"] == []
    assert data["annotated_image_url"] is None
    assert data["original_image_preserved"] is True

    # Original file remains untouched byte-for-byte
    assert hashlib.sha256(client.get(f"/api/images/{image_id}/file").content).hexdigest() == original_sha

    # GET /api/vision/results/{image_id} returns persisted result
    persisted = client.get(f"/api/vision/results/{image_id}")
    assert persisted.status_code == 200
    assert persisted.json()["image_id"] == image_id


def test_blur_glare_exposure_and_orientation_flags(vision_env) -> None:
    client, tmp_path, session_factory = vision_env
    thresholds = QualityThresholds()

    # 1. Blurred strip
    blurred_bgr = cv2.GaussianBlur(_make_clear_strip_bgr(), (31, 31), 10)
    blur_id = _upload_sample_and_image(client, "NT-VIS-BLUR-01", _encode_png(blurred_bgr), "blur.png", "image/png")
    blur_res = client.post(f"/api/vision/analyze/{blur_id}").json()
    assert blur_res["quality_assessment"]["quality_status"] == "review"
    assert "BLUR_DETECTED" in blur_res["quality_assessment"]["quality_flags"]

    # Confirm QualityEvent & AuditLog written to SQLite
    with session_factory() as db:
        events = list(db.scalars(select(QualityEvent).where(QualityEvent.sample_id == "NT-VIS-BLUR-01")).all())
        assert len(events) >= 1
        actions = list(db.scalars(select(AuditLog.action).where(AuditLog.entity_id == "NT-VIS-BLUR-01")).all())
        assert "VISION_ANALYZED" in actions

    # 2. Glare strip (specular white reflection patch)
    glare_bgr = _make_clear_strip_bgr()
    cv2.rectangle(glare_bgr, (200, 60), (520, 220), (255, 255, 255), -1)
    glare_path = tmp_path / "glare.png"
    glare_path.write_bytes(_encode_png(glare_bgr))
    _, _, glare_metrics = preprocess_and_measure(glare_path, thresholds=thresholds)
    glare_qa = assess_image_quality(glare_metrics, thresholds=thresholds)
    assert "GLARE_DETECTED" in glare_qa["quality_flags"]
    assert glare_qa["quality_status"] == "review"

    # 3. Underexposed & Overexposed
    dark_path = tmp_path / "dark.png"
    dark_path.write_bytes(_encode_png(np.full((300, 800, 3), 12, dtype=np.uint8)))
    _, _, dark_metrics = preprocess_and_measure(dark_path, thresholds=thresholds)
    assert "UNDEREXPOSURE" in assess_image_quality(dark_metrics, thresholds=thresholds)["quality_flags"]

    bright_path = tmp_path / "bright.png"
    bright_path.write_bytes(_encode_png(np.full((300, 800, 3), 248, dtype=np.uint8)))
    _, _, bright_metrics = preprocess_and_measure(bright_path, thresholds=thresholds)
    assert "OVEREXPOSURE" in assess_image_quality(bright_metrics, thresholds=thresholds)["quality_flags"]

    # 4. EXIF orientation handling (Orientation=6 -> 90° rotated)
    oriented_bytes = _encode_jpeg_with_orientation(_make_clear_strip_bgr(), orientation_tag=6)
    orient_path = tmp_path / "oriented.jpg"
    orient_path.write_bytes(oriented_bytes)
    _, _, orient_metrics = preprocess_and_measure(orient_path, thresholds=thresholds)
    assert orient_metrics["orientation_applied"] is True
    assert orient_metrics["exif_orientation_tag"] == 6
    orient_qa = assess_image_quality(orient_metrics, thresholds=thresholds)
    assert "ORIENTATION_CORRECTED_FROM_EXIF" in orient_qa["quality_flags"]

    # 5. Truncated / touching frame border (possible obstruction or missing pads)
    trunc_bgr = np.full((300, 800, 3), (70, 75, 80), dtype=np.uint8)
    cv2.rectangle(trunc_bgr, (0, 105), (500, 195), (235, 235, 235), -1)
    trunc_path = tmp_path / "truncated.png"
    trunc_path.write_bytes(_encode_png(trunc_bgr))
    _, _, trunc_metrics = preprocess_and_measure(trunc_path, thresholds=thresholds)
    trunc_qa = assess_image_quality(trunc_metrics, thresholds=thresholds)
    assert "POSSIBLE_OBSTRUCTION_OR_TRUNCATION" in trunc_qa["quality_flags"]


def test_pad_detector_missing_weights_and_pad_extraction_helpers(tmp_path: Path) -> None:
    strip_bgr = _make_clear_strip_bgr()

    # Missing model path never fabricates detections
    detector = YoloPadDetector(model_path=tmp_path / "does_not_exist.pt")
    result = detector.detect(strip_bgr, sample_id="NT-TEST-01", image_id="IMG-TEST-01")
    assert result["detection_status"] == "model_not_configured"
    assert result["detected_pad_count"] == 0
    assert result["detections"] == []

    # Verify ordering & pad extraction on 7 simulated boxes (missing 3 pads scenario)
    unsorted_boxes = [
        {"bbox": [400, 122, 440, 178], "class_id": 0, "class_label": "pad", "confidence": 0.91},
        {"bbox": [116, 122, 156, 178], "class_id": 0, "class_label": "pad", "confidence": 0.95},
        {"bbox": [232, 122, 272, 178], "class_id": 0, "class_label": "pad", "confidence": 0.88},
    ]
    ordered = _sort_detections_along_strip(unsorted_boxes)
    assert [d["pad_index"] for d in ordered] == [1, 2, 3]
    assert ordered[0]["bbox"][0] == 116

    annotated = draw_detections_on_copy(strip_bgr, ordered)
    assert annotated.shape == strip_bgr.shape
    assert not np.array_equal(annotated, strip_bgr)

    crops = extract_detected_pads(strip_bgr, ordered, output_dir=tmp_path / "pads", relative_to=tmp_path)
    assert len(crops) == 3
    for crop in crops:
        assert (tmp_path / crop["crop_path"]).exists()
        assert crop["crop_width"] == 40
        assert crop["crop_height"] == 56


def test_vision_api_error_cases(vision_env) -> None:
    client, _tmp, _sf = vision_env
    assert client.post("/api/vision/analyze/IMG-MISSING").status_code == 404
    assert client.get("/api/vision/results/IMG-MISSING").status_code == 404
    assert client.get("/api/vision/artifacts/IMG-MISSING/annotated.png").status_code == 404


def test_eleven_pad_orientation_and_nms_deduplication() -> None:
    from ml.detection.pad_detector import _deduplicate_overlapping_boxes

    # Create synthetic vertical strip: bright white COMP tip at top (reversed), dark olive SG handle at bottom
    img = np.full((600, 200, 3), (80, 80, 80), dtype=np.uint8)
    boxes = []
    for i in range(11):
        y1 = 30 + i * 48
        y2 = y1 + 36
        # Top pad (i=0) is white COMP; bottom pad (i=10) is dark olive SG
        color = (242, 242, 242) if i == 0 else (40, 95, 75) if i == 10 else (120, 175, 195)
        cv2.rectangle(img, (80, y1), (120, y2), color, -1)
        boxes.append({"bbox": [80, y1, 120, y2], "class_id": 0, "class_label": "reagent_pad", "confidence": 0.85})

    # Add a duplicate overlapping box on pad 0
    boxes.append({"bbox": [82, 32, 118, 64], "class_id": 0, "class_label": "reagent_pad", "confidence": 0.42})

    deduped = _deduplicate_overlapping_boxes(boxes, iou_threshold=0.45)
    assert len(deduped) == 11

    ordered = _sort_detections_along_strip(deduped, image_bgr=img)
    assert [d["pad_index"] for d in ordered] == list(range(1, 12))
    # Should have flipped so SG (bottom, y~510) is pad 1 and COMP (top, y=30) is pad 11
    assert ordered[0]["bbox"][1] == 510
    assert ordered[0]["pad_role"] == "reagent"
    assert ordered[10]["bbox"][1] == 30
    assert ordered[10]["pad_role"] == "compensation"
