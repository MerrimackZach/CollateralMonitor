"""GET /firms/{firm_id}/stress-tests: the scenarios in docs/stress_tests.md for one firm."""
from dataclasses import dataclass
from decimal import Decimal

from fastapi import APIRouter, HTTPException

from app import assumptions
from app.deps import SessionDep, get_firm_or_404
from app.services import load_case_inputs, load_facility_terms
from engine.stress import StressResult, run_stress_tests
from engine.valuation import value_portfolio

router = APIRouter(prefix="/firms/{firm_id}", tags=["stress tests"])

NOTE = ("Each scenario is one known outcome, so covenant status here leaves out the simulated breach chance. "
        "\"Breach\" is usually a borrowing base deficiency: the loan is above the borrowing base.")


@dataclass(frozen=True)
class StressReport:
    firm_id: int
    version: int  # the assumption version the values come from
    outstanding: Decimal
    today: StressResult
    scenarios: list[StressResult]
    note: str = NOTE


@router.get("/stress-tests", response_model=StressReport)
def get_stress_tests(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    try:
        terms = load_facility_terms(session, firm.name)
    except ValueError as exc:  # no credit facility: no loan to stress
        raise HTTPException(status_code=409, detail=str(exc)) from None
    version = assumptions.in_force(session)
    model = assumptions.model_for(version)
    cases = load_case_inputs(session, firm.name)
    valuations = value_portfolio(cases, model).case_valuations
    today, results = run_stress_tests(cases, valuations, terms, model)
    return StressReport(firm_id=firm.id, version=version.id, outstanding=terms.outstanding,
                        today=today, scenarios=results)
