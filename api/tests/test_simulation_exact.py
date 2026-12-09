"""Tests for the exact covenant test: concentration caps inside every simulated future."""
import dataclasses
from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from engine.inputs import CaseInput
from engine.scenario_caps import CapRules, counted_totals
from engine.simulation import (
    SimCase,
    _case_values,
    build_sim_cases,
    simulate_portfolio,
)
from engine.transition import LookupTransitionModel

ALL_TYPES = frozenset({"pi", "class_action", "mass_tort"})


def sure_win(name, fee, case_type="pi", jurisdiction="NY"):
    """A case that always wins and resolves almost at once, so it is worth about its fee."""
    return SimCase(
        name,
        1.0,  # win probability
        0.01,  # expected years
        fee,
        fee,
        fee,
        group=case_type,
        case_type=case_type,
        jurisdiction=jurisdiction,
    )


def test_a_dominant_case_breaches_only_after_the_caps():
    # One case worth about $900k and ten worth about $10k each: raw value is
    # about $1.0M. With a 10% single-case cap the big case counts about $100k,
    # so counted value is about $200k. A $400k loan at 1.0x puts the covenant
    # line at $400k: raw value never breaches, counted value always does.
    cases = [sure_win("big", 900_000, jurisdiction="NY")] + [
        sure_win(f"small{i}", 10_000, jurisdiction=f"J{i}") for i in range(10)
    ]
    rules = CapRules(eligible_types=ALL_TYPES, limits={"single_case": 0.10})
    r = simulate_portfolio(
        cases, 2_000, 1, 0.12, 400_000, min_coverage_ratio=1.0, cap_rules=rules
    )
    assert r.covenant_breach_probability == 0.0  # the old lower bound misses it
    assert r.exact_breach_probability == 1.0


def mixed_portfolio():
    """Uncertain cases of every type across three jurisdictions."""
    rng = np.random.default_rng(11)
    types = ["mass_tort"] * 30 + ["class_action"] * 3 + ["pi"] * 17
    places = ["NY", "CA", "TX"]
    cases = []
    for i, case_type in enumerate(types):
        big = 900_000 if case_type == "class_action" else 60_000
        fee = float(rng.choice([40_000, 120_000, big]))
        cases.append(
            SimCase(
                str(i),
                float(rng.uniform(0.3, 0.8)),  # win probability
                float(rng.uniform(1, 4)),  # expected years
                fee,
                fee,
                fee,
                group=case_type,
                case_type=case_type,
                jurisdiction=places[i % 3],
            )
        )
    return cases


RULES = CapRules(
    eligible_types=ALL_TYPES,
    limits={"single_case": 0.10, "per_jurisdiction": 0.40, "class_action": 0.30},
)
CORRELATIONS = {"mass_tort": 0.6, "class_action": 0.4}


def run(cases, rules=RULES, outstanding=1_000_000.0, n=4_000):
    return simulate_portfolio(
        cases,
        n,
        42,
        0.12,
        outstanding,
        correlations=CORRELATIONS,
        min_coverage_ratio=1.5,
        cap_rules=rules,
    )


def test_replay_matches_the_full_table():
    # Build the whole futures x cases table the slow way, cap it with
    # counted_totals, and check the memory-light replay gets the same answer.
    cases = mixed_portfolio()
    r = run(cases)
    table = np.column_stack(
        [v for _, v in _case_values(cases, 4_000, 42, 0.12, CORRELATIONS)]
    )
    counted = counted_totals(
        table, [c.case_type for c in cases], [c.jurisdiction for c in cases], RULES
    )
    assert r.exact_breach_probability == float((counted < r.covenant_line).mean())


def test_exact_is_at_least_the_lower_bound():
    r = run(mixed_portfolio())
    assert r.exact_breach_probability >= r.covenant_breach_probability
    assert r.exact_breach_probability > r.covenant_breach_probability  # caps bind here


def test_cap_rules_change_nothing_else():
    cases = mixed_portfolio()
    with_rules = dataclasses.asdict(run(cases))
    without = dataclasses.asdict(run(cases, rules=None))
    assert without.pop("exact_breach_probability") is None
    with_rules.pop("exact_breach_probability")
    assert with_rules == without


def test_no_caps_and_every_type_eligible_matches_the_lower_bound():
    r = run(mixed_portfolio(), rules=CapRules(eligible_types=ALL_TYPES, limits={}))
    assert r.exact_breach_probability == r.covenant_breach_probability


def test_nothing_eligible_always_breaches():
    rules = CapRules(eligible_types=frozenset(), limits={})
    assert run(mixed_portfolio(), rules=rules).exact_breach_probability == 1.0


def test_no_loan_means_no_breach():
    assert run(mixed_portfolio(), outstanding=0.0).exact_breach_probability == 0.0


def test_build_sim_cases_carries_type_and_jurisdiction():
    case = CaseInput(
        case_type="class_action",
        stage="discovery",
        filed_date=date(2024, 1, 1),
        projected_fee=Decimal("500000"),
        jurisdiction="IL",
    )
    sim = build_sim_cases([case], LookupTransitionModel())[0]
    assert (sim.case_type, sim.jurisdiction) == ("class_action", "IL")


@pytest.mark.parametrize("n", [1, 100_000])
def test_any_scenario_count_works(n):
    # 100,000 futures without ever holding a futures x cases table.
    r = run(mixed_portfolio(), n=n)
    assert 0.0 <= r.exact_breach_probability <= 1.0
