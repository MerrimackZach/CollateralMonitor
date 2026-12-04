"""Tests for the monitoring rules (engine only, no database)."""
from decimal import Decimal

import pytest

from engine.monitoring import (
    WATCH_BREACH_PROBABILITY,
    covenant_status,
    outcome_bands,
)

MIN_RATIO = Decimal("1.50")


def status(
    counted="300000",
    outstanding="100000",
    breached=False,
    deficiency="0",
    breach_probability=0.0,
):
    return covenant_status(
        counted_value=Decimal(counted),
        outstanding=Decimal(outstanding),
        min_coverage_ratio=MIN_RATIO,
        coverage_breached=breached,
        borrowing_base_deficiency=Decimal(deficiency),
        breach_probability=breach_probability,
    )


def levels(result):
    return {c.key: c.level for c in result.checks}


def test_healthy_firm_is_ok_everywhere():
    r = status()
    assert r.level == "ok"
    assert levels(r) == {
        "coverage": "ok",
        "cushion": "ok",
        "borrowing_base": "ok",
        "simulated_breach": "ok",
    }


def test_cushion_hand_checked():
    # line = 1.5 x 100,000 = 150,000; cushion = 300,000 - 150,000 = 150,000
    # share = 150,000 / 300,000 = 0.5
    c = status().cushion
    assert c.covenant_line == Decimal("150000.00")
    assert c.amount == Decimal("150000.00")
    assert c.share == Decimal("0.5000")


def test_cushion_exactly_at_threshold_is_ok():
    # counted 300,000, outstanding 170,000: line = 1.5 x 170,000 = 255,000,
    # cushion = 45,000, share = 45,000 / 300,000 = exactly 0.15 -> not a warning
    r = status(counted="300000", outstanding="170000")
    assert r.cushion.share == Decimal("0.1500")
    assert levels(r)["cushion"] == "ok"


def test_cushion_just_under_threshold_warns():
    # one dollar more outstanding: line 255,001.50, share 0.149995
    r = status(counted="300000", outstanding="170001")
    assert levels(r)["cushion"] == "watch"
    # The rounded share displays as 0.1500, which is why the rule compares
    # the unrounded value.
    assert r.cushion.share == Decimal("0.1500")
    assert r.level == "watch"


def test_breached_coverage_makes_the_cushion_a_breach():
    # line 150,000, counted 120,000: 30,000 short of the line
    r = status(counted="120000", breached=True)
    assert levels(r)["coverage"] == "breach"
    assert levels(r)["cushion"] == "breach"
    assert r.cushion.amount == Decimal("-30000.00")
    assert r.level == "breach"


def test_borrowing_base_deficiency_is_a_breach():
    r = status(deficiency="138751.00")
    assert levels(r)["borrowing_base"] == "breach"
    assert r.level == "breach"


def test_simulated_breach_threshold_is_inclusive():
    at = status(breach_probability=WATCH_BREACH_PROBABILITY)
    under = status(breach_probability=0.0499)
    assert levels(at)["simulated_breach"] == "watch"
    assert levels(under)["simulated_breach"] == "ok"


def test_simulated_check_can_be_left_out():
    r = status(breach_probability=None)
    assert "simulated_breach" not in levels(r)


def test_nothing_outstanding_skips_cushion_and_simulation():
    r = status(outstanding="0", breach_probability=0.5)
    assert levels(r) == {"coverage": "ok", "borrowing_base": "ok"}
    assert r.cushion is None
    assert r.level == "ok"


def test_nothing_counted_has_no_cushion():
    r = status(counted="0", breached=True)
    assert r.cushion is None
    assert "cushion" not in levels(r)


def test_outcome_bands_hand_checked():
    # Bravo at high correlation: breach 6.49%, shortfall 1.61%
    b = outcome_bands(0.0161, 0.0649)
    assert b.below_loan == pytest.approx(0.0161)
    assert b.between == pytest.approx(0.0488)
    assert b.above_line == pytest.approx(0.9351)
    assert b.above_line + b.between + b.below_loan == pytest.approx(1.0)


def test_outcome_bands_never_negative():
    b = outcome_bands(0.10, 0.05)  # only possible with a minimum ratio below 1
    assert b.between == 0.0
    assert b.above_line >= 0.0
