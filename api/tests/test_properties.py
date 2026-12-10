"""Property-based tests: rules that must hold for every portfolio, not just the
hand-picked examples in the other test files.

Hypothesis generates random portfolios and facility terms for each test. When a
rule fails, it shrinks the input to the smallest example that still fails and
prints it. These tests need no database.
"""
from datetime import date
from decimal import Decimal

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from engine.borrowing_base import compute_borrowing_base
from engine.covenants import check_covenants
from engine.inputs import CaseInput
from engine.monitoring import covenant_status
from engine.scenario_caps import CapRules, counted_totals
from engine.simulation import build_sim_cases, simulate_portfolio
from engine.transition import LookupTransitionModel
from engine.valuation import CaseValuation, value_portfolio

MODEL = LookupTransitionModel()
CASE_TYPES = ["mass_tort", "class_action", "pi"]
STAGES = ["filed", "discovery", "settlement_talks"]
STATES = ["NY", "CA", "TX", "IL", "FL"]
CENT = Decimal("0.01")

# Enough random portfolios to find edge cases, quick enough for every CI run.
# deadline=None: exact Decimal math can be slower than Hypothesis's default limit.
STANDARD = settings(max_examples=150, deadline=None)

# ---------------------------------------------------------------- strategies
# A strategy describes how to generate one kind of random input.


def money(low: str, high: str):
    """Dollar amounts with whole cents, like the database stores."""
    return st.decimals(min_value=Decimal(low), max_value=Decimal(high), places=2)


def share():
    """A rate or cap between 1% and 100%, in whole percentage points."""
    return st.integers(min_value=1, max_value=100).map(lambda n: Decimal(n) / 100)


cases = st.builds(
    CaseInput,
    case_type=st.sampled_from(CASE_TYPES),
    stage=st.sampled_from(STAGES),
    filed_date=st.dates(min_value=date(2015, 1, 1), max_value=date(2026, 1, 1)),
    projected_fee=money("1.00", "5000000.00"),
    # Few states, so the jurisdiction cap actually binds.
    jurisdiction=st.sampled_from(STATES),
)
portfolios = st.lists(cases, min_size=0, max_size=25)


@st.composite
def facility_terms(draw):
    """Advance rates (some types may be ineligible), caps, commitment, balance."""
    rates = {t: draw(share()) for t in CASE_TYPES if draw(st.booleans()) or t == "pi"}
    limits = {}
    for key in ["single_case", "per_jurisdiction", *CASE_TYPES]:
        if draw(st.booleans()):
            limits[key] = draw(share())
    commitment = draw(money("1.00", "20000000.00"))
    outstanding = draw(money("0.00", "25000000.00"))
    return rates, limits, commitment, outstanding


def borrowing_base(case_list, terms, outstanding=None):
    rates, limits, commitment, balance = terms
    valuation = value_portfolio(case_list, MODEL)
    return valuation, compute_borrowing_base(
        case_list,
        valuation.case_valuations,
        advance_rates=rates,
        concentration_limits=limits,
        commitment=commitment,
        outstanding=balance if outstanding is None else outstanding,
    )


# ---------------------------------------------------------------- borrowing base


@STANDARD
@given(portfolios, facility_terms())
def test_available_credit_is_never_negative_or_above_the_base(case_list, terms):
    _, base = borrowing_base(case_list, terms)
    assert Decimal("0") <= base.available_credit <= base.borrowing_base


@STANDARD
@given(portfolios, facility_terms())
def test_counted_value_never_exceeds_present_value(case_list, terms):
    _, base = borrowing_base(case_list, terms)
    assert Decimal("0") <= base.counted_value <= base.total_present_value
    assert base.excluded_value >= 0
    # Each figure is rounded to cents on its own, so the pieces may differ by a cent.
    assert abs(base.counted_value + base.excluded_value - base.total_present_value) <= CENT


@STANDARD
@given(portfolios, facility_terms())
def test_borrowing_base_never_exceeds_counted_value_times_the_top_rate(case_list, terms):
    rates = terms[0]
    _, base = borrowing_base(case_list, terms)
    assert base.borrowing_base <= base.counted_value * max(rates.values()) + CENT


@st.composite
def portfolio_and_new_order(draw):
    case_list = draw(portfolios)
    order = draw(st.permutations(range(len(case_list))))
    return case_list, [case_list[i] for i in order]


@STANDARD
@given(portfolio_and_new_order(), facility_terms())
def test_case_order_never_changes_the_results(orders, terms):
    original, shuffled = orders
    value_a, base_a = borrowing_base(original, terms)
    value_b, base_b = borrowing_base(shuffled, terms)
    assert value_a.total_present_value == value_b.total_present_value
    # Known: when a jurisdiction is over its cap, its cases are scaled by a
    # fraction with many decimal places, and adding them in another order can
    # move a total that sits exactly on a half cent by one cent. No demo firm
    # is affected; see docs/assumptions.md, "Known interactions".
    assert abs(base_a.counted_value - base_b.counted_value) <= CENT
    assert abs(base_a.borrowing_base - base_b.borrowing_base) <= CENT


@STANDARD
@given(portfolios, facility_terms(), money("0.00", "1000000.00"))
def test_more_debt_never_frees_up_credit(case_list, terms, extra):
    rates, limits, commitment, balance = terms
    _, base = borrowing_base(case_list, terms)
    _, more = borrowing_base(case_list, terms, outstanding=balance + extra)
    ratio = Decimal("1.5")
    before = check_covenants(base, outstanding=balance, min_coverage_ratio=ratio)
    after = check_covenants(more, outstanding=balance + extra, min_coverage_ratio=ratio)
    assert more.available_credit <= base.available_credit
    assert after.borrowing_base_deficiency >= before.borrowing_base_deficiency


# ---------------------------------------------------------------- valuation


@STANDARD
@given(portfolios)
def test_doubling_every_fee_doubles_present_value(case_list):
    doubled = [
        CaseInput(c.case_type, c.stage, c.filed_date, c.projected_fee * 2, c.jurisdiction)
        for c in case_list
    ]
    single = value_portfolio(case_list, MODEL).total_present_value
    double = value_portfolio(doubled, MODEL).total_present_value
    # Each case's value is rounded to the cent, and rounding 2x can differ from
    # doubling the rounded x by one cent, so allow one cent per case.
    assert abs(double - 2 * single) <= CENT * len(case_list)


@STANDARD
@given(
    portfolios,
    st.decimals(min_value=Decimal("0.00"), max_value=Decimal("0.50"), places=2),
    st.decimals(min_value=Decimal("0.01"), max_value=Decimal("0.20"), places=2),
)
def test_a_higher_discount_rate_lowers_present_value(case_list, rate, increase):
    low = value_portfolio(case_list, MODEL, rate)
    high = value_portfolio(case_list, MODEL, rate + increase)
    for a, b in zip(low.case_valuations, high.case_valuations):
        assert b.present_value <= a.present_value  # rounding can make a tiny case equal
    if low.total_present_value >= 1000:
        # At least 0.3% lower, which on $1,000 is far more than the rounding.
        assert high.total_present_value < low.total_present_value


# ---------------------------------------------------------------- covenants and monitoring

LEVELS = {"ok": 0, "watch": 1, "breach": 2}


@STANDARD
@given(
    portfolios,
    facility_terms(),
    st.decimals(min_value=Decimal("1.00"), max_value=Decimal("3.00"), places=2),
    st.floats(min_value=0.0, max_value=1.0),
)
def test_overall_level_is_the_worst_check(case_list, terms, ratio, range_high):
    _, base = borrowing_base(case_list, terms)
    outstanding = terms[3]
    cov = check_covenants(base, outstanding=outstanding, min_coverage_ratio=ratio)
    status = covenant_status(
        counted_value=base.counted_value,
        outstanding=outstanding,
        min_coverage_ratio=ratio,
        coverage_breached=cov.coverage_breached,
        borrowing_base_deficiency=cov.borrowing_base_deficiency,
        breach_range_high=range_high,
    )
    assert LEVELS[status.level] == max(LEVELS[c.level] for c in status.checks)
    covenant_failed = cov.coverage_breached or cov.borrowing_base_deficiency > 0
    assert (status.level == "breach") == covenant_failed


# ---------------------------------------------------------------- caps inside each future


@STANDARD
@given(portfolios.filter(bool), facility_terms())
def test_per_future_caps_agree_with_the_borrowing_base(case_list, terms):
    rates, limits, _, _ = terms
    valuation, base = borrowing_base(case_list, terms)
    one_future = np.array([[float(v.present_value) for v in valuation.case_valuations]])
    counted = counted_totals(
        one_future,
        [c.case_type for c in case_list],
        [c.jurisdiction for c in case_list],
        CapRules.from_terms(rates, limits),
    )[0]
    tolerance = 0.01 + 1e-9 * float(base.total_present_value)  # float vs exact cents
    assert counted == pytest.approx(float(base.counted_value), abs=tolerance)


@st.composite
def futures_table(draw):
    """Random case values for a few futures, about 40% of them losses (0)."""
    n_cases = draw(st.integers(min_value=1, max_value=8))
    n_futures = draw(st.integers(min_value=1, max_value=20))
    value = st.one_of(st.just(0.0), st.floats(min_value=0.0, max_value=1e7))
    rows = draw(
        st.lists(
            st.lists(value, min_size=n_cases, max_size=n_cases),
            min_size=n_futures,
            max_size=n_futures,
        )
    )
    types = draw(st.lists(st.sampled_from(CASE_TYPES), min_size=n_cases, max_size=n_cases))
    places = draw(st.lists(st.sampled_from(STATES), min_size=n_cases, max_size=n_cases))
    return np.array(rows), types, places


@STANDARD
@given(futures_table(), facility_terms())
def test_counted_value_in_every_future_is_between_zero_and_raw_value(table, terms):
    values, types, places = table
    counted = counted_totals(values, types, places, CapRules.from_terms(terms[0], terms[1]))
    raw = values.sum(axis=1)
    assert np.all(counted >= -1e-6)
    assert np.all(counted <= raw * (1 + 1e-12) + 1e-6)


@settings(max_examples=25, deadline=None)  # each example runs a small simulation
@given(portfolios.filter(bool), facility_terms(), st.integers(min_value=0, max_value=10_000))
def test_exact_breach_is_never_below_the_figure_before_caps(case_list, terms, seed):
    rates, limits, _, outstanding = terms
    result = simulate_portfolio(
        build_sim_cases(case_list, MODEL),
        200,
        seed,
        0.12,
        float(outstanding),
        correlations={"mass_tort": 0.6, "class_action": 0.4},
        min_coverage_ratio=1.5,
        cap_rules=CapRules.from_terms(rates, limits),
    )
    assert result.exact_breach_probability >= result.covenant_breach_probability


# ---------------------------------------------------------------- a pinned example


def test_adding_collateral_can_lower_counted_value_under_overlapping_caps():
    """Documents a known interaction of the rules (docs/assumptions.md).

    The jurisdiction cap is applied before the case-type cap. A new class action
    takes part of New York's capped room, squeezing the PI case already there,
    and then the class-action cap discards most of the new case's share.
    """
    limits = {"per_jurisdiction": Decimal("0.40"), "class_action": Decimal("0.05")}
    rates = {"pi": Decimal("0.5"), "class_action": Decimal("0.5")}

    def counted(items):
        case_list = [
            CaseInput(t, "discovery", date(2024, 1, 1), Decimal(pv), j) for t, j, pv in items
        ]
        values = [CaseValuation(Decimal(pv), Decimal(pv)) for _, _, pv in items]
        return compute_borrowing_base(
            case_list,
            values,
            advance_rates=rates,
            concentration_limits=limits,
            commitment=Decimal("1000000"),
            outstanding=Decimal("0"),
        ).counted_value

    before = [("class_action", "CA", "400"), ("pi", "NY", "300")]
    after = [*before, ("class_action", "NY", "400")]
    # Before: total 700, each state capped at 280; class actions capped at 35.
    assert counted(before) == Decimal("315.00")  # 35 + 280
    # After: total 1,100; NY (700) scaled to 440, so the PI case falls to 188.57;
    # class actions are capped at 55. Counted value falls by $71.43.
    assert counted(after) == Decimal("243.57")  # 55 + 188.57
