"""Case endpoints: create, read, update and delete individual cases, and explain one (the per-case view)."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
from app.assumptions import current_model
from app.deps import SessionDep, get_firm_or_404
from app.models import Case, Valuation
from app.schemas import CaseOut
from app.services import case_ids, load_case_inputs, load_facility_terms
from app.write_schemas import STAGE_ORDER, CaseCreate, CaseUpdate
from engine.case_explain import CaseExplanation, explain_case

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


@router.get("/{case_id}/explain", response_model=CaseExplanation)
def explain(firm_id: int, case_id: int, session: SessionDep):
    """Why this case is worth what it is, and how much the loan leans on it (the per-case view).

    "If lost" figures give the case a fee of zero in its own place, so every other case keeps its simulated
    futures. Firms without a loan get the value build-up only.
    """
    firm = get_firm_or_404(session, firm_id)
    get_case_or_404(session, firm_id, case_id)
    index = case_ids(session, firm.name).index(case_id)
    try:
        terms = load_facility_terms(session, firm.name)
    except ValueError:  # no credit facility: no loan to lean on the case
        terms = None
    return explain_case(load_case_inputs(session, firm.name), index, current_model(session), terms,
                        correlations=ALERT_CORRELATIONS, n_scenarios=ALERT_SCENARIOS, seed=ALERT_SEED)
