"""Recalibration step 4: valuing and simulating from timing curves, checked by hand."""
from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from engine.curves import MONTHS, Curve, lognormal_curve
from engine.inputs import CaseInput
from engine.simulation import DURATION_SIGMA, SimCase, build_sim_cases, simulate_case
from engine.transition import CurveTransitionModel, LookupTransitionModel
from engine.valuation import value_case


def ends_in_month(m: int) -> Curve:
    """Every case ends during month m."""
    return Curve(tuple(1.0 if i < m else 0.0 for i in range(MONTHS + 1)))


def case(case_type="pi", stage="filed", fee="100000"):
    return CaseInput(case_type, stage, date(2025, 1, 1), Decimal(fee), "NY")


# ---------- the curve's own arithmetic ----------

def test_discount_factor_by_hand():
    assert ends_in_month(12).discount_factor(0.12) == pytest.approx(1 / 1.12)
    assert ends_in_month(24).discount_factor(0.12) == pytest.approx(1 / 1.12**2)
    half = Curve(tuple(1.0 if i < 12 else 0.5 if i < 24 else 0.0 for i in range(MONTHS + 1)))
    assert half.discount_factor(0.12) == pytest.approx(0.5 / 1.12 + 0.5 / 1.12**2)
    never = Curve((1.0,) * (MONTHS + 1))  # still open after 30 years: discounted for 30
    assert never.discount_factor(0.12) == pytest.approx(1.12**-30)


def test_a_higher_rate_lowers_the_discount_factor():
    curve = lognormal_curve(2.0, DURATION_SIGMA)
    assert 1 > curve.discount_factor(0.08) > curve.discount_factor(0.12) > curve.discount_factor(0.20) > 0


def test_mean_years_and_reading_the_curve_backwards():
    step = ends_in_month(12)  # ending spread evenly through month 12
    assert step.mean_years() == pytest.approx(11.5 / 12)
    assert step.years_at(np.array([1e-9, 0.5, 1.0])) == pytest.approx([11 / 12, 11.5 / 12, 1.0])
    never = Curve((1.0,) * (MONTHS + 1))
    assert never.years_at(np.array([0.3])) == pytest.approx([30.0])  # past the curve: 30 years
    lognormal = lognormal_curve(2.0, DURATION_SIGMA)
    assert lognormal.mean_years() == pytest.approx(2.0, abs=0.01)
    draws = lognormal.years_at(np.random.default_rng(3).random(200_000))
    assert draws.mean() == pytest.approx(2.0, abs=0.01)  # reading backwards gives back the same timing


# ---------- the transition model and valuation ----------

def test_todays_model_carries_no_curve():
    assert LookupTransitionModel().outlook(case()).curve is None


def test_curve_model_values_by_hand():
    model = CurveTransitionModel({("pi", "filed"): (ends_in_month(12), Decimal("0.70"))})
    outlook = model.outlook(case())
    assert outlook.probability == Decimal("0.70") and outlook.curve == ends_in_month(12)
    value = value_case(case(), model)
    assert value.expected_fee == Decimal("70000.00")
    assert value.present_value == (Decimal("70000") / Decimal("1.12")).quantize(Decimal("0.01"))  # 62,500.00


def test_cells_a_version_does_not_hold_keep_todays_figures():
    model = CurveTransitionModel({("pi", "filed"): (ends_in_month(12), Decimal("0.70"))})
    for c in (case("mass_tort", "discovery"), case("class_action", "settlement_talks")):
        assert model.outlook(c) == LookupTransitionModel().outlook(c)
        assert value_case(c, model) == value_case(c, LookupTransitionModel())


def test_averaging_the_discount_differs_from_discounting_at_the_average():
    """The same lognormal, as a curve: worth a little more, because money that arrives early
    gains more than money that arrives late loses (the plan shows this on its own line)."""
    years = Decimal("2.0")
    curve = CurveTransitionModel({("pi", "filed"): (lognormal_curve(2.0, DURATION_SIGMA), Decimal("0.65"))})
    today = value_case(case(), LookupTransitionModel()).present_value
    averaged = value_case(case(), curve).present_value
    assert today == (Decimal("65000") / Decimal("1.12") ** years).quantize(Decimal("0.01"))
    assert Decimal(0) < averaged - today < today * Decimal("0.02")


# ---------- the simulation ----------

def sim(curve=None, years=2.0):
    return SimCase("c", 1.0, years, 100_000.0, 100_000.0, 100_000.0, curve=curve)


def test_curve_timing_by_hand():
    rng = np.random.default_rng(1)
    values = simulate_case(sim(ends_in_month(12)), 20_000, rng, 0.12)
    assert values.min() >= 100_000 / 1.12 - 1e-6 and values.max() <= 100_000 / 1.12 ** (11 / 12) + 1e-6


def test_curves_use_the_same_dice():
    """Today's lognormal as a curve gives nearly the same draws, and leaves the random
    stream where today's code leaves it, so later cases' luck is unchanged."""
    a, b = np.random.default_rng(7), np.random.default_rng(7)
    today = simulate_case(sim(), 50_000, a, 0.12)
    as_curve = simulate_case(sim(lognormal_curve(2.0, DURATION_SIGMA)), 50_000, b, 0.12)
    assert np.array_equal(a.standard_normal(5), b.standard_normal(5))
    assert np.abs(as_curve / today - 1).max() < 0.01  # only month-by-month rounding differs


def test_build_sim_cases_passes_the_curve_on():
    curve = ends_in_month(12)
    model = CurveTransitionModel({("pi", "filed"): (curve, Decimal("0.70"))})
    built = build_sim_cases([case(), case("mass_tort", "filed")], model)
    assert built[0].curve == curve and built[0].win_prob == 0.7
    assert built[1].curve is None  # a cell the version does not hold
