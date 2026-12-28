"""The per-case view (engine/case_explain.py): the value build-up, and the loan with and without the case."""
from dataclasses import replace
from decimal import Decimal

import pytest
from test_review_engine import SIM, AlphaTerms, firm_cases

from engine.borrowing_base import compute_borrowing_base
from engine.case_explain import explain_case, value_steps
from engine.transition import LookupTransitionModel
from engine.valuation import value_case, value_portfolio

MODEL = LookupTransitionModel()
TERMS = AlphaTerms()
# Alpha's cases with fee shares, an MDL assessment and a maturity, so every step shows up
ALPHA = [replace(c, fee_share=Decimal("0.4") if c.case_type == "class_action" else Decimal(1),
                 common_benefit_share=Decimal("0.2") if c.mdl_docket else Decimal(0), months_to_maturity=30.0)
         for c in firm_cases("Demo Firm Alpha")]
PV = [v.present_value for v in value_portfolio(ALPHA, MODEL).case_valuations]
TOP = max(range(len(ALPHA)), key=lambda i: PV[i])
MDL_CASE = next(i for i, c in enumerate(ALPHA) if c.mdl_docket)


def explain(i, terms=TERMS, cases=ALPHA):
    return explain_case(cases, i, MODEL, terms, **SIM)


def test_each_step_multiplies_the_last():
    for i in (TOP, MDL_CASE):
        steps = value_steps(ALPHA[i], MODEL)
        assert steps[0].key == "projected_fee" and steps[0].factor is None
        for before, step in zip(steps, steps[1:]):
            assert step.value == pytest.approx(before.value * step.factor, abs=before.value * Decimal("0.0001") + 1)
        assert steps[-1].value == value_case(ALPHA[i], MODEL).present_value == PV[i]


def test_steps_follow_the_case():
    mdl = [s.key for s in value_steps(ALPHA[MDL_CASE], MODEL)]
    assert mdl == ["projected_fee", "fee_share", "common_benefit", "recovery", "timing", "maturity"]
    plain = replace(ALPHA[TOP], months_to_maturity=None)
    keys = [s.key for s in value_steps(plain, MODEL)]
    assert keys == ["projected_fee", "fee_share", "recovery", "timing"]  # no MDL, no maturity
    steps = {s.key: s for s in value_steps(ALPHA[TOP], MODEL)}
    assert steps["fee_share"].factor == Decimal("0.4") and "split" in steps["fee_share"].note
    assert steps["recovery"].factor == MODEL.outlook(ALPHA[TOP]).probability


def test_rank_and_share():
    e = explain(TOP)
    assert e.rank == 1 and e.case_count == len(ALPHA)
    assert e.share_of_firm == pytest.approx(float(PV[TOP] / sum(PV)))
    assert sorted(explain(i, None).rank for i in range(5)) == sorted(
        1 + sum(v > PV[i] or (v == PV[i] and j < i) for j, v in enumerate(PV)) for i in range(5))


def test_if_lost_is_the_portfolio_without_it():
    e = explain(TOP)
    rest = ALPHA[:TOP] + ALPHA[TOP + 1:]
    vals = value_portfolio(rest, MODEL).case_valuations
    base = compute_borrowing_base(rest, vals, advance_rates=TERMS.advance_rates,
                                  concentration_limits=TERMS.concentration_limits, commitment=TERMS.commitment,
                                  outstanding=TERMS.outstanding)
    assert e.without_case.borrowing_base == base.borrowing_base
    assert e.without_case.counted_value == base.counted_value
    assert e.borrowing_base_added == e.with_case.borrowing_base - base.borrowing_base
    assert e.with_case.present_value - e.without_case.present_value == PV[TOP]


def test_losing_the_largest_case_hurts_the_loan():
    e = explain(TOP)
    assert e.breach_rise_if_lost > 0 and e.p10_fall_if_lost > 0
    small = min(range(len(ALPHA)), key=lambda i: PV[i])
    assert explain(small).breach_rise_if_lost < e.breach_rise_if_lost


def test_a_case_worth_nothing_changes_nothing():
    """Common random numbers: zeroing a case that is already worth nothing leaves every future as it was."""
    cases = [replace(c, fee_share=Decimal(0)) if i == 3 else c for i, c in enumerate(ALPHA)]
    e = explain(3, cases=cases)
    assert e.present_value == 0
    assert e.breach_rise_if_lost == 0 and e.p10_fall_if_lost == 0 and e.borrowing_base_added == 0


def test_no_loan_gives_the_build_up_only():
    e = explain(TOP, None)
    assert e.steps and e.with_case is None and e.without_case is None
    assert e.breach_rise_if_lost is None and e.borrowing_base_added is None
    assert explain(TOP, AlphaTerms("0")).with_case.breach_probability is None  # a facility, nothing drawn


def test_bad_position():
    with pytest.raises(IndexError):
        explain(len(ALPHA))
