"""One-at-a-time sensitivity (engine/sensitivity.py)."""
from datetime import date
from decimal import Decimal

import pytest
from test_review_engine import AlphaTerms, firm_cases
from test_stress_engine import NoCaps

from engine import sensitivity as sens
from engine.borrowing_base import compute_borrowing_base
from engine.inputs import CaseInput
from engine.scenario_caps import CapRules
from engine.simulation import build_sim_cases, simulate_portfolio
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio

RUN = {"correlations": {"mass_tort": 0.3, "class_action": 0.2, "pi": 0.0}, "n_scenarios": 2_000, "seed": 42}
MODEL = LookupTransitionModel()


def pi_cases(n=3):
    return [CaseInput("pi", "discovery", date(2024, 1, 1), Decimal("100000"), "CA", None) for _ in range(n)]


def test_scaled_model_multiplies_and_caps_at_100_percent():
    case = pi_cases(1)[0]  # version 1: PI at discovery recovers 75%
    assert sens.ScaledModel(MODEL, Decimal("0.9")).outlook(case).probability == Decimal("0.675")
    assert sens.ScaledModel(MODEL, Decimal("2")).outlook(case).probability == 1
    assert sens.ScaledModel(MODEL, Decimal("0.9")).outlook(case).years_remaining == MODEL.outlook(case).years_remaining


def test_today_is_the_dashboards_figures():
    cases, terms = firm_cases("Demo Firm Alpha"), AlphaTerms()
    got = sens.figures(cases, MODEL, terms, sens.Setting(), **RUN)
    vals = value_portfolio(cases, MODEL).case_valuations
    base = compute_borrowing_base(cases, vals, advance_rates=terms.advance_rates,
                                  concentration_limits=terms.concentration_limits,
                                  commitment=terms.commitment, outstanding=terms.outstanding)
    sim = simulate_portfolio(build_sim_cases(cases, MODEL), RUN["n_scenarios"], RUN["seed"], 0.12, 1_500_000.0,
                             correlations=RUN["correlations"], min_coverage_ratio=1.5,
                             cap_rules=CapRules.from_terms(terms.advance_rates, terms.concentration_limits))
    assert got.borrowing_base == base.borrowing_base
    assert got.breach_probability == sim.exact_breach_probability


def test_hand_checked_without_caps():
    """No caps and PI cases only: the borrowing base is the advance rate times present value."""
    cases, terms = pi_cases(), NoCaps()
    pv = value_portfolio(cases, MODEL).total_present_value
    today = sens.figures(cases, MODEL, terms, sens.Setting(), **RUN)
    assert today.borrowing_base == pytest.approx(pv * Decimal("0.45"), abs=Decimal("0.02"))
    higher = sens.figures(cases, MODEL, terms, sens.Setting(advance_shift=Decimal("0.05")), **RUN)
    assert higher.borrowing_base == pytest.approx(pv * Decimal("0.50"), abs=Decimal("0.02"))
    more_wins = sens.figures(cases, MODEL, terms, sens.Setting(win_factor=Decimal("1.1")), **RUN)
    assert more_wins.borrowing_base == pytest.approx(today.borrowing_base * Decimal("1.1"), abs=Decimal("0.05"))
    dearer = sens.figures(cases, MODEL, terms, sens.Setting(discount_rate=Decimal("0.16")), **RUN)
    assert dearer.borrowing_base < today.borrowing_base


def test_alpha_swings():
    today, swings = sens.run_sensitivity(firm_cases("Demo Firm Alpha"), MODEL, AlphaTerms(), **RUN)
    assert {s.key for s in swings} == {"discount_rate", "win_chances", "correlation", "advance_rates"}
    assert [s.borrowing_base_swing for s in swings] == sorted((s.borrowing_base_swing for s in swings), reverse=True)
    by_key = {s.key: s for s in swings}
    for s in swings:
        assert s.borrowing_base_swing == s.better.borrowing_base - s.worse.borrowing_base
        assert s.worse.borrowing_base <= today.borrowing_base <= s.better.borrowing_base
        assert s.worse.breach_probability >= s.better.breach_probability
    # A higher discount rate lowers simulated values too, so the breach chance moves
    assert by_key["discount_rate"].breach_swing > 0
    # Correlation changes how cases move together, not what they are worth
    assert by_key["correlation"].borrowing_base_swing == 0 and by_key["correlation"].breach_swing > 0
    # The coverage covenant is measured before advance rates, so they can't move the breach chance
    assert by_key["advance_rates"].breach_swing == 0 and by_key["advance_rates"].borrowing_base_swing > 0


def test_no_loan_means_no_breach_chance():
    today, swings = sens.run_sensitivity(firm_cases("Demo Firm Alpha"), MODEL, AlphaTerms("0"), **RUN)
    assert today.breach_probability is None and all(s.breach_swing is None for s in swings)
