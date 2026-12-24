"""Automated tests for Urine Strip Image Acquisition & Storage APIs."""

import hashlib
import io
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.connection import Base, get_db
from app.main import app


def _make_png_bytes(color=(120, 180, 160), size=(320, 120)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_with_exif_bytes(color=(210, 190, 90), size=(400, 150)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    exif = img.getexif()
    exif[271] = "RocheLabCam"          # Make
    exif[272] = "QAUS-Station-01"      # Model
    exif[36867] = "2026:12:22 10:15:30"  # DateTimeOriginal
    img.save(buf, format="JPEG", exif=exif.tobytes(), quality=92)
    return buf.getvalue()


def _future_date(days: int = 120) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate both SQLite DB and uploads directory for image tests."""
    db_path = tmp_path / "test_images.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(upload_dir))
    monkeypatch.setattr(settings, "max_image_size_mb", 1)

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
        yield client, upload_dir
    app.dependency_overrides.clear()
    engine.dispose()


def _create_sample(client: TestClient, sample_id: str) -> tuple[str, str]:
    resp = client.post(
        "/api/samples",
        json={
            "sample_id": sample_id,
            "strip": {
                "brand": "Roche",
                "strip_variant": "Combur 10 Test M",
                "lot_number": "LOT-IMG-01",
                "expiry_date": _future_date(),
            },
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["sample_id"], data["strips"][0]["strip_id"]


def test_upload_baseline_and_reacted_images_preserve_original_bytes(isolated_env) -> None:
    client, upload_dir = isolated_env
    sample_id, strip_id = _create_sample(client, "NT-IMG-BASE-01")

    # 1. Baseline PNG without EXIF (and verify patient name in original filename is NOT kept!)
    baseline_bytes = _make_png_bytes(color=(100, 160, 140), size=(320, 120))
    baseline_sha = hashlib.sha256(baseline_bytes).hexdigest()

    base_resp = client.post(
        "/api/images/upload",
        data={
            "sample_id": sample_id,
            "strip_id": strip_id,
            "capture_stage": "baseline",
            "capture_source": "upload",
        },
        files={"file": ("JohnDoe_private_strip.png", baseline_bytes, "image/png")},
    )
    assert base_resp.status_code == 201
    base_data = base_resp.json()

    assert base_data["sample_id"] == sample_id
    assert base_data["strip_id"] == strip_id
    assert base_data["capture_stage"] == "baseline"
    assert base_data["image_status"] == "uploaded"
    assert base_data["metadata"]["width"] == 320
    assert base_data["metadata"]["height"] == 120
    assert base_data["metadata"]["format"] == "PNG"
    assert base_data["metadata"]["exif_available"] is False
    assert base_data["metadata"]["sha256"] == baseline_sha
    assert "johndoe" not in base_data["image_path"].lower()
    assert "private" not in base_data["image_path"].lower()

    # Check sample status moved to baseline_captured
    assert client.get(f"/api/samples/{sample_id}").json()["sample_status"] == "baseline_captured"

    # 2. Reacted JPEG WITH EXIF metadata
    reacted_bytes = _make_jpeg_with_exif_bytes(color=(220, 170, 50), size=(400, 150))
    reacted_sha = hashlib.sha256(reacted_bytes).hexdigest()

    react_resp = client.post(
        "/api/images/upload",
        data={
            "sample_id": sample_id,
            "strip_id": strip_id,
            "capture_stage": "reacted",
            "capture_source": "camera",
        },
        files={"file": ("reacted_scan.jpg", reacted_bytes, "image/jpeg")},
    )
    assert react_resp.status_code == 201
    react_data = react_resp.json()

    assert react_data["capture_stage"] == "reacted"
    assert react_data["metadata"]["format"] == "JPEG"
    assert react_data["metadata"]["width"] == 400
    assert react_data["metadata"]["height"] == 150
    assert react_data["metadata"]["exif_available"] is True
    assert react_data["metadata"]["camera_make"] == "RocheLabCam"
    assert react_data["metadata"]["camera_model"] == "QAUS-Station-01"
    assert react_data["metadata"]["capture_timestamp_source"] == "exif"
    assert react_data["metadata"]["sha256"] == reacted_sha

    # Check sample status advanced to reacted_captured
    assert client.get(f"/api/samples/{sample_id}").json()["sample_status"] == "reacted_captured"

    # 3. Verify original bytes served verbatim from /file endpoint
    raw_base_resp = client.get(f"/api/images/{base_data['image_id']}/file")
    assert raw_base_resp.status_code == 200
    assert raw_base_resp.headers["x-content-type-options"] == "nosniff"
    assert raw_base_resp.content == baseline_bytes

    raw_react_resp = client.get(f"/api/images/{react_data['image_id']}/file")
    assert raw_react_resp.status_code == 200
    assert raw_react_resp.content == reacted_bytes

    # 4. Upload second baseline image — verify multiple per stage allowed & NO overwrite & NO downgrade
    baseline_bytes_2 = _make_png_bytes(color=(110, 165, 145), size=(300, 100))
    base_resp_2 = client.post(
        "/api/images/upload",
        data={
            "sample_id": sample_id,
            "strip_id": strip_id,
            "capture_stage": "baseline",
        },
        files={"file": ("second_baseline.png", baseline_bytes_2, "image/png")},
    )
    assert base_resp_2.status_code == 201
    assert base_resp_2.json()["image_path"] != base_data["image_path"]
    assert client.get(f"/api/samples/{sample_id}").json()["sample_status"] == "reacted_captured"

    # 5. List images for sample & stage filter
    list_all = client.get(f"/api/images/sample/{sample_id}")
    assert list_all.status_code == 200
    assert list_all.json()["total"] == 3
    assert list_all.json()["baseline_count"] == 2
    assert list_all.json()["reacted_count"] == 1

    list_reacted = client.get(f"/api/images/sample/{sample_id}", params={"capture_stage": "reacted"})
    assert list_reacted.status_code == 200
    assert list_reacted.json()["total"] == 1

    # 6. Confirm files exist under uploads/{sample_id}/
    sample_dir = upload_dir / sample_id
    assert sample_dir.exists()
    assert len(list(sample_dir.iterdir())) == 3

    # 7. Delete one image and verify DB & disk cleanup
    del_resp = client.delete(f"/api/images/{base_data['image_id']}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert del_resp.json()["file_removed"] is True
    assert client.get(f"/api/images/{base_data['image_id']}").status_code == 404
    assert len(list(sample_dir.iterdir())) == 2


def test_upload_validation_and_security_rejections(isolated_env) -> None:
    client, _upload_dir = isolated_env
    s1, strip1 = _create_sample(client, "NT-SEC-001")
    _s2, strip2 = _create_sample(client, "NT-SEC-002")

    valid_png = _make_png_bytes()

    # Path traversal sample_id rejected
    traversal_resp = client.post(
        "/api/images/upload",
        data={"sample_id": "../escape", "strip_id": strip1, "capture_stage": "baseline"},
        files={"file": ("ok.png", valid_png, "image/png")},
    )
    assert traversal_resp.status_code == 400

    # Unsupported extension rejected
    txt_resp = client.post(
        "/api/images/upload",
        data={"sample_id": s1, "strip_id": strip1, "capture_stage": "baseline"},
        files={"file": ("notes.txt", b"not an image", "text/plain")},
    )
    assert txt_resp.status_code == 415

    # Disguised non-image bytes with .jpg extension rejected
    spoof_resp = client.post(
        "/api/images/upload",
        data={"sample_id": s1, "strip_id": strip1, "capture_stage": "baseline"},
        files={"file": ("fake.jpg", b"<html><script>alert(1)</script></html>", "image/jpeg")},
    )
    assert spoof_resp.status_code == 400

    # Empty file rejected
    empty_resp = client.post(
        "/api/images/upload",
        data={"sample_id": s1, "strip_id": strip1, "capture_stage": "baseline"},
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert empty_resp.status_code == 400

    # Oversized file rejected (max set to 1 MB in fixture)
    oversized_bytes = b"\x89PNG\r\n\x1a\n" + (b"0" * (1024 * 1024 + 50))
    big_resp = client.post(
        "/api/images/upload",
        data={"sample_id": s1, "strip_id": strip1, "capture_stage": "baseline"},
        files={"file": ("huge.png", oversized_bytes, "image/png")},
    )
    assert big_resp.status_code == 413

    # Invalid capture_stage rejected
    stage_resp = client.post(
        "/api/images/upload",
        data={"sample_id": s1, "strip_id": strip1, "capture_stage": "unknown"},
        files={"file": ("ok.png", valid_png, "image/png")},
    )
    assert stage_resp.status_code == 422

    # Strip belonging to another sample rejected
    mismatch_resp = client.post(
        "/api/images/upload",
        data={"sample_id": s1, "strip_id": strip2, "capture_stage": "baseline"},
        files={"file": ("ok.png", valid_png, "image/png")},
    )
    assert mismatch_resp.status_code == 400

    # Missing sample rejected
    missing_resp = client.post(
        "/api/images/upload",
        data={"sample_id": "NT-NOPE-999", "strip_id": strip1, "capture_stage": "baseline"},
        files={"file": ("ok.png", valid_png, "image/png")},
    )
    assert missing_resp.status_code == 404
