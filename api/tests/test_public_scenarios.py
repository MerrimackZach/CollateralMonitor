"""Tests for engine/public_scenarios.py (Track B, Analysis C). No database needed."""
from datetime import date
from decimal import Decimal

import pytest

from app.synthetic import generate_cases
from engine.borrowing_base import compute_borrowing_base
from engine.inputs import CaseInput
from engine.public_scenarios import (
    AdjustedTransitionModel,
    PublicInputs,
    build_scenarios,
    filed_probability,
    load_public_inputs,
    revalue,
    years_from_median,
)
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio

MODEL = LookupTransitionModel()
TERMS = {
    "advance_rates": {"mass_tort": Decimal("0.30"), "class_action": Decimal("0.35"), "pi": Decimal("0.45")},
    "concentration_limits": {"mass_tort": Decimal("0.60"), "class_action": Decimal("0.60"), "pi": Decimal("0.60"),
                             "single_case": Decimal("0.10"), "per_jurisdiction": Decimal("0.25")},
    "commitment": Decimal("3000000"),
    "outstanding": Decimal("1500000"),
    "min_coverage_ratio": Decimal("1.50"),
}


def case(case_type="pi", stage="discovery") -> CaseInput:
    return CaseInput(case_type=case_type, stage=stage, filed_date=date(2025, 1, 1),
                     projected_fee=Decimal("100000"), jurisdiction="NY")


def portfolio() -> list[CaseInput]:
    return [CaseInput(r.case_type, r.stage, r.filed_date, r.projected_fee, r.jurisdiction)
            for r in generate_cases({"mass_tort": 40, "class_action": 3, "pi": 30}, seed=101)]


INPUTS = PublicInputs(
    recovery={"pi": Decimal("0.608"), "class_action": Decimal("0.421"), "mass_tort": Decimal("0.602")},
    median_months={"pi": {"filed": Decimal("12.3"), "discovery": Decimal("9.2"), "settlement_talks": Decimal("17.7")},
                   "class_action": {}, "mass_tort": {"filed": Decimal("25.0")}},
    typical_mdl_recovery=Decimal("0.308"),
)


def test_adjusted_model_scales_caps_and_replaces_years():
    model = AdjustedTransitionModel(MODEL, probability_scale={"pi": Decimal("2")},
                                    years={"pi": {"discovery": Decimal("0.80")}})
    pi = model.outlook(case("pi", "discovery"))
    assert pi.probability == Decimal(1)  # 0.75 x 2 is capped at 100%
    assert pi.years_remaining == Decimal("0.80")
    filed = model.outlook(case("pi", "filed"))
    assert filed.years_remaining == MODEL.outlook(case("pi", "filed")).years_remaining  # not replaced
    assert model.outlook(case("mass_tort", "filed")) == MODEL.outlook(case("mass_tort", "filed"))  # untouched


def test_years_from_median_keeps_the_model_spread():
    # The model's 2.0-year mean has a median of 2.0 x e^(-0.125) = 1.765 years = 21.2 months.
    assert years_from_median(Decimal("21.18")) == Decimal("2.00")
    assert years_from_median(Decimal("12.3")) == Decimal("1.16")


def test_load_public_inputs(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_public_inputs(tmp_path)
    (tmp_path / "part2_recovery.csv").write_text("case_type,narrow_estimate\npi,0.608\nmass_tort,0.602\n")
    (tmp_path / "validation_results.csv").write_text("case_type,public_median_months\npi,12.3\nmass_tort,\n")
    (tmp_path / "part2_stages.csv").write_text(
        "case_type,stage,public_median_months\npi,discovery,9.2\npi,settlement_talks,17.7\nmass_tort,discovery,\n")
    inputs = load_public_inputs(tmp_path)
    assert inputs.recovery == {"pi": Decimal("0.608"), "mass_tort": Decimal("0.602")}
    assert inputs.median_months["pi"] == {"filed": Decimal("12.3"), "discovery": Decimal("9.2"),
                                          "settlement_talks": Decimal("17.7")}
    assert inputs.median_months["mass_tort"] == {}  # blank medians (not reached) are skipped
    assert inputs.typical_mdl_recovery is None  # no Analysis B file yet
    (tmp_path / "mdl_profiles.csv").write_text("mdl,narrow_recovery\n1,0.1\n2,0.3\n3,0.9\n4,\n")
    assert load_public_inputs(tmp_path).typical_mdl_recovery == Decimal("0.300")


def test_build_scenarios():
    scenarios = build_scenarios(INPUTS, MODEL)
    assert list(scenarios) == ["Current model", "Public recovery", "Public timing", "Public recovery and timing",
                               "Typical-MDL recovery for mass torts"]
    assert filed_probability(MODEL, "pi") == Decimal("0.65")
    both = scenarios["Public recovery and timing"]
    assert both.outlook(case("pi", "filed")).probability == pytest.approx(Decimal("0.608"), abs=Decimal("0.0001"))
    assert both.outlook(case("pi", "settlement_talks")).years_remaining == years_from_median(Decimal("17.7"))
    assert both.outlook(case("class_action", "filed")).years_remaining == Decimal("4.0")  # no public median given
    mdl = scenarios["Typical-MDL recovery for mass torts"].outlook(case("mass_tort", "filed"))
    assert mdl.probability == pytest.approx(Decimal("0.308"), abs=Decimal("0.0001"))
    assert scenarios["Typical-MDL recovery for mass torts"].outlook(case("pi", "filed")).probability == Decimal("0.65")


def test_revalue_current_scenario_matches_the_app():
    cases = portfolio()
    results = revalue(cases, build_scenarios(INPUTS, MODEL), **TERMS)
    current = results[0]
    expected = compute_borrowing_base(
        cases, value_portfolio(cases, MODEL).case_valuations, advance_rates=TERMS["advance_rates"],
        concentration_limits=TERMS["concentration_limits"], commitment=TERMS["commitment"],
        outstanding=TERMS["outstanding"])
    assert (current.present_value, current.borrowing_base) == (expected.total_present_value, expected.borrowing_base)
    by_name = {r.scenario: r for r in results}
    for r in results:  # shortfall: how far the loan is above the borrowing base, never negative
        assert r.shortfall == max(Decimal(0), TERMS["outstanding"] - r.borrowing_base)
    assert by_name["Typical-MDL recovery for mass torts"].present_value < current.present_value  # 30.8% < 55%
    assert by_name["Public timing"].present_value > current.present_value  # public cases resolve sooner
    no_change = revalue(cases, {"same": AdjustedTransitionModel(MODEL)}, **TERMS)[0]
    assert (no_change.present_value, no_change.coverage_ratio) == (current.present_value, current.coverage_ratio)
