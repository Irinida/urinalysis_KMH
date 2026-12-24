"""REST API router for Quality-Gated Result Verification Engine (/api/decision)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.decision import DecisionResponse
from app.services import decision_service

router = APIRouter(prefix="/decision", tags=["Quality-Gated Verification"])


@router.post(
    "/evaluate/{sample_id}",
    response_model=DecisionResponse,
    summary="Evaluate quality-gated verification decision and calibration eligibility for a sample",
)
def evaluate_decision(
    sample_id: str,
    db: Session = Depends(get_db),
) -> DecisionResponse:
    return decision_service.evaluate_sample_decision(db, sample_id)


@router.get(
    "/{sample_id}",
    response_model=DecisionResponse,
    summary="Retrieve latest quality-gated verification decision for a sample",
)
def get_decision(sample_id: str) -> DecisionResponse:
    return decision_service.get_sample_decision(sample_id)
