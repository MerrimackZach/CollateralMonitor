"""Maturity (docs/borrowing_base_plan.md, rule 2): only value expected by the loan's maturity counts."""
from dataclasses import replace
from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from engine import stress
from engine.curves import MONTHS, lognormal_curve
from engine.inputs import CaseInput
from engine.simulation import DURATION_SIGMA, build_sim_cases, simulate_case
from engine.transition import LookupTransitionModel
from engine.valuation import value_case

MODEL = LookupTransitionModel()
CASE = CaseInput("pi", "discovery", date(2024, 1, 1), Decimal("100000.00"), "NY")


def test_curve_cut_off():
    curve = lognormal_curve(2.0, DURATION_SIGMA)
    full = curve.discount_factor(0.12)
    assert curve.discount_factor(0.12, until_months=MONTHS) == pytest.approx(full)
    assert curve.discount_factor(0.12, until_months=0) == 0
    cut = [curve.discount_factor(0.12, until_months=m) for m in (6, 12, 24, 36, 60)]
    assert cut == sorted(cut) and cut[-1] < full  # more time, more counts; never more than all of it


def test_valuation_with_maturity():
    no_maturity = value_case(CASE, MODEL)
    far = value_case(replace(CASE, months_to_maturity=MONTHS), MODEL)
    past = value_case(replace(CASE, months_to_maturity=0.0), MODEL)
    soon = value_case(replace(CASE, months_to_maturity=12.0), MODEL)
    assert far.expected_fee == past.expected_fee == no_maturity.expected_fee  # maturity changes timing, not the fee
    # Far off, the case counts in full; the curve's monthly discounting is within 1% of today's point discount
    assert abs(far.present_value - no_maturity.present_value) < Decimal("0.01") * no_maturity.present_value
    assert past.present_value == 0 and 0 < soon.present_value < far.present_value


def test_simulation_with_maturity():
    (sim,) = build_sim_cases([replace(CASE, months_to_maturity=24.0)], MODEL)
    assert sim.horizon_years == 2.0
    draws = lambda s: simulate_case(s, 20_000, np.random.default_rng(7), 0.12)  # noqa: E731
    open_ended, never, cut = draws(replace(sim, horizon_years=None)), draws(replace(sim, horizon_years=0.0)), draws(sim)
    assert never.sum() == 0
    assert (cut <= open_ended).all() and cut.sum() < open_ended.sum()  # same draws, later ones zeroed
    assert np.array_equal(draws(replace(sim, horizon_years=100.0)), open_ended)


def test_paying_later_can_push_a_case_past_maturity():
    """Two years later with 30 months to maturity leaves 6: worth less than discounting alone suggests."""
    cases = [replace(CASE, months_to_maturity=30.0)]
    vals = [value_case(c, MODEL) for c in cases]
    discount_only = stress.later(vals, 2)
    with_maturity = stress.later(vals, 2, cases=cases, model=MODEL)
    shifted = value_case(replace(CASE, months_to_maturity=6.0), MODEL).present_value
    assert with_maturity[0].present_value == (shifted / Decimal("1.12") ** 2).quantize(Decimal("0.01"))
    assert with_maturity[0].present_value < discount_only[0].present_value
