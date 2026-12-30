"""Assumption version endpoints: list, review, approve and reject (recalibration step 5b), plus proposing a
change by editing cells and withdrawing a proposal (docs/editable_assumptions.md).

Maker-checker: anyone signed in may propose a change; only an admin may approve or reject it. The proposer's account
is recorded; the decider still types a name, as before sign-in existed.
"""
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import assumptions, audit
from app.auth import ADMIN, CurrentUser, require_admin, visible_firm_names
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
    proposed_by: str | None
    in_force: bool


class CellOut(BaseModel):
    case_type: str
    stage: str
    probability: str  # text, so no rounding: "0.65"
    years: str
    measured_timing: bool  # timing measured from court data: years can't be typed in
    edit: dict | None = None  # for an edited proposal: what changed, {"probability": {"from", "to"}, ...}


class ChangeIn(BaseModel):
    case_type: str
    stage: str
    probability: Decimal | None = Field(None, description="New recovery chance, 0.01 to 0.99")
    years: Decimal | None = Field(None, description="New expected years to resolution, 0.1 to 15")


class EditIn(BaseModel):
    description: str = Field(description="Why this change is proposed")
    changes: list[ChangeIn] = Field(max_length=50)


class DecisionIn(BaseModel):
    decided_by: str = Field(description=NAMES_NOTE)
    reason: str = ""


def _out(version: AssumptionVersion, current_id: int) -> VersionOut:
    return VersionOut(
        id=version.id, status=version.status, description=version.description, created_at=version.created_at,
        based_on=version.based_on, data_end=version.data_end, k_timing=version.k_timing,
        k_recovery=version.k_recovery, decided_by=version.decided_by, decided_at=version.decided_at,
        reason=version.reason, proposed_by=version.proposed_by, in_force=version.id == current_id,
    )


def _errors(exc: Exception) -> HTTPException:
    """404 for a missing version, 409 for the wrong state, 422 for a missing name or reason."""
    if isinstance(exc, assumptions.VersionNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (assumptions.ReasonRequired, assumptions.InvalidEdit)):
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


@router.get("/{version_id}/cells", response_model=list[CellOut])
def get_cells(version_id: int, session: SessionDep):
    """Every cell of a version: the starting point for an edit, and what an edited proposal changed."""
    try:
        version = assumptions.get_version(session, version_id)
    except LookupError as exc:
        raise _errors(exc) from None
    return [CellOut(case_type=c["case_type"], stage=c["stage"], probability=c["probability"], years=c["years"],
                    measured_timing=c.get("curve") is not None, edit=c.get("edit"))
            for c in version.cells]


@router.post("/edits", response_model=VersionOut, status_code=201)
def propose_edit(body: EditIn, session: SessionDep, user: CurrentUser):
    """Propose a new version: the version in force with some cells typed in. It changes nothing until approved."""
    try:
        version = assumptions.propose_edit(session, [c.model_dump() for c in body.changes], body.description,
                                           user.email)
    except (LookupError, ValueError) as exc:
        raise _errors(exc) from None
    session.commit()
    audit.record(user.email, "propose assumptions", "done", user_id=user.id, detail=f"version {version.id}")
    return _out(version, assumptions.in_force(session).id)


@router.delete("/{version_id}", status_code=204)
def withdraw_version(version_id: int, session: SessionDep, user: CurrentUser):
    """Withdraw a proposal nobody has decided: the person who proposed it, or an admin."""
    try:
        version = assumptions.get_version(session, version_id)
        if user.role != ADMIN and version.proposed_by != user.email:
            raise HTTPException(status_code=403, detail="Only the person who proposed this, or an admin, can withdraw it")
        assumptions.withdraw(session, version_id)
    except (LookupError, ValueError) as exc:
        raise _errors(exc) from None
    session.commit()
    audit.record(user.email, "withdraw assumptions", "done", user_id=user.id, detail=f"version {version_id}")
    return Response(status_code=204)
