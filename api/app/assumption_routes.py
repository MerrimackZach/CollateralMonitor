"""Assumption version endpoints: list, review, approve and reject (recalibration step 5b).

The dashboard's approval screen (step 6) will call these. Names are typed in, not verified:
the app has no sign-in yet.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import assumptions
from app.auth import CurrentUser, require_admin, visible_firm_names
from app.deps import SessionDep
from app.models import AssumptionVersion
from app.proposal_review import NAMES_NOTE, ProposalReview, review_version

router = APIRouter(prefix="/assumptions", tags=["assumptions"])


class VersionOut(BaseModel):
    id: int
    status: str
    description: str
    created_at: datetime
    based_on: int | None
    data_end: date | None
    k_timing: str | None
    k_recovery: str | None
    decided_by: str | None
    decided_at: datetime | None
    reason: str | None
    in_force: bool


class DecisionIn(BaseModel):
    decided_by: str = Field(description=NAMES_NOTE)
    reason: str = ""


def _out(version: AssumptionVersion, current_id: int) -> VersionOut:
    return VersionOut(
        id=version.id, status=version.status, description=version.description, created_at=version.created_at,
        based_on=version.based_on, data_end=version.data_end, k_timing=version.k_timing,
        k_recovery=version.k_recovery, decided_by=version.decided_by, decided_at=version.decided_at,
        reason=version.reason, in_force=version.id == current_id,
    )


def _errors(exc: Exception) -> HTTPException:
    """404 for a missing version, 409 for the wrong state, 422 for a missing name or reason."""
    if isinstance(exc, assumptions.VersionNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, assumptions.ReasonRequired):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=409, detail=str(exc))


@router.get("", response_model=list[VersionOut])
def list_versions(session: SessionDep):
    current = assumptions.in_force(session).id
    versions = session.scalars(select(AssumptionVersion).order_by(AssumptionVersion.id))
    return [_out(v, current) for v in versions]


@router.get("/{version_id}/review", response_model=ProposalReview)
def get_review(version_id: int, session: SessionDep, user: CurrentUser):
    try:
        version = assumptions.get_version(session, version_id)
        # Each firm's before-and-after, for the firms this user may see only
        return review_version(session, version, assumptions.in_force(session).id,
                              firm_names=visible_firm_names(session, user))
    except (LookupError, ValueError) as exc:
        raise _errors(exc) from None


@router.post("/{version_id}/approve", response_model=VersionOut, dependencies=[Depends(require_admin)])
def approve_version(version_id: int, decision: DecisionIn, session: SessionDep):
    try:
        version, _ = assumptions.approve(session, version_id, decision.decided_by, decision.reason)
    except (LookupError, ValueError) as exc:
        raise _errors(exc) from None
    session.commit()
    return _out(version, version.id)


@router.post("/{version_id}/reject", response_model=VersionOut, dependencies=[Depends(require_admin)])
def reject_version(version_id: int, decision: DecisionIn, session: SessionDep):
    try:
        version = assumptions.reject(session, version_id, decision.decided_by, decision.reason)
    except (LookupError, ValueError) as exc:
        raise _errors(exc) from None
    session.commit()
    return _out(version, assumptions.in_force(session).id)
