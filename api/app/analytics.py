"""Analytics endpoints: valuation, borrowing base with covenants, simulation."""
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.orm import Session

from app.deps import SessionDep, get_firm_or_404
from app.schemas import (
    BorrowingBaseOut,
    SimulationOut,
    TypeBorrowingOut,
    TypeValuationOut,
    ValuationOut,
)
from app.services import FacilityTerms, load_case_inputs, load_facility_terms
from engine.borrowing_base import compute_borrowing_base
from engine.covenants import check_covenants
from engine.simulation import build_sim_cases, simulate_portfolio
from engine.transition import LookupTransitionModel
from engine.valuation import DEFAULT_DISCOUNT_RATE, value_portfolio

router = APIRouter(prefix="/firms/{firm_id}", tags=["analytics"])

MODEL = LookupTransitionModel()
ZERO = Decimal("0")


def _facility_terms(session: Session, firm_name: str) -> FacilityTerms:
    try:
        return load_facility_terms(session, firm_name)
    except ValueError as exc:  # raised when the firm has no facility
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.get("/valuation", response_model=ValuationOut)
def get_valuation(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    cases = load_case_inputs(session, firm.name)
    result = value_portfolio(cases, MODEL)

    totals: dict[str, dict] = {}
    for case, val in zip(cases, result.case_valuations):
        t = totals.setdefault(
            case.case_type,
            {"count": 0, "projected": ZERO, "expected": ZERO, "pv": ZERO},
        )
        t["count"] += 1
        t["projected"] += case.projected_fee
        t["expected"] += val.expected_fee
        t["pv"] += val.present_value

    return ValuationOut(
        firm_id=firm.id,
        case_count=len(cases),
        discount_rate=DEFAULT_DISCOUNT_RATE,
        total_projected_fee=sum((c.projected_fee for c in cases), ZERO),
        total_expected_fee=result.total_expected_fee,
        total_present_value=result.total_present_value,
        by_type=[
            TypeValuationOut(
                case_type=case_type,
                case_count=t["count"],
                projected_fee=t["projected"],
                expected_fee=t["expected"],
                present_value=t["pv"],
            )
            for case_type, t in sorted(totals.items())
        ],
    )


@router.get("/borrowing-base", response_model=BorrowingBaseOut)
def get_borrowing_base(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    cases = load_case_inputs(session, firm.name)
    terms = _facility_terms(session, firm.name)

    valuation = value_portfolio(cases, MODEL)
    base = compute_borrowing_base(
        cases,
        valuation.case_valuations,
        advance_rates=terms.advance_rates,
        concentration_limits=terms.concentration_limits,
        commitment=terms.commitment,
        outstanding=terms.outstanding,
    )
    cov = check_covenants(
        base,
        outstanding=terms.outstanding,
        min_coverage_ratio=terms.min_coverage_ratio,
    )

    return BorrowingBaseOut(
        firm_id=firm.id,
        total_present_value=base.total_present_value,
        counted_value=base.counted_value,
        excluded_value=base.excluded_value,
        borrowing_base=base.borrowing_base,
        commitment=terms.commitment,
        outstanding=terms.outstanding,
        available_credit=base.available_credit,
        coverage_ratio=cov.coverage_ratio,
        min_coverage_ratio=cov.min_coverage_ratio,
        coverage_breached=cov.coverage_breached,
        borrowing_base_deficiency=cov.borrowing_base_deficiency,
        by_type=[
            TypeBorrowingOut(
                case_type=case_type,
                present_value=t.present_value,
                counted_value=t.counted_value,
                borrowing_base=t.borrowing_base,
            )
            for case_type, t in sorted(base.by_type.items())
        ],
    )


@router.get("/simulation", response_model=SimulationOut)
def run_simulation(
    firm_id: int,
    session: SessionDep,
    scenarios: int = Query(10_000, ge=100, le=200_000),
    seed: int = Query(42, ge=0),
    mass_tort_correlation: float = Query(0.0, ge=0.0, le=1.0),
    class_action_correlation: float = Query(0.0, ge=0.0, le=1.0),
    pi_correlation: float = Query(0.0, ge=0.0, le=1.0),
):
    firm = get_firm_or_404(session, firm_id)
    cases = load_case_inputs(session, firm.name)
    terms = _facility_terms(session, firm.name)

    correlations = {
        "mass_tort": mass_tort_correlation,
        "class_action": class_action_correlation,
        "pi": pi_correlation,
    }
    min_ratio = float(terms.min_coverage_ratio)
    result = simulate_portfolio(
        build_sim_cases(cases, MODEL),
        scenarios,
        seed,
        float(DEFAULT_DISCOUNT_RATE),
        float(terms.outstanding),
        correlations=correlations,
        min_coverage_ratio=min_ratio,
    )

    return SimulationOut(
        firm_id=firm.id,
        phase2_present_value=value_portfolio(cases, MODEL).total_present_value,
        n_scenarios=result.n_scenarios,
        seed=result.seed,
        correlations=correlations,
        mean=result.mean,
        p10=result.p10,
        p50=result.p50,
        p90=result.p90,
        outstanding_balance=result.outstanding_balance,
        shortfall_probability=result.shortfall_probability,
        min_coverage_ratio=min_ratio,
        covenant_line=result.covenant_line,
        covenant_breach_probability=result.covenant_breach_probability,
        bin_edges=list(result.bin_edges),
        bin_counts=list(result.bin_counts),
    )