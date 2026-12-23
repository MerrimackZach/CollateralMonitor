"""GET /firms/{firm_id}/sensitivity: one-at-a-time sensitivity (docs/stress_tests.md, "Sensitivity")."""
from dataclasses import dataclass
from decimal import Decimal

from fastapi import APIRouter, HTTPException

from app import assumptions
from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
from app.deps import SessionDep, get_firm_or_404
from app.services import load_case_inputs, load_facility_terms
from engine.sensitivity import Figures, Swing, run_sensitivity

router = APIRouter(prefix="/firms/{firm_id}", tags=["stress tests"])

NOTE = ("Each input moves one notch worse and one notch better, with everything else at today's value. "
        "The notches are fixed sizes, not equally likely errors.")


@dataclass(frozen=True)
class SensitivityReport:
    firm_id: int
    version: int  # the assumption version the values come from
    outstanding: Decimal
    today: Figures
    swings: list[Swing]  # widest borrowing-base swing first
    note: str = NOTE


@router.get("/sensitivity", response_model=SensitivityReport)
def get_sensitivity(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    try:
        terms = load_facility_terms(session, firm.name)
    except ValueError as exc:  # no credit facility: nothing to test
        raise HTTPException(status_code=409, detail=str(exc)) from None
    version = assumptions.in_force(session)
    today, swings = run_sensitivity(
        load_case_inputs(session, firm.name), assumptions.model_for(version), terms,
        correlations=ALERT_CORRELATIONS, n_scenarios=ALERT_SCENARIOS, seed=ALERT_SEED,
    )
    return SensitivityReport(firm_id=firm.id, version=version.id, outstanding=terms.outstanding,
                             today=today, swings=swings)
