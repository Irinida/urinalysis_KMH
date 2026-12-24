"""Environment-backed application configuration for NALAM THEDI (RG-QAUS)."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> project root is three parents up from core/
PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = PROJECT_ROOT / "backend"


class Settings(BaseSettings):
    """Typed application settings loaded from backend/.env and environment variables."""

    app_name: str = "NALAM THEDI - RG-QAUS"
    app_env: str = "development"
    app_version: str = "0.1.0"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_v1_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./data/nalam_thedi.db"
    upload_dir: str = "./data/uploads"
    models_dir: str = "./data/models"
    exports_dir: str = "./data/exports"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    log_level: str = "INFO"
    max_image_size_mb: int = 15

    # Configurable uncalibrated IQA thresholds (require experimental calibration)
    iqa_min_width_px: int = 320
    iqa_min_height_px: int = 120
    iqa_blur_laplacian_min: float = 80.0
    iqa_brightness_min: float = 45.0
    iqa_brightness_max: float = 220.0
    iqa_dark_pixel_ratio_max: float = 0.65
    iqa_bright_pixel_ratio_max: float = 0.35
    iqa_glare_ratio_max: float = 0.08
    iqa_min_strip_area_ratio: float = 0.03
    iqa_max_alignment_skew_deg: float = 15.0
    yolo_model_filename: str = "best.pt"
    yolo_conf_threshold: float = 0.25
    yolo_iou_threshold: float = 0.45

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(PROJECT_ROOT / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def resolve_path(self, raw_path: str) -> Path:
        """Resolve relative paths against the project root so launch cwd does not matter."""
        candidate = Path(raw_path)
        if candidate.is_absolute():
            return candidate
        return (PROJECT_ROOT / candidate).resolve()

    @property
    def resolved_upload_dir(self) -> Path:
        return self.resolve_path(self.upload_dir)

    @property
    def resolved_models_dir(self) -> Path:
        return self.resolve_path(self.models_dir)

    @property
    def resolved_exports_dir(self) -> Path:
        return self.resolve_path(self.exports_dir)

    @property
    def resolved_database_url(self) -> str:
        """Ensure relative SQLite URLs resolve consistently to the project root."""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix) and not self.database_url.startswith("sqlite:///:memory:"):
            raw_db_path = self.database_url[len(prefix) :]
            db_path = self.resolve_path(raw_db_path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{db_path.as_posix()}"
        return self.database_url

    @property
    def database_display_path(self) -> str:
        """Return a safe relative display path for SQLite health reporting."""
        prefix = "sqlite:///"
        if self.database_url == "sqlite:///:memory:":
            return ":memory:"
        if self.database_url.startswith(prefix):
            raw_db_path = self.database_url[len(prefix) :]
            resolved = self.resolve_path(raw_db_path)
            try:
                return resolved.relative_to(PROJECT_ROOT).as_posix()
            except ValueError:
                return resolved.name
        return "configured-external-db"

    def ensure_data_directories(self) -> None:
        """Ensure local storage directories exist for offline-first operation."""
        self.resolved_upload_dir.mkdir(parents=True, exist_ok=True)
        self.resolved_models_dir.mkdir(parents=True, exist_ok=True)
        self.resolved_exports_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
