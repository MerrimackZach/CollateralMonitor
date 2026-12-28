"""Assumption ranges (docs/assumption_ranges_plan.md): each simulated future draws its own table values."""
from datetime import date
from decimal import Decimal

import numpy as np
import pytest
from test_review_engine import AlphaTerms, firm_cases

from engine.inputs import CaseInput
from engine.scenario_caps import CapRules
from engine.simulation import (
    Ranges,
    SimCase,
    _case_values,
    _ParameterDraws,
    build_sim_cases,
    simulate_portfolio,
)
from engine.transition import LookupTransitionModel

MODEL = LookupTransitionModel()
ALPHA = build_sim_cases(firm_cases("Demo Firm Alpha"), MODEL)
TERMS = AlphaTerms()
RUN = dict(n_scenarios=10_000, seed=42, annual_discount_rate=0.12, outstanding_balance=1_500_000.0,
           correlations={"mass_tort": 0.3, "class_action": 0.2, "pi": 0.0}, min_coverage_ratio=1.5,
           cap_rules=CapRules.from_terms(TERMS.advance_rates, TERMS.concentration_limits))


def one(p=0.75, cell="pi:discovery", case_id="a") -> SimCase:
    return SimCase(case_id, p, 1.2, 100.0, 100.0, 100.0, group="pi", case_type="pi", jurisdiction="NY", cell=cell)


def wins(cases, ranges, n=100_000):
    """Each case's win (1) or loss (0) in every future: value above zero."""
    return np.array([v > 0 for _, v in _case_values(cases, n, 7, 0.12, {}, ranges)], dtype=float)


def test_cells_are_case_type_and_stage():
    case = CaseInput("pi", "discovery", date(2024, 1, 1), Decimal("1000"), "NY")
    assert build_sim_cases([case], MODEL)[0].cell == "pi:discovery"


def test_settings_are_checked():
    assert Ranges() == Ranges(10.0, 0.5, True)  # the plan's settings
    for bad in (dict(win_concentration=0), dict(duration_sigma=-0.1)):
        with pytest.raises(ValueError):
            Ranges(**bad)


def test_draws_average_to_the_table():
    draws = _ParameterDraws(Ranges(win_concentration=10, duration_sigma=0.5), 400_000, 1)
    probs, scale = draws.draw(one(0.75), 0)
    assert probs.mean() == pytest.approx(0.75, abs=0.002)
    assert probs.std() == pytest.approx((0.75 * 0.25 / 11) ** 0.5, abs=0.002)  # Beta: p(1-p)/(kappa+1)
    assert scale.mean() == pytest.approx(1.0, abs=0.005)
    assert np.log(scale).std() == pytest.approx(0.5, abs=0.003)


def test_shared_within_a_cell_and_not_across():
    draws = _ParameterDraws(Ranges(), 1_000, 1)
    a, b = draws.draw(one(case_id="a"), 0), draws.draw(one(case_id="b"), 1)
    assert a[0] is b[0] and a[1] is b[1]  # same cell, same draws
    other = draws.draw(one(0.65, cell="pi:filed"), 2)
    assert not np.array_equal(other[0], a[0])
    own = _ParameterDraws(Ranges(shared=False), 1_000, 1)
    assert not np.array_equal(own.draw(one(), 0)[0], own.draw(one(), 1)[0])


def test_certain_cases_stay_certain():
    probs, _ = _ParameterDraws(Ranges(), 100, 1).draw(one(1.0), 0)
    assert (probs == 1.0).all()
    probs, _ = _ParameterDraws(Ranges(), 100, 1).draw(one(0.0), 0)
    assert (probs == 0.0).all()


def test_win_rate_stays_the_table_value():
    rate = wins([one(0.75)], Ranges()).mean()
    assert rate == pytest.approx(0.75, abs=0.006)  # the average is unchanged; only the spread grows


def test_sharing_makes_cases_win_and_lose_together():
    """Two independent cases in one cell: with a shared range their results move together."""
    shared = wins([one(case_id="a"), one(case_id="b")], Ranges())
    own = wins([one(case_id="a"), one(case_id="b")], Ranges(shared=False))
    assert np.corrcoef(shared)[0, 1] > 0.05
    assert abs(np.corrcoef(own)[0, 1]) < 0.02


def test_a_vanishing_range_is_the_point_estimate():
    """Same luck: with almost no range, the futures are the point-estimate futures."""
    point = simulate_portfolio(ALPHA, **RUN)
    tiny = simulate_portfolio(ALPHA, **RUN, ranges=Ranges(win_concentration=1e12, duration_sigma=0.0))
    assert tiny.mean == pytest.approx(point.mean, rel=1e-6)
    assert tiny.p10 == pytest.approx(point.p10, rel=1e-6)
    assert tiny.exact_breach_probability == point.exact_breach_probability


def test_ranges_widen_the_outcomes():
    point = simulate_portfolio(ALPHA, **RUN)
    wide = simulate_portfolio(ALPHA, **RUN, ranges=Ranges())
    assert wide.p10 < point.p10 and wide.p90 > point.p90
    assert wide.exact_breach_probability > point.exact_breach_probability
    own = simulate_portfolio(ALPHA, **RUN, ranges=Ranges(shared=False))
    assert own.p90 - own.p10 < wide.p90 - wide.p10  # errors that average out widen less


def test_same_answer_twice():
    a = simulate_portfolio(ALPHA, **RUN, ranges=Ranges())
    assert a == simulate_portfolio(ALPHA, **RUN, ranges=Ranges())


def test_duration_range_moves_timing_not_wins():
    """A duration range alone: the same futures win, but they pay at different times."""
    cases = [one()]
    point = np.array([v for _, v in _case_values(cases, 50_000, 7, 0.12, {})])
    timed = np.array([v for _, v in _case_values(cases, 50_000, 7, 0.12, {},
                                                 Ranges(win_concentration=1e12, duration_sigma=0.5))])
    assert np.array_equal(point > 0, timed > 0)
    assert not np.allclose(point, timed)
    assert timed[timed > 0].std() > point[point > 0].std()  # timing spreads further


def test_parameter_draws_have_their_own_stream():
    """Drawn from the luck generator's seed alone, the table values would repeat the first luck draws."""
    own = _ParameterDraws(Ranges(), 1_000, 42).rng.standard_normal(1_000)
    luck = np.random.default_rng(42).standard_normal(1_000)
    assert not np.allclose(own, luck)
