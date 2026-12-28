"""Analytics endpoints: valuation, borrowing base with covenants, simulation."""
from dataclasses import asdict
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.orm import Session

from app.assumptions import current_model
from app.deps import SessionDep, get_firm_or_404
from app.schemas import (
    AlertSimulationOut,
    BorrowingBaseOut,
    CheckOut,
    CovenantStatusOut,
    CushionOut,
    OutcomeBandsOut,
    ProbabilityIntervalOut,
    RangesOut,
    SimulationOut,
    ThresholdsOut,
    TypeBorrowingOut,
    TypeValuationOut,
    ValuationOut,
)
from app.services import FacilityTerms, load_case_inputs, load_facility_terms
from engine.borrowing_base import BorrowingBaseResult, compute_borrowing_base
from engine.covenants import CovenantResult, check_covenants
from engine.inputs import CaseInput
from engine.monitoring import (
    WATCH_BREACH_PROBABILITY,
    WATCH_CUSHION_SHARE,
    covenant_status,
    outcome_bands,
)
from engine.scenario_caps import CapRules
from engine.simulation import Ranges, build_sim_cases, simulate_portfolio
from engine.transition import TransitionModel
from engine.uncertainty import estimate, wilson_interval
from engine.valuation import DEFAULT_DISCOUNT_RATE, value_portfolio

router = APIRouter(prefix="/firms/{firm_id}", tags=["analytics"])

ZERO = Decimal("0")

# The simulation behind the covenant alerts: the "moderate" setting the
# dashboard uses, with the same scenario count and seed as /simulation's defaults.
ALERT_CORRELATIONS = {"mass_tort": 0.3, "class_action": 0.2, "pi": 0.0}
ALERT_SCENARIOS = 10_000
ALERT_SEED = 42


def _facility_terms(session: Session, firm_name: str) -> FacilityTerms:
    try:
        return load_facility_terms(session, firm_name)
    except ValueError as exc:  # raised when the firm has no facility
        raise HTTPException(status_code=409, detail=str(exc)) from None


def _interval(
    probability: float, n_scenarios: int, applies: bool
) -> ProbabilityIntervalOut | None:
    """The 95% range around a simulated probability, or None when it does not apply."""
    if not applies:
        return None
    e = estimate(probability, n_scenarios)
    return ProbabilityIntervalOut(
        standard_error=e.standard_error, low=e.low, high=e.high
    )


def _cap_rules(terms: FacilityTerms) -> CapRules:
    """The facility's eligibility and concentration caps, for the simulation."""
    return CapRules.from_terms(terms.advance_rates, terms.concentration_limits)


def _base_and_covenants(
    cases: list[CaseInput], terms: FacilityTerms, model: TransitionModel
) -> tuple[BorrowingBaseResult, CovenantResult]:
    """Value the cases, then run the borrowing base and the covenant checks."""
    valuation = value_portfolio(cases, model)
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
    return base, cov


@router.get("/valuation", response_model=ValuationOut)
def get_valuation(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    cases = load_case_inputs(session, firm.name)
    result = value_portfolio(cases, current_model(session))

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
    base, cov = _base_and_covenants(cases, terms, current_model(session))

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


@router.get("/covenant-status", response_model=CovenantStatusOut)
def get_covenant_status(firm_id: int, session: SessionDep):
    firm = get_firm_or_404(session, firm_id)
    cases = load_case_inputs(session, firm.name)
    terms = _facility_terms(session, firm.name)
    model = current_model(session)  # the version in force, used for every figure below
    base, cov = _base_and_covenants(cases, terms, model)

    # Only simulate when there is a loan: with nothing outstanding there is no
    # covenant line to fall below.
    sim = None
    if terms.outstanding > ZERO:
        sim = simulate_portfolio(
            build_sim_cases(cases, model),
            ALERT_SCENARIOS,
            ALERT_SEED,
            float(DEFAULT_DISCOUNT_RATE),
            float(terms.outstanding),
            correlations=ALERT_CORRELATIONS,
            min_coverage_ratio=float(terms.min_coverage_ratio),
            cap_rules=_cap_rules(terms),
        )

    # Warn when the upper end of the exact figure's 95% range reaches the
    # threshold: a breach risk that high cannot be ruled out.
    range_high = None
    if sim:
        _, range_high = wilson_interval(sim.exact_breach_probability, sim.n_scenarios)

    status = covenant_status(
        counted_value=base.counted_value,
        outstanding=terms.outstanding,
        min_coverage_ratio=terms.min_coverage_ratio,
        coverage_breached=cov.coverage_breached,
        borrowing_base_deficiency=cov.borrowing_base_deficiency,
        breach_range_high=range_high,
    )

    return CovenantStatusOut(
        firm_id=firm.id,
        level=status.level,
        checks=[CheckOut(key=c.key, level=c.level) for c in status.checks],
        outstanding=terms.outstanding,
        counted_value=base.counted_value,
        coverage_ratio=cov.coverage_ratio,
        min_coverage_ratio=cov.min_coverage_ratio,
        borrowing_base=base.borrowing_base,
        available_credit=base.available_credit,
        borrowing_base_deficiency=cov.borrowing_base_deficiency,
        cushion=(
            CushionOut(
                covenant_line=status.cushion.covenant_line,
                amount=status.cushion.amount,
                share=float(status.cushion.share),
            )
            if status.cushion
            else None
        ),
        simulation=(
            AlertSimulationOut(
                n_scenarios=sim.n_scenarios,
                seed=sim.seed,
                correlations=ALERT_CORRELATIONS,
                breach_probability=sim.covenant_breach_probability,
                breach_interval=_interval(
                    sim.covenant_breach_probability,
                    sim.n_scenarios,
                    applies=sim.covenant_line > 0,
                ),
                exact_breach_probability=sim.exact_breach_probability,
                exact_breach_interval=_interval(
                    sim.exact_breach_probability,
                    sim.n_scenarios,
                    applies=sim.covenant_line > 0,
                ),
            )
            if sim
            else None
        ),
        thresholds=ThresholdsOut(
            watch_cushion_share=float(WATCH_CUSHION_SHARE),
            watch_breach_probability=WATCH_BREACH_PROBABILITY,
        ),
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
    ranges: bool = Query(False, description="Draw the table values too (docs/assumption_ranges_plan.md)"),
):
    firm = get_firm_or_404(session, firm_id)
    cases = load_case_inputs(session, firm.name)
    terms = _facility_terms(session, firm.name)
    model = current_model(session)

    correlations = {
        "mass_tort": mass_tort_correlation,
        "class_action": class_action_correlation,
        "pi": pi_correlation,
    }
    min_ratio = float(terms.min_coverage_ratio)
    result = simulate_portfolio(
        build_sim_cases(cases, model),
        scenarios,
        seed,
        float(DEFAULT_DISCOUNT_RATE),
        float(terms.outstanding),
        correlations=correlations,
        min_coverage_ratio=min_ratio,
        cap_rules=_cap_rules(terms),
        # "is True": called from Python without this argument, ranges is a Query object, which is truthy
        ranges=Ranges() if ranges is True else None,
    )

    # The outcome bar uses the exact figure: "below the covenant line" means
    # below it as the loan counts collateral, after the caps.
    bands = outcome_bands(
        result.shortfall_probability, result.exact_breach_probability
    )

    return SimulationOut(
        firm_id=firm.id,
        phase2_present_value=value_portfolio(cases, model).total_present_value,
        n_scenarios=result.n_scenarios,
        seed=result.seed,
        correlations=correlations,
        mean=result.mean,
        p10=result.p10,
        p50=result.p50,
        p90=result.p90,
        outstanding_balance=result.outstanding_balance,
        shortfall_probability=result.shortfall_probability,
        shortfall_interval=_interval(
            result.shortfall_probability,
            result.n_scenarios,
            applies=result.outstanding_balance > 0,
        ),
        min_coverage_ratio=min_ratio,
        covenant_line=result.covenant_line,
        covenant_breach_probability=result.covenant_breach_probability,
        breach_interval=_interval(
            result.covenant_breach_probability,
            result.n_scenarios,
            applies=result.covenant_line > 0,
        ),
        exact_breach_probability=result.exact_breach_probability,
        exact_breach_interval=_interval(
            result.exact_breach_probability,
            result.n_scenarios,
            applies=result.covenant_line > 0,
        ),
        outcome_bands=OutcomeBandsOut(
            above_line=bands.above_line,
            between=bands.between,
            below_loan=bands.below_loan,
        ),
        bin_edges=list(result.bin_edges),
        bin_counts=list(result.bin_counts),
        ranges=RangesOut(**asdict(Ranges())) if ranges is True else None,
    )