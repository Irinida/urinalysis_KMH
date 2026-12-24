"""Foundation ORM models for NALAM THEDI (RG-QAUS).

These tables establish the offline SQLite schema for future modules without
implementing AI inference or clinical prediction workflows yet.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Sample(Base):
    """Coded urine sample record."""

    __tablename__ = "samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    collection_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="registered", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )

    reagent_strips: Mapped[list["ReagentStrip"]] = relationship(
        "app.models.foundation.ReagentStrip", back_populates="sample", cascade="all, delete-orphan"
    )


class ReagentStrip(Base):
    """Metadata for a urine reagent strip associated with a coded sample."""

    __tablename__ = "reagent_strips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sample_id: Mapped[int] = mapped_column(ForeignKey("samples.id", ondelete="CASCADE"), nullable=False, index=True)
    manufacturer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    product_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    lot_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pad_count: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    unused_image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    reacted_image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)

    sample: Mapped["Sample"] = relationship("app.models.foundation.Sample", back_populates="reagent_strips")


class AuditLog(Base):
    """Append-only foundation audit trail for system and laboratory actions."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor: Mapped[str] = mapped_column(String(64), default="system", nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now, nullable=False)
