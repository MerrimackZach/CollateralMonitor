"""POST /firms/{firm_id}/screen: what one prospective case would do to the loan (docs/screening.md).

Nothing is saved: the case is valued and added to the firm's cases in memory only.
"""
from dataclasses import dataclass
from decimal import Decimal

from fastapi import APIRouter, HTTPException

from app import assumptions
from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
from app.deps import SessionDep, get_firm_or_404
from app.services import load_case_inputs, load_facility_terms, prospective_case
from app.write_schemas import CaseCreate, Money
from engine.screening import CaseView, LoanFigures, ShareChange, screen_case

router = APIRouter(prefix="/firms/{firm_id}", tags=["screening"])

NOTE = ("Decision support, not a prediction and not legal advice. The figures apply this project's "
        "illustrative assumptions to the case as entered; nothing is saved.")


class ScreenRequest(CaseCreate):
    """A prospective case, plus what the lender would lend against it."""

    advance: Money = Decimal("0")  # added to the loan balance


@dataclass(frozen=True)
class ScreenReport:
    firm_id: int
    version: int  # the assumption version the values come from
    case: CaseView
    advance: Decimal
    before: LoanFigures
    after: LoanFigures
    added_counted_value: Decimal
    added_borrowing_base: Decimal
    shares: list[ShareChange]
    flags: list[str]
    n_scenarios: int
    note: str = NOTE


@router.post("/screen", response_model=ScreenReport)
def screen(firm_id: int, body: ScreenRequest, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    try:
        terms = load_facility_terms(session, firm.name)
    except ValueError as exc:  # no credit facility: no loan to screen against
        raise HTTPException(status_code=409, detail=str(exc)) from None
    version = assumptions.in_force(session)
    new = prospective_case(session, firm.name, **body.model_dump(exclude={"advance"}))
    r = screen_case(load_case_inputs(session, firm.name), new, assumptions.model_for(version), terms,
                    advance=body.advance, correlations=ALERT_CORRELATIONS, n_scenarios=ALERT_SCENARIOS,
                    seed=ALERT_SEED)
    return ScreenReport(firm_id=firm.id, version=version.id, case=r.case, advance=r.advance, before=r.before,
                        after=r.after, added_counted_value=r.added_counted_value,
                        added_borrowing_base=r.added_borrowing_base, shares=r.shares, flags=r.flags,
                        n_scenarios=ALERT_SCENARIOS)
