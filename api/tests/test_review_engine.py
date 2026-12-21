"""Recalibration step 5b: the before-and-after review's arithmetic (engine/review.py)."""
import json
import math
from dataclasses import replace
from decimal import Decimal

import pytest
from recalibration_proposal import PROPOSAL

from app.synthetic import PROFILES, generate_cases
from engine import review as rv
from engine.assumptions import baseline_cells, cells_from_json, cells_to_json
from engine.borrowing_base import compute_borrowing_base
from engine.inputs import CaseInput
from engine.scenario_caps import CapRules
from engine.simulation import DURATION_SIGMA, build_sim_cases, simulate_portfolio
from engine.transition import LookupTransitionModel
from engine.valuation import DEFAULT_DISCOUNT_RATE, value_portfolio


class AlphaTerms:
    """Demo Firm Alpha's loan, as app/seed.py stores it."""

    def __init__(self, outstanding="1500000"):
        self.commitment, self.outstanding = Decimal("3000000"), Decimal(outstanding)
        self.min_coverage_ratio = Decimal("1.50")
        self.advance_rates = {"mass_tort": Decimal("0.30"), "class_action": Decimal("0.35"), "pi": Decimal("0.45")}
        self.concentration_limits = {k: Decimal("0.60") for k in self.advance_rates} | {
            "single_case": Decimal("0.10"), "per_jurisdiction": Decimal("0.25")}


SIM = {"correlations": {"mass_tort": 0.3, "class_action": 0.2, "pi": 0.0}, "n_scenarios": 2_000, "seed": 42}


def firm_cases(name):
    p = PROFILES[name]
    return [CaseInput(r.case_type, r.stage, r.filed_date, r.projected_fee, r.jurisdiction, r.mdl_docket)
            for r in generate_cases(p["counts"], p["seed"])]


@pytest.fixture(scope="module")
def rows():
    return json.loads(PROPOSAL.read_text())["cells"]


def test_version_1_against_itself_changes_nothing():
    rows_1 = cells_to_json(baseline_cells())
    for c in rv.cell_changes(baseline_cells(), rows_1):
        assert not (c.timing_changed or c.recovery_changed or c.tail_warning)
        assert (c.recovery_before, c.median_years_before, c.ended_12_before) == \
               (c.recovery_after, c.median_years_after, c.ended_12_after)
    stages = rv.attribution_cells(baseline_cells(), baseline_cells())
    assert all(s == baseline_cells() for s in stages)


def test_median_of_todays_lognormal():
    """The median of a lognormal with this average is average x e^(-sigma^2/2)."""
    for c in rv.cell_changes(baseline_cells(), cells_to_json(baseline_cells())):
        years = float(next(b.years for b in baseline_cells() if (b.case_type, b.stage) == (c.case_type, c.stage)))
        assert c.median_years_before == pytest.approx(years * math.exp(-DURATION_SIGMA**2 / 2), abs=0.02)


def test_firm_figures_under_version_1_match_the_dashboard():
    """firm_figures repeats /covenant-status's pipeline, so 'before' is today's figure."""
    cases, terms = firm_cases("Demo Firm Alpha"), AlphaTerms()
    figures = rv.firm_figures(cases, baseline_cells(), terms, **SIM)
    model = LookupTransitionModel()
    valuation = value_portfolio(cases, model)
    base = compute_borrowing_base(cases, valuation.case_valuations, advance_rates=terms.advance_rates,
                                  concentration_limits=terms.concentration_limits,
                                  commitment=terms.commitment, outstanding=terms.outstanding)
    sim = simulate_portfolio(build_sim_cases(cases, model), SIM["n_scenarios"], SIM["seed"],
                             float(DEFAULT_DISCOUNT_RATE), float(terms.outstanding),
                             correlations=SIM["correlations"], min_coverage_ratio=1.5,
                             cap_rules=CapRules.from_terms(terms.advance_rates, terms.concentration_limits))
    assert figures.present_value == valuation.total_present_value
    assert (figures.borrowing_base, figures.available_credit) == (base.borrowing_base, base.available_credit)
    assert figures.breach_probability == sim.exact_breach_probability


def test_no_loan_means_no_simulation():
    figures = rv.firm_figures(firm_cases("Demo Firm Alpha"), baseline_cells(), AlphaTerms("0"), **SIM)
    assert figures.breach_probability is None and figures.coverage_ratio is None


def test_attribution_steps(rows):
    before, after = baseline_cells(), cells_from_json(rows)
    start, discounting, timing, end = rv.attribution_cells(before, after)
    assert start == before and end == after
    for b, d, t, a in zip(before, discounting, timing, after):
        # Discounting: same expected time and recovery; a curve only where the proposal adds one
        assert (d.probability, d.years) == (b.probability, b.years)
        assert (d.curve is None) == (a.curve is None)
        # Timing: the new timing with the old recovery
        assert (t.probability, t.years, t.curve) == (b.probability, a.years, a.curve)


def test_discounting_step_is_small_and_steps_add_up(rows):
    """Writing today's timing as a monthly curve barely moves value; the three steps add up exactly."""
    before, after = baseline_cells(), cells_from_json(rows)
    stages = rv.attribution_cells(before, after)
    for name in PROFILES:
        cases, terms = firm_cases(name), AlphaTerms()
        bases = [rv.borrowing_base(cases, s, terms)[0] for s in stages]
        steps = [b.total_present_value - a.total_present_value for a, b in zip(bases, bases[1:])]
        assert sum(steps) == bases[-1].total_present_value - bases[0].total_present_value
        assert abs(steps[0]) < Decimal("0.01") * bases[0].total_present_value


def test_a_recovery_only_version_has_no_discounting_step():
    before = baseline_cells()
    after = [replace(c, probability=c.probability - Decimal("0.05")) for c in before]
    start, discounting, timing, _ = rv.attribution_cells(before, after)
    assert discounting == start and timing == start


def test_half_speed_tail(rows):
    after, half = cells_from_json(rows), rv.half_tail_cells(rows)
    for row, a, h in zip(rows, after, half):
        if a.curve is None:
            assert h == a
            continue
        months = row["detail"]["data_months"]
        assert h.curve.share_open[: months + 1] == a.curve.share_open[: months + 1]  # same data
        assert all(x >= y - 1e-6 for x, y in zip(h.curve.share_open, a.curve.share_open))  # slower after it
        assert h.curve.mean_years() > a.curve.mean_years()


def test_tail_warnings_in_the_committed_proposal(rows):
    flagged = {(c.case_type, c.stage) for c in rv.cell_changes(baseline_cells(), rows) if c.tail_warning}
    assert flagged == {("class_action", "settlement_talks"), ("pi", "settlement_talks")}
