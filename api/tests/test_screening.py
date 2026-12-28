"""What-if screening (engine/screening.py, docs/screening.md): the loan without and with one prospective case."""
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from test_review_engine import SIM, AlphaTerms, firm_cases
from test_stress_engine import NoCaps

from engine import screening
from engine.inputs import CaseInput
from engine.transition import LookupTransitionModel
from engine.valuation import value_case, value_portfolio

MODEL = LookupTransitionModel()
ALPHA = firm_cases("Demo Firm Alpha")


def prospect(case_type="pi", jurisdiction="NY", fee="150000", stage="settlement_talks", **kw) -> CaseInput:
    return CaseInput(case_type, stage, date(2025, 3, 1), Decimal(fee), jurisdiction, **kw)


def screen(cases, new, terms=None, advance="0"):
    return screening.screen_case(cases, new, MODEL, terms or AlphaTerms(), advance=Decimal(advance), **SIM)


def test_before_and_after_are_the_portfolio_without_and_with_the_case():
    new = prospect()
    r = screen(ALPHA, new)
    terms = AlphaTerms()
    assert r.before == screening.loan_figures(ALPHA, MODEL, terms, terms.outstanding, **SIM)
    assert r.after == screening.loan_figures([*ALPHA, new], MODEL, terms, terms.outstanding, **SIM)
    assert r.after.present_value - r.before.present_value == value_case(new, MODEL).present_value
    assert r.added_borrowing_base == r.after.borrowing_base - r.before.borrowing_base


def test_existing_cases_keep_their_futures():
    """A case worth nothing still draws random numbers, after everyone else: nothing else may move."""
    r = screen(ALPHA, prospect(fee_share=Decimal(0)))
    assert r.case.present_value == 0
    assert r.after.breach_probability == r.before.breach_probability
    assert r.after.borrowing_base == r.before.borrowing_base


def test_the_case_on_its_own():
    new = prospect(case_type="class_action", stage="discovery", fee="1000000", fee_share=Decimal("0.5"))
    c = screen(ALPHA, new).case
    v = value_case(new, MODEL)
    assert c.net_fee == Decimal("500000.00")
    assert c.win_probability == Decimal("0.60") and c.years_remaining == Decimal("2.5")
    assert c.expected_fee == Decimal("300000.00") == v.expected_fee
    assert c.present_value == v.present_value
    assert c.value_if_recovers == (v.present_value / Decimal("0.60")).quantize(Decimal("0.01"))
    assert c.eligible


def test_the_advance_is_added_to_the_loan():
    r = screen(ALPHA, prospect(), advance="250000")
    assert r.after.outstanding == r.before.outstanding + 250_000
    with pytest.raises(ValueError):
        screen(ALPHA, prospect(), advance="-1")


def test_lending_too_much_against_a_case_makes_the_loan_worse():
    """The case adds collateral, but lending all of its value against it costs more than it adds."""
    new = prospect()
    lent = screen(ALPHA, new, NoCaps("100000"), advance=value_case(new, MODEL).present_value)
    assert lent.after.counted_value > lent.before.counted_value
    assert lent.after.coverage_ratio < lent.before.coverage_ratio


def test_shares_by_hand():
    cases = [prospect("pi", "NY", "100000"), prospect("class_action", "CA", "300000")]
    new = prospect("pi", "NY", "200000")
    pv = [v.present_value for v in value_portfolio(cases, MODEL).case_valuations]
    new_pv = value_case(new, MODEL).present_value
    total = sum(pv)
    r = screen(cases, new)
    shares = {s.key: s for s in r.shares}
    assert set(shares) == {"single_case", "case_type", "jurisdiction"}  # no MDL
    assert shares["single_case"].before == 0
    assert shares["single_case"].after == pytest.approx(float(new_pv / (total + new_pv)))
    assert shares["case_type"].label == "pi" and shares["case_type"].limit == 0.60
    assert shares["case_type"].before == pytest.approx(float(pv[0] / total))
    assert shares["case_type"].after == pytest.approx(float((pv[0] + new_pv) / (total + new_pv)))
    assert shares["jurisdiction"].limit == 0.25
    assert shares["jurisdiction"].over_before and shares["jurisdiction"].over_after  # NY holds over a quarter
    assert not any("NY share" in f for f in r.flags)  # already over today: the case doesn't push it over


def test_mdl_share_only_for_mdl_cases():
    new = prospect("mass_tort", "TX", "400000", stage="discovery", mdl_docket="2738")
    mdl = [s for s in screen(ALPHA, new).shares if s.key == "mdl"]
    assert len(mdl) == 1 and mdl[0].label == "2738" and mdl[0].after > mdl[0].before


def test_a_big_case_trips_the_single_case_cap_and_the_caps_cut_it():
    r = screen(ALPHA, prospect("class_action", "CA", "2000000", stage="discovery"))
    single = next(s for s in r.shares if s.key == "single_case")
    assert single.over_after and not single.over_before
    assert r.added_counted_value < r.case.present_value
    assert any("single-case cap" in f for f in r.flags)
    assert any(f.startswith("The caps count only") for f in r.flags)


def test_a_bigger_total_can_loosen_caps_on_cases_already_there():
    """Caps are shares of the total, so new value raises every cap: counted value can grow by more
    than the new case is worth (docs/screening.md)."""
    r = screen(ALPHA, prospect())
    assert r.added_counted_value > r.case.present_value
    assert any("loosens the caps" in f for f in r.flags)


def test_ineligible_case_adds_nothing():
    terms = NoCaps()
    terms.advance_rates = {k: v for k, v in terms.advance_rates.items() if k != "class_action"}
    r = screen(ALPHA, prospect("class_action", "CA", "500000", stage="discovery"), terms)
    assert not r.case.eligible and r.case.present_value > 0
    assert r.added_counted_value == 0 and r.added_borrowing_base == 0
    assert any("no advance rate" in f for f in r.flags)


def test_a_case_past_maturity_is_worth_nothing():
    r = screen(ALPHA, prospect(stage="filed", months_to_maturity=0.0))
    assert r.case.present_value == 0 and r.case.net_fee > 0
    assert any("before the loan matures" in f for f in r.flags)


def test_covenant_flags():
    """Alpha with a $1.5M balance is not in breach; lending $1M more pushes it into breach."""
    new = prospect()
    r = screen(ALPHA, new, AlphaTerms("1500000"), advance="1000000")
    assert r.before.covenant_level != "breach" and r.after.covenant_level == "breach"
    assert any(f.startswith("Covenant status worsens") for f in r.flags)
    assert not any("left on the commitment" in f for f in r.flags)  # $1.5M of $3M still unused
    over = screen(ALPHA, new, AlphaTerms("2900000"), advance="200000")
    assert any("left on the commitment" in f for f in over.flags)


def test_no_loan_no_simulation():
    r = screen(ALPHA, prospect(), AlphaTerms("0"))
    assert r.before.breach_probability is None and r.after.breach_probability is None
    assert r.before.breach_probability_ranges is None and r.after.breach_probability_ranges is None
    assert r.after.coverage_ratio is None


def test_same_inputs_same_answer():
    new = replace(prospect(), jurisdiction="FL")
    assert screen(ALPHA, new) == screen(ALPHA, new)


def test_breach_chance_with_assumption_ranges():
    """Screening numbers as ranges: the same futures with the table values drawn too."""
    from engine.scenario_caps import CapRules
    from engine.simulation import Ranges, build_sim_cases, simulate_portfolio
    terms = AlphaTerms()
    r = screen(ALPHA, prospect(), terms)
    expected = simulate_portfolio(
        build_sim_cases(ALPHA, MODEL), SIM["n_scenarios"], SIM["seed"], 0.12, float(terms.outstanding),
        correlations=SIM["correlations"], min_coverage_ratio=float(terms.min_coverage_ratio),
        cap_rules=CapRules.from_terms(terms.advance_rates, terms.concentration_limits), ranges=Ranges(),
    ).exact_breach_probability
    assert r.before.breach_probability_ranges == expected
    assert r.before.breach_probability_ranges != r.before.breach_probability
