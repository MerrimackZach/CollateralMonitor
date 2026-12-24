"""Net fees, step 2a (docs/borrowing_base_plan.md, rule 1): the engine side, no database."""
from dataclasses import replace
from datetime import date
from decimal import Decimal

from test_review_engine import firm_cases

from app.synthetic import PROFILES
from engine.inputs import CaseInput
from engine.simulation import build_sim_cases
from engine.transition import LookupTransitionModel
from engine.valuation import value_case, value_portfolio

MODEL = LookupTransitionModel()
CASE = CaseInput("mass_tort", "discovery", date(2024, 1, 1), Decimal("90000.00"), "CA", "2885")


def test_defaults_keep_the_projected_fee_exactly():
    assert CASE.net_fee == CASE.projected_fee
    assert str(CASE.net_fee) == "90000.00"  # same digits, not just the same value


def test_net_fee_arithmetic():
    """A referred case (firm keeps 2/3) in an MDL whose order takes 20% of the fee."""
    case = replace(CASE, fee_share=Decimal("0.6667"), common_benefit_share=Decimal("0.20"))
    assert case.net_fee == Decimal("90000.00") * Decimal("0.6667") * Decimal("0.80")
    assert case.net_fee.quantize(Decimal("0.01")) == Decimal("48002.40")


def test_valuation_follows_the_net_fee():
    half = replace(CASE, fee_share=Decimal("0.5"))
    whole, halved = value_case(CASE, MODEL), value_case(half, MODEL)
    assert halved.expected_fee == (whole.expected_fee / 2).quantize(Decimal("0.01"))
    assert abs(halved.present_value - whole.present_value / 2) <= Decimal("0.01")


def test_simulation_follows_the_net_fee():
    case = replace(CASE, fee_share=Decimal("0.5"), common_benefit_share=Decimal("0.2"))
    (sim,) = build_sim_cases([case], MODEL)
    assert sim.fee_mode == float(case.net_fee) == 36000.0


def test_demo_firms_unchanged_with_defaults():
    """Every demo case with explicit defaults values exactly as before (the step 2a fingerprint)."""
    for name in PROFILES:
        cases = firm_cases(name)
        explicit = [replace(c, fee_share=Decimal(1), common_benefit_share=Decimal(0)) for c in cases]
        assert value_portfolio(explicit, MODEL).case_valuations == value_portfolio(cases, MODEL).case_valuations
