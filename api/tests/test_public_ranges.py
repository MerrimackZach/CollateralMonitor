"""Recalibration step 5c: the low and high ends of the public data (validation/public_ranges.py)."""
import json

import backtest_predictors as bp
import numpy as np
import public_curves as pc
import public_ranges as pr
import pytest
import recalibration_backtest as rb


@pytest.fixture(scope="module")
def stacked():
    return pc.stacked_cases(rb.invented_cases(n=20_000, seed=5), pc.DATA_END)


def test_each_group_once_gives_the_cells_own_figures(stacked):
    """With every group drawn exactly once, the shortcut equals the Kaplan-Meier curve and recovery."""
    for key, cases in stacked.groupby(["case_type", "stage"]):
        cell, counts = pc.measure(cases, *key), pr.CellCounts(cases)
        ones = np.ones((1, counts.groups))
        assert counts.curves(ones)[0] == pytest.approx(cell.observed, abs=1e-12)
        if cell.recovery is not None:
            assert counts.recovery(ones)[0] == pytest.approx(cell.recovery, abs=1e-12)


def test_a_redraw_picks_whole_groups(stacked):
    counts = pr.CellCounts(next(iter(stacked.groupby(["case_type", "stage"])))[1])
    weights = counts.redraws(50, seed=42)
    assert weights.shape == (50, counts.groups) and np.all(weights.sum(axis=1) == counts.groups)
    assert np.array_equal(weights, counts.redraws(50, seed=42))  # same seed, same redraws


def test_ends_are_ordered(stacked):
    for _, cases in stacked.groupby(["case_type", "stage"]):
        e = pr.cell_ends(cases, draws=200)
        if e["recovery_low"] is not None:
            assert e["recovery_low"] <= e["recovery_high"]
        if e["fast"] is not None:
            assert e["fast"][0] == e["slow"][0] == 1
            assert all(f <= s for f, s in zip(e["fast"], e["slow"]))
            assert all(b <= a + 1e-12 for a, b in zip(e["slow"], e["slow"][1:]))  # never rises


def test_committed_ranges_are_reproducible():
    committed = json.loads(pr.RANGES.read_text())
    rebuilt = pr.build(bp.load_public_cases(bp.PUBLIC_CASES), pc.DATA_END)
    assert committed.pop("source_sha256") == pr.hashlib.sha256(bp.PUBLIC_CASES.read_bytes()).hexdigest()
    assert committed == json.loads(json.dumps(rebuilt))
