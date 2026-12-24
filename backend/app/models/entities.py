"""Domain ORM models for NALAM THEDI (RG-QAUS) urinalysis research database.

Tables defined here:
- sample
- strip_record
- image_record
- parameter_result
- analyser_result
- validation_record
- quality_event
- model_version

All foreign keys cascade cleanly so relational integrity is enforced in SQLite.
"""

from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


SAMPLE_STATUSES = (
    "registered",
    "baseline_captured",
    "reacted_captured",
    "analyzed",
    "flagged",
    "reviewed",
    "archived",
)

CAPTURE_STAGES = ("baseline", "reacted")


class Sample(Base):
    """Coded, de-identified urine sample record."""

    __tablename__ = "sample"
    __table_args__ = (
        CheckConstraint(
            "sample_status IN ('registered', 'baseline_captured', 'reacted_captured', "
            "'analyzed', 'flagged', 'reviewed', 'archived')",
            name="ck_sample_status",
        ),
    )

    sample_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)
    sample_status: Mapped[str] = mapped_column(String(32), default="registered", nullable=False, index=True)
    research_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    strips: Mapped[list["StripRecord"]] = relationship(
        "StripRecord",
        back_populates="sample",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    analyser_results: Mapped[list["AnalyserResult"]] = relationship(
        "AnalyserResult",
        back_populates="sample",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    validation_records: Mapped[list["ValidationRecord"]] = relationship(
        "ValidationRecord",
        back_populates="sample",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    quality_events: Mapped[list["QualityEvent"]] = relationship(
        "QualityEvent",
        back_populates="sample",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class StripRecord(Base):
    """Reagent strip metadata linked to exactly one coded sample."""

    __tablename__ = "strip_record"
    __table_args__ = (
        UniqueConstraint(
            "sample_id",
            "brand",
            "strip_variant",
            "lot_number",
            "expiry_date",
            name="uq_strip_sample_metadata",
        ),
    )

    strip_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    sample_id: Mapped[str] = mapped_column(
        ForeignKey("sample.sample_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brand: Mapped[str] = mapped_column(String(80), default="Roche", nullable=False)
    strip_variant: Mapped[str] = mapped_column(String(120), nullable=False)
    lot_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)

    sample: Mapped["Sample"] = relationship("app.models.entities.Sample", back_populates="strips")
    images: Mapped[list["ImageRecord"]] = relationship(
        "ImageRecord",
        back_populates="strip",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    parameter_results: Mapped[list["ParameterResult"]] = relationship(
        "ParameterResult",
        back_populates="strip",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ImageRecord(Base):
    """Baseline or reacted urine strip image linked to one strip record."""

    __tablename__ = "image_record"
    __table_args__ = (
        CheckConstraint("capture_stage IN ('baseline', 'reacted')", name="ck_image_capture_stage"),
        UniqueConstraint("strip_id", "capture_stage", "image_path", name="uq_image_strip_stage_path"),
    )

    image_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    strip_id: Mapped[str] = mapped_column(
        ForeignKey("strip_record.strip_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    capture_stage: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    capture_timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    image_metadata: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)

    strip: Mapped["StripRecord"] = relationship("StripRecord", back_populates="images")


class ParameterResult(Base):
    """Single urinalysis parameter output linked to a strip record."""

    __tablename__ = "parameter_result"
    __table_args__ = (
        UniqueConstraint(
            "strip_id",
            "parameter_name",
            "model_version",
            name="uq_parameter_strip_name_model",
        ),
    )

    result_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    strip_id: Mapped[str] = mapped_column(
        ForeignKey("strip_record.strip_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parameter_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    predicted_value: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    prediction_status: Mapped[str] = mapped_column(String(32), default="not_available", nullable=False)
    model_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    strip: Mapped["StripRecord"] = relationship("StripRecord", back_populates="parameter_results")


class AnalyserResult(Base):
    """Matched automated urinalysis analyser reference result linked to a sample."""

    __tablename__ = "analyser_result"

    reference_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    sample_id: Mapped[str] = mapped_column(
        ForeignKey("sample.sample_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    analyser_model: Mapped[str] = mapped_column(String(120), nullable=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)
    result_data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)

    sample: Mapped["Sample"] = relationship("app.models.entities.Sample", back_populates="analyser_results")


class ValidationRecord(Base):
    """Comparison record between AI prediction and matched analyser measurement."""

    __tablename__ = "validation_record"

    validation_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    sample_id: Mapped[str] = mapped_column(
        ForeignKey("sample.sample_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parameter_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    ai_value: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    analyser_value: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    agreement_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    comparison_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    sample: Mapped["Sample"] = relationship("app.models.entities.Sample", back_populates="validation_records")


class QualityEvent(Base):
    """Quality control, capture warning, or review flag linked to a sample."""

    __tablename__ = "quality_event"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    sample_id: Mapped[str] = mapped_column(
        ForeignKey("sample.sample_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)

    sample: Mapped["Sample"] = relationship("app.models.entities.Sample", back_populates="quality_events")


class ModelVersion(Base):
    """Registry of real trained model artifacts (no mock models permitted)."""

    __tablename__ = "model_version"
    __table_args__ = (
        UniqueConstraint("model_name", "version", name="uq_model_name_version"),
    )

    model_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    model_path: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)
