"""Tests for the concentration caps applied inside every simulated scenario."""
from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from engine.borrowing_base import compute_borrowing_base
from engine.inputs import CaseInput
from engine.scenario_caps import CapRules, counted_totals
from engine.valuation import CaseValuation

# A hand-checked portfolio: four cases, one of them an ineligible type.
TYPES = ["pi", "pi", "class_action", "mass_tort"]
PLACES = ["NY", "CA", "NY", "CA"]
RULES = CapRules(
    eligible_types=frozenset({"pi", "class_action"}),  # mass torts have no advance rate
    limits={"single_case": 0.40, "per_jurisdiction": 0.50, "class_action": 0.30},
)


def test_hand_checked_scenario():
    # Values 50, 20, 20, 10; total 100.
    # Step 1: the mass tort counts 0; the single-case cap (40% of 100 = 40)
    #         trims the first case from 50 to 40. Counted: 40, 20, 20, 0.
    # Step 2: NY holds 40 + 20 = 60, over its cap of 50, so both NY cases are
    #         scaled by 50/60. CA holds 20, under its cap.
    # Step 3: class action 16.67 is under its cap of 30. Total 50 + 20 = 70.
    counted = counted_totals(np.array([[50.0, 20.0, 20.0, 10.0]]), TYPES, PLACES, RULES)
    assert counted[0] == pytest.approx(70.0)


def test_caps_tighten_when_the_total_falls():
    # The same cases, but the first one loses. Total 50, so every cap halves.
    # Single cap 20: no case above it. NY holds 20, CA holds 20: both under 25.
    # Class action 20 is over its cap of 30% of 50 = 15, so it counts 15.
    # Counted: 20 (pi) + 15 (class action) = 35. Raw eligible value was 40.
    counted = counted_totals(np.array([[0.0, 20.0, 20.0, 10.0]]), TYPES, PLACES, RULES)
    assert counted[0] == pytest.approx(35.0)


def test_each_row_uses_its_own_total():
    both = counted_totals(
        np.array([[50.0, 20.0, 20.0, 10.0], [0.0, 20.0, 20.0, 10.0]]), TYPES, PLACES, RULES
    )
    assert both == pytest.approx([70.0, 35.0])


def test_every_case_loses():
    with np.errstate(all="raise"):  # any division by zero would raise here
        counted = counted_totals(np.zeros((3, 4)), TYPES, PLACES, RULES)
    assert counted.tolist() == [0.0, 0.0, 0.0]


def test_no_rules_counts_every_eligible_dollar():
    rules = CapRules(eligible_types=frozenset({"pi", "class_action"}), limits={})
    counted = counted_totals(np.array([[50.0, 20.0, 20.0, 10.0]]), TYPES, PLACES, rules)
    assert counted[0] == pytest.approx(90.0)  # everything but the mass tort


def test_counted_never_exceeds_raw_value():
    # The property that makes the old figure a lower bound: caps only remove value.
    rng = np.random.default_rng(7)
    values = rng.uniform(0, 100, size=(2_000, 4)) * (rng.random((2_000, 4)) < 0.6)
    counted = counted_totals(values, TYPES, PLACES, RULES)
    assert np.all(counted <= values.sum(axis=1) + 1e-9)
    assert np.all(counted >= 0)


def test_bad_shapes_are_rejected():
    with pytest.raises(ValueError):
        counted_totals(np.zeros(4), TYPES, PLACES, RULES)  # one row, not a table
    with pytest.raises(ValueError):
        counted_totals(np.zeros((2, 3)), TYPES, PLACES, RULES)  # 3 columns, 4 cases


# --- agreement with the Decimal borrowing base -------------------------------

FEES = ["50000", "20000", "20000", "10000", "35000", "5000", "60000"]
CASE_TYPES = ["pi", "pi", "class_action", "mass_tort", "class_action", "pi", "mass_tort"]
JURISDICTIONS = ["NY", "CA", "NY", "CA", "TX", "TX", "NY"]
RATES = {
    "pi": Decimal("0.5"),
    "class_action": Decimal("0.4"),
    "mass_tort": Decimal("0.3"),
}

LIMIT_SETS = {
    "none": {},
    "single": {"single_case": Decimal("0.15")},
    "jurisdiction": {"per_jurisdiction": Decimal("0.25")},
    "type": {"mass_tort": Decimal("0.20"), "class_action": Decimal("0.60")},
    "all": {
        "single_case": Decimal("0.10"),
        "per_jurisdiction": Decimal("0.25"),
        "mass_tort": Decimal("0.20"),
        "class_action": Decimal("0.60"),
    },
}


@pytest.mark.parametrize("name", LIMIT_SETS)
@pytest.mark.parametrize("ineligible", [None, "pi"])
def test_matches_the_borrowing_base(name, ineligible):
    """One scenario holding the present values must count what borrowing_base.py counts."""
    limits = LIMIT_SETS[name]
    rates = {t: r for t, r in RATES.items() if t != ineligible}
    cases = [
        CaseInput(
            case_type=t,
            stage="discovery",
            filed_date=date(2024, 1, 1),
            projected_fee=Decimal(fee),
            jurisdiction=j,
        )
        for t, fee, j in zip(CASE_TYPES, FEES, JURISDICTIONS)
    ]
    valuations = [
        CaseValuation(expected_fee=Decimal(fee), present_value=Decimal(fee)) for fee in FEES
    ]
    exact = compute_borrowing_base(
        cases,
        valuations,
        advance_rates=rates,
        concentration_limits=limits,
        commitment=Decimal("1000000"),
        outstanding=Decimal("0"),
    )

    rules = CapRules.from_terms(rates, limits)
    values = np.array([[float(fee) for fee in FEES]])
    counted = counted_totals(values, CASE_TYPES, JURISDICTIONS, rules)

    assert counted[0] == pytest.approx(float(exact.counted_value), abs=0.01)
