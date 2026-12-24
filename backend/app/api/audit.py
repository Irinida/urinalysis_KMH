"""Append-only Audit History API (/api/audit).

No PUT, PATCH, or DELETE endpoints exist so audit entries remain strictly
append-only through the application interface.
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database.connection import get_db
from app.models.entities import Sample
from app.models.foundation import AuditLog
from app.services.image_storage_service import validate_safe_sample_id

router = APIRouter(prefix="/audit", tags=["Audit History (Append-Only)"])


class AuditLogItem(BaseModel):
    id: int
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    actor: str
    details: Optional[str] = None
    created_at: datetime


class AuditListResponse(BaseModel):
    total: int
    items: List[AuditLogItem]
    available_actions: List[str]
    append_only: bool = True


class ManualReviewRequest(BaseModel):
    sample_id: str = Field(..., min_length=3, max_length=64)
    reviewer: str = Field(..., min_length=2, max_length=64)
    outcome: str = Field(..., min_length=2, max_length=64)
    notes: str = Field(..., min_length=2, max_length=1000)


@router.get(
    "",
    response_model=AuditListResponse,
    summary="List chronological append-only audit log entries",
)
def list_audit_logs(
    action: Optional[str] = Query(default=None),
    sample_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AuditListResponse:
    filters = []
    if action and action.strip():
        filters.append(AuditLog.action == action.strip().upper())
    if sample_id and sample_id.strip():
        filters.append(AuditLog.entity_id.ilike(f"%{sample_id.strip()}%"))

    count_stmt = select(func.count()).select_from(AuditLog)
    data_stmt = (
        select(AuditLog)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    )
    for f in filters:
        count_stmt = count_stmt.where(f)
        data_stmt = data_stmt.where(f)

    total = db.scalar(count_stmt) or 0
    rows = db.scalars(data_stmt).all()
    actions = sorted(set(db.scalars(select(func.distinct(AuditLog.action))).all()))

    return AuditListResponse(
        total=total,
        items=[
            AuditLogItem(
                id=r.id,
                action=r.action,
                entity_type=r.entity_type,
                entity_id=r.entity_id,
                actor=r.actor,
                details=r.details,
                created_at=r.created_at,
            )
            for r in rows
        ],
        available_actions=actions,
        append_only=True,
    )


@router.post(
    "/manual-review",
    response_model=AuditLogItem,
    status_code=status.HTTP_201_CREATED,
    summary="Append a qualified manual review entry to the audit trail",
)
def record_manual_review(
    payload: ManualReviewRequest,
    db: Session = Depends(get_db),
) -> AuditLogItem:
    safe_sid = validate_safe_sample_id(payload.sample_id)
    if db.scalars(select(Sample.sample_id).where(Sample.sample_id == safe_sid)).first() is None:
        raise AppError(f"Sample '{payload.sample_id}' was not found.", status_code=404, code="SAMPLE_NOT_FOUND")

    entry = AuditLog(
        action="MANUAL_REVIEW_RECORDED",
        entity_type="sample",
        entity_id=safe_sid,
        actor=payload.reviewer.strip(),
        details=f"Manual review outcome='{payload.outcome.strip()}'. Notes: {payload.notes.strip()}",
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    return AuditLogItem(
        id=entry.id,
        action=entry.action,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        actor=entry.actor,
        details=entry.details,
        created_at=entry.created_at,
    )
