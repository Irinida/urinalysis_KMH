"""Secure offline image storage, validation, and EXIF metadata extraction service.

Design guarantees:
- Original uploaded bytes are persisted verbatim without re-encoding or modification.
- Files are stored strictly under data/uploads/{sample_id}/ with generated safe filenames
  containing no original filenames or patient identifiers.
- Path traversal is blocked via strict regex validation + resolved path containment checks.
- Existing files are never silently overwritten (exclusive 'xb' creation mode).
- Missing or malformed EXIF metadata is tolerated gracefully.
"""

import hashlib
import io
import logging
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

from PIL import ExifTags, Image, UnidentifiedImageError

from app.core.config import PROJECT_ROOT, get_settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)

SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$")

ALLOWED_FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
}

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "application/octet-stream",  # Some browsers/cameras send generic type; Pillow header check still enforces format
}

EXIF_TAG_NAMES = {v: k for k, v in ExifTags.TAGS.items()}


def _clean_exif_str(value: object) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8", errors="ignore")
        except Exception:
            return None
    cleaned = str(value).strip().strip("\x00")
    return cleaned if cleaned else None


def _parse_exif_datetime(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(raw[:19], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _parse_client_timestamp(raw: Optional[str]) -> Optional[datetime]:
    if not raw or not raw.strip():
        return None
    cleaned = raw.strip()
    try:
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        parsed = datetime.fromisoformat(cleaned)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def validate_safe_sample_id(sample_id: str) -> str:
    """Reject any path traversal or unsafe characters in sample_id."""
    if not sample_id or ".." in sample_id or "/" in sample_id or "\\" in sample_id:
        raise AppError("Invalid sample identifier.", status_code=400, code="INVALID_SAMPLE_ID")
    cleaned = sample_id.strip().upper()
    if not SAFE_ID_PATTERN.match(cleaned):
        raise AppError("Invalid sample identifier format.", status_code=400, code="INVALID_SAMPLE_ID")
    return cleaned


def resolve_within_upload_root(relative_or_abs_path: str | Path) -> Path:
    """Resolve a path and strictly guarantee it stays inside the configured upload root."""
    upload_root = get_settings().resolved_upload_dir.resolve()
    candidate = Path(relative_or_abs_path)
    if not candidate.is_absolute():
        resolved = (PROJECT_ROOT / candidate).resolve()
    else:
        resolved = candidate.resolve()

    if not resolved.is_relative_to(upload_root):
        raise AppError(
            "Access outside the configured upload directory is forbidden.",
            status_code=400,
            code="INVALID_PATH",
        )
    return resolved


def validate_and_extract_metadata(
    file_bytes: bytes,
    original_filename: Optional[str],
    declared_content_type: Optional[str],
    client_capture_timestamp: Optional[str] = None,
    client_device_info: Optional[str] = None,
    capture_source: Optional[str] = None,
) -> Tuple[dict, datetime, str, str]:
    """Validate raw image bytes and extract metadata without altering the original file.

    Returns: (metadata_dict, capture_timestamp, extension, mime_type)
    """
    settings = get_settings()
    max_bytes = settings.max_image_size_mb * 1024 * 1024

    if not file_bytes:
        raise AppError("Uploaded image file is empty.", status_code=400, code="EMPTY_FILE")

    if len(file_bytes) > max_bytes:
        raise AppError(
            f"Image exceeds maximum allowed size of {settings.max_image_size_mb} MB.",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    # Reject disallowed filename extensions upfront if provided
    if original_filename:
        ext = Path(original_filename).suffix.lower()
        if ext and ext not in ALLOWED_EXTENSIONS:
            raise AppError(
                f"Unsupported file type '{ext}'. Allowed formats: JPEG, PNG, WebP.",
                status_code=415,
                code="UNSUPPORTED_MEDIA_TYPE",
            )

    if declared_content_type:
        ct_base = declared_content_type.split(";")[0].strip().lower()
        if ct_base and ct_base not in ALLOWED_CONTENT_TYPES:
            raise AppError(
                f"Unsupported content type '{ct_base}'. Allowed formats: image/jpeg, image/png, image/webp.",
                status_code=415,
                code="UNSUPPORTED_MEDIA_TYPE",
            )

    # Deep verification using Pillow: verify() must be called directly after open() on PNGs,
    # then reopen to safely read dimensions and EXIF without mutating original bytes.
    try:
        with Image.open(io.BytesIO(file_bytes)) as img_check:
            img_format = (img_check.format or "").upper()
            if img_format not in ALLOWED_FORMATS:
                raise AppError(
                    f"Unsupported image format '{img_format or 'unknown'}'. Allowed: JPEG, PNG, WebP.",
                    status_code=415,
                    code="UNSUPPORTED_MEDIA_TYPE",
                )
            img_check.verify()

        with Image.open(io.BytesIO(file_bytes)) as img:
            width, height = img.size
            exif_make: Optional[str] = None
            exif_model: Optional[str] = None
            exif_datetime_raw: Optional[str] = None
            exif_available = False

            try:
                exif = img.getexif()
                if exif and len(exif) > 0:
                    exif_available = True
                    make_tag = EXIF_TAG_NAMES.get("Make")
                    model_tag = EXIF_TAG_NAMES.get("Model")
                    dt_orig_tag = EXIF_TAG_NAMES.get("DateTimeOriginal")
                    dt_tag = EXIF_TAG_NAMES.get("DateTime")

                    exif_make = _clean_exif_str(exif.get(make_tag)) if make_tag else None
                    exif_model = _clean_exif_str(exif.get(model_tag)) if model_tag else None
                    raw_dt = (exif.get(dt_orig_tag) if dt_orig_tag else None) or (
                        exif.get(dt_tag) if dt_tag else None
                    )
                    exif_datetime_raw = _clean_exif_str(raw_dt)
            except Exception as exc:
                logger.debug("EXIF extraction skipped due to unreadable tags: %s", exc)
    except AppError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise AppError(
            "Uploaded file is not a valid or readable image.",
            status_code=400,
            code="INVALID_IMAGE",
        ) from exc

    if width <= 0 or height <= 0:
        raise AppError("Image has invalid dimensions.", status_code=400, code="INVALID_IMAGE")

    ext_out, mime_type = ALLOWED_FORMATS[img_format]
    sha256_digest = hashlib.sha256(file_bytes).hexdigest()

    camera_parts = [p for p in (exif_make, exif_model) if p]
    camera_info = " ".join(camera_parts) if camera_parts else _clean_exif_str(client_device_info)

    parsed_exif_dt = _parse_exif_datetime(exif_datetime_raw)
    parsed_client_dt = _parse_client_timestamp(client_capture_timestamp)
    if parsed_exif_dt is not None:
        capture_ts = parsed_exif_dt
        ts_source = "exif"
    elif parsed_client_dt is not None:
        capture_ts = parsed_client_dt
        ts_source = "client_capture"
    else:
        capture_ts = datetime.now(timezone.utc)
        ts_source = "upload_time"

    metadata = {
        "width": int(width),
        "height": int(height),
        "format": img_format,
        "mime_type": mime_type,
        "file_size_bytes": len(file_bytes),
        "sha256": sha256_digest,
        "exif_available": exif_available,
        "camera_make": exif_make,
        "camera_model": exif_model,
        "camera_info": camera_info[:200] if camera_info else None,
        "exif_datetime": exif_datetime_raw,
        "capture_timestamp_source": ts_source,
        "capture_source": _clean_exif_str(capture_source),
    }

    return metadata, capture_ts, ext_out, mime_type


def save_original_image_bytes(
    sample_id: str,
    capture_stage: str,
    extension: str,
    file_bytes: bytes,
) -> Tuple[str, Path]:
    """Save raw uploaded image bytes to data/uploads/{sample_id}/ without modification or overwrite.

    Returns: (relative_posix_path, absolute_path)
    """
    safe_sample_id = validate_safe_sample_id(sample_id)
    upload_root = get_settings().resolved_upload_dir.resolve()
    sample_dir = (upload_root / safe_sample_id).resolve()

    if not sample_dir.is_relative_to(upload_root):
        raise AppError("Invalid storage destination.", status_code=400, code="INVALID_PATH")

    sample_dir.mkdir(parents=True, exist_ok=True)
    ts_token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for _ in range(10):
        unique_hex = secrets.token_hex(4).upper()
        filename = f"{safe_sample_id}_{capture_stage}_{ts_token}_{unique_hex}.{extension}"
        target_path = (sample_dir / filename).resolve()
        if not target_path.is_relative_to(sample_dir):
            raise AppError("Invalid target filename.", status_code=400, code="INVALID_PATH")
        try:
            with open(target_path, "xb") as fh:
                fh.write(file_bytes)
            try:
                rel_path = target_path.relative_to(PROJECT_ROOT).as_posix()
            except ValueError:
                rel_path = target_path.as_posix()
            return rel_path, target_path
        except FileExistsError:
            continue

    raise AppError(
        "Could not allocate a unique image filename without overwriting an existing file.",
        status_code=500,
        code="FILENAME_COLLISION",
    )


def remove_image_file_safely(image_path: str) -> bool:
    """Delete an image file strictly within the upload root; returns True if removed."""
    try:
        resolved = resolve_within_upload_root(image_path)
    except AppError:
        logger.warning("Refused to delete path outside upload root: %s", image_path)
        return False

    if resolved.exists() and resolved.is_file():
        resolved.unlink()
        return True
    return False
