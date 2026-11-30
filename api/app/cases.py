"""Case endpoints: create, read, update and delete individual cases."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.deps import SessionDep, get_firm_or_404
from app.models import Case, Valuation
from app.schemas import CaseOut
from app.write_schemas import STAGE_ORDER, CaseCreate, CaseUpdate

router = APIRouter(prefix="/firms/{firm_id}/cases", tags=["cases"])


def get_case_or_404(session: Session, firm_id: int, case_id: int) -> Case:
    """Find a case, but only if it belongs to this firm."""
    case = session.get(Case, case_id)
    if case is None or case.firm_id != firm_id:
        raise HTTPException(
            status_code=404, detail=f"Case {case_id} not found for firm {firm_id}"
        )
    return case


@router.post("", response_model=CaseOut, status_code=201)
def create_case(firm_id: int, body: CaseCreate, session: SessionDep):
    get_firm_or_404(session, firm_id)
    case = Case(firm_id=firm_id, **body.model_dump())
    session.add(case)
    session.commit()
    session.refresh(case)
    return case


@router.get("/{case_id}", response_model=CaseOut)
def get_case(firm_id: int, case_id: int, session: SessionDep):
    get_firm_or_404(session, firm_id)
    return get_case_or_404(session, firm_id, case_id)


@router.patch("/{case_id}", response_model=CaseOut)
def update_case(firm_id: int, case_id: int, body: CaseUpdate, session: SessionDep):
    get_firm_or_404(session, firm_id)
    case = get_case_or_404(session, firm_id, case_id)

    changes = body.model_dump(exclude_unset=True)
    new_stage = changes.get("stage")
    current_rank = STAGE_ORDER.get(case.stage)
    if new_stage and current_rank is not None and STAGE_ORDER[new_stage] < current_rank:
        raise HTTPException(
            status_code=409,
            detail=f"A case cannot move backward from {case.stage!r} to {new_stage!r}",
        )

    for field, value in changes.items():
        setattr(case, field, value)
    session.commit()
    session.refresh(case)
    return case


@router.delete("/{case_id}", status_code=204)
def delete_case(firm_id: int, case_id: int, session: SessionDep):
    get_firm_or_404(session, firm_id)
    case = get_case_or_404(session, firm_id, case_id)
    # Saved valuations point at the case, so they go first.
    session.execute(delete(Valuation).where(Valuation.case_id == case.id))
    session.delete(case)
    session.commit()