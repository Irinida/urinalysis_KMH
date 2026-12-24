"""Response schemas for health checks and system foundation overview."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str


class DatabaseHealthResponse(BaseModel):
    status: str
    connected: bool
    engine: str
    database_path: str
    tables: List[str]
    table_count: int
    timestamp: datetime
    error: Optional[str] = None


class DirectoryStatus(BaseModel):
    name: str
    path: str
    exists: bool
    writable: bool


class ModelArtifactStatus(BaseModel):
    models_directory: str
    artifact_count: int
    artifacts: List[str]
    model_loaded: bool
    message: str


class PackageStatus(BaseModel):
    name: str
    purpose: str
    installed: bool
    version: Optional[str] = None


class DetailedHealthResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    offline_mode: bool
    timestamp: datetime
    database: DatabaseHealthResponse
    directories: List[DirectoryStatus]
    ml_models: ModelArtifactStatus


class SystemCounts(BaseModel):
    registered_samples: int
    reagent_strips: int
    audit_events: int
    model_artifacts: int
    samples_with_images: int = 0
    completed_image_analyses: int = 0
    pending_analyser_comparisons: int = 0
    manual_review_required: int = 0
    invalid_image_records: int = 0


class AuditEntrySummary(BaseModel):
    id: int
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    actor: str
    details: Optional[str] = None
    created_at: datetime


class SystemOverviewResponse(BaseModel):
    service: str
    version: str
    environment: str
    phase: str
    disclaimer: str
    timestamp: datetime
    database: DatabaseHealthResponse
    counts: SystemCounts
    directories: List[DirectoryStatus]
    ml_models: ModelArtifactStatus
    ml_stack: List[PackageStatus]
    recent_audit_events: List[AuditEntrySummary]
