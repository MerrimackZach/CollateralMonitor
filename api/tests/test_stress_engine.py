"""Stress tests (engine/stress.py): each scenario does exactly what docs/stress_tests.md says."""
from datetime import date
from decimal import Decimal

import pytest
from test_review_engine import AlphaTerms, firm_cases

from engine import stress
from engine.borrowing_base import compute_borrowing_base
from engine.inputs import CaseInput
from engine.transition import LookupTransitionModel
from engine.valuation import DEFAULT_DISCOUNT_RATE, CaseValuation, value_portfolio

GROWTH = 1 + DEFAULT_DISCOUNT_RATE  # the app's own rate, so the test follows it


def case(case_type="pi", jurisdiction="CA", mdl=None) -> CaseInput:
    return CaseInput(case_type, "discovery", date(2024, 1, 1), Decimal("100000"), jurisdiction, mdl)


def val(pv: str) -> CaseValuation:
    return CaseValuation(Decimal(pv), Decimal(pv))


class NoCaps(AlphaTerms):
    """Alpha's loan with no concentration caps, so the arithmetic can be checked by hand."""

    def __init__(self, outstanding="100000"):
        super().__init__(outstanding)
        self.concentration_limits = {}


def test_lose_and_later():
    vals = [val("100.00"), val("200.00"), val("300.00")]
    lost = stress.lose(vals, {1})
    assert [v.present_value for v in lost] == [Decimal("100.00"), Decimal("0.00"), Decimal("300.00")]
    assert lost[1].expected_fee == 0
    moved = stress.later(vals, 2)
    for before, after in zip(vals, moved):
        assert after.present_value == (before.present_value / GROWTH**2).quantize(Decimal("0.01"))
        assert after.expected_fee == before.expected_fee  # same recovery, later


def test_largest_breaks_ties_by_order():
    vals = [val("50"), val("90"), val("90"), val("10")]
    assert stress.largest(vals, 1) == {1}
    assert stress.largest(vals, 3) == {0, 1, 2}
    assert stress.largest(vals[:2], 3) == {0, 1}  # fewer cases than asked for


def test_largest_mdl():
    cases = [case("mass_tort", mdl="MDL 2"), case("mass_tort", mdl="MDL 1"), case("mass_tort", mdl="MDL 2"), case()]
    assert stress.largest_mdl(cases, [val("40"), val("70"), val("40"), val("500")]) == ("MDL 2", {0, 2})
    assert stress.largest_mdl(cases, [val("40"), val("80"), val("40"), val("500")])[0] == "MDL 1"  # tie: lower name
    assert stress.largest_mdl([case()], [val("1")]) is None


def test_hand_checked_without_caps():
    """No caps: borrowing base = 45% (the PI advance rate) of what is left."""
    cases = [case(), case(), case()]
    vals = [val("100000"), val("300000"), val("200000")]
    today, results = stress.run_stress_tests(cases, vals, NoCaps())
    by_key = {r.key: r for r in results}
    assert today.borrowing_base == Decimal("270000.00")  # 45% of 600,000
    assert by_key["largest_loses"].borrowing_base == Decimal("135000.00")  # 45% of 300,000
    assert by_key["largest_loses"].borrowing_base_change == Decimal("-135000.00")
    assert by_key["three_largest_lose"].borrowing_base == 0
    assert by_key["three_largest_lose"].shortfall == Decimal("100000.00")
    later = by_key["two_years_later"].borrowing_base
    assert later == pytest.approx(Decimal("270000") / GROWTH**2, abs=Decimal("0.02"))


def test_scenarios_that_touch_nothing_are_left_out():
    keys = [r.key for r in stress.run_stress_tests([case()], [val("1000")], NoCaps())[1]]
    assert keys == ["largest_loses", "two_years_later"]  # one PI case: no MDL, no other types, no "3 largest"


def test_demo_firm_alpha():
    cases, terms = firm_cases("Demo Firm Alpha"), AlphaTerms()
    vals = value_portfolio(cases, LookupTransitionModel()).case_valuations
    today, results = stress.run_stress_tests(cases, vals, terms)
    direct = compute_borrowing_base(cases, vals, advance_rates=terms.advance_rates,
                                    concentration_limits=terms.concentration_limits,
                                    commitment=terms.commitment, outstanding=terms.outstanding)
    assert today.borrowing_base == direct.borrowing_base  # "today" is the dashboard's borrowing base
    assert [r.key for r in results] == ["largest_loses", "three_largest_lose", "largest_mdl_loses",
                                        "every_mass_tort_loses", "every_class_action_loses",
                                        "two_years_later", "severe"]
    for r in results:
        assert r.borrowing_base_change == r.borrowing_base - today.borrowing_base
        assert r.available_credit == max(r.borrowing_base - terms.outstanding, 0) or r.borrowing_base > terms.commitment
        assert r.shortfall == max(terms.outstanding - r.borrowing_base, 0)
        assert (r.shortfall > 0) <= (r.covenant_level == "breach")  # a deficiency is always a breach
    severe = next(r for r in results if r.key == "severe")
    assert severe.cases_affected == len(cases)
