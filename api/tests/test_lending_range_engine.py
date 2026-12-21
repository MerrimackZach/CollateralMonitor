"""Recalibration step 5c: the safe, middle and aggressive range and the slider (engine/lending_range.py)."""
import json
from decimal import Decimal

import numpy as np
import pytest
from public_ranges import RANGES
from recalibration_proposal import PROPOSAL
from test_review_engine import AlphaTerms, firm_cases

from app.synthetic import PROFILES
from engine import lending_range as lr
from engine import review as rv
from engine.assumptions import baseline_cells, cells_from_json


@pytest.fixture(scope="module")
def ends():
    return lr.ends_from_json(json.loads(RANGES.read_text()))


@pytest.fixture(scope="module", params=["version 1", "proposal"])
def middle(request):
    if request.param == "version 1":
        return baseline_cells()
    return cells_from_json(json.loads(PROPOSAL.read_text())["cells"])


def test_the_committed_ends(ends):
    ranges = json.loads(RANGES.read_text())
    assert (ranges["data_end"], ranges["draws"], ranges["seed"]) == ("2026-09-30", 1000, 42)
    assert len(ends) == 9
    for e in ends.values():
        assert e.recovery_low <= e.recovery_high
        assert all(f <= s for f, s in zip(e.fast.share_open, e.slow.share_open))


def test_safe_and_aggressive_bound_every_candidate(ends, middle):
    safe, aggressive = lr.range_cells(baseline_cells(), middle, ends)
    for o, m, s, a in zip(baseline_cells(), middle, safe, aggressive):
        e = ends[(m.case_type, m.stage)]
        chances = [o.probability, m.probability, e.recovery_low, e.recovery_high]
        assert (s.probability, a.probability) == (min(chances), max(chances))
        slow = np.asarray(s.curve.share_open)
        fast = np.asarray(a.curve.share_open)
        for candidate in (rv.timing_curve(o), rv.timing_curve(m), e.fast, e.slow):
            share = np.asarray(candidate.share_open)
            assert np.all(fast <= share + 1e-12) and np.all(share <= slow + 1e-12)


def test_a_cell_without_public_data_ranges_over_original_and_middle():
    safe, aggressive = lr.range_cells(baseline_cells(), baseline_cells(), {})
    for o, s, a in zip(baseline_cells(), safe, aggressive):
        assert s.probability == a.probability == o.probability
        assert s.curve == a.curve == rv.timing_curve(o)
        assert not lr.has_public_data({}, o)


def test_slider_ends_and_middle(ends, middle):
    safe, aggressive = lr.range_cells(baseline_cells(), middle, ends)
    assert lr.POSITIONS == tuple(range(0, 101, 5)) and len(lr.POSITIONS) == 21
    assert lr.slider_cells(safe, middle, aggressive, 50) == middle  # the official figure, untouched
    assert lr.slider_cells(safe, middle, aggressive, 0) == safe
    assert lr.slider_cells(safe, middle, aggressive, 100) == aggressive
    with pytest.raises(ValueError):
        lr.slider_cells(safe, middle, aggressive, 101)


def test_slider_moves_the_assumptions(ends, middle):
    """Halfway from safe to middle is halfway in recovery chance and in every month of the curve."""
    safe, aggressive = lr.range_cells(baseline_cells(), middle, ends)
    for position, lower, upper in ((25, safe, middle), (75, middle, aggressive)):
        for a, b, c in zip(lower, upper, lr.slider_cells(safe, middle, aggressive, position)):
            assert c.probability == ((a.probability + b.probability) / 2).quantize(Decimal("0.0001"))
            halfway = (np.asarray(rv.timing_curve(a).share_open) + np.asarray(rv.timing_curve(b).share_open)) / 2
            assert np.allclose(c.curve.share_open, halfway, atol=1e-12)


def test_demo_firms_are_in_order(ends):
    """Safe <= middle <= aggressive for the demo firms (the caps could break this, rarely)."""
    middle = baseline_cells()
    safe, aggressive = lr.range_cells(baseline_cells(), middle, ends)
    for name in PROFILES:
        cases, terms = firm_cases(name), AlphaTerms()
        bases = [rv.borrowing_base(cases, cells, terms)[0].borrowing_base for cells in (safe, middle, aggressive)]
        assert bases == sorted(bases) and bases[0] < bases[2]
