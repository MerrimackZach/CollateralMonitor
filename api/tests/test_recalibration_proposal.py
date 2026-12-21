"""Recalibration step 5: building the proposed version (validation/recalibration_proposal.py)."""
import json
from decimal import Decimal

import backtest_predictors as bp
import public_curves as pc
import pytest
import recalibration_backtest as rb
import recalibration_proposal as rp

from engine.assumptions import baseline_cells, cells_from_json
from engine.curves import credibility, curve_from_data


@pytest.fixture(scope="module")
def invented():
    return rb.invented_cases(n=20_000, seed=5)


def by_key(proposal):
    return {(c["case_type"], c["stage"]): c for c in proposal["cells"]}


def test_only_case_types_that_passed_change(invented):
    end = pc.DATA_END
    decisions = {"pi": {"timing": "pass", "recovery": "tie"}, "class_action": {"timing": "miss", "recovery": "pass"},
                 "mass_tort": {"timing": "tie", "recovery": "miss"}}
    cells = by_key(rp.build(invented, end, 0, 10, decisions))
    base = {(c.case_type, c.stage): c for c in baseline_cells()}
    for key, row in cells.items():
        timing = key[0] == "pi"
        recovery = key[0] == "class_action"
        assert (row["curve"] is not None) == timing and row["detail"]["timing_changed"] == timing
        assert (Decimal(row["probability"]) != base[key].probability) == recovery
        if not timing:
            assert Decimal(row["years"]) == base[key].years


def test_blend_by_hand(invented):
    end = pc.DATA_END
    cell = pc.public_cells(invented, end)[("pi", "filed")]
    decisions = {"pi": {"timing": "pass", "recovery": "pass"}}
    row = by_key(rp.build(invented, end, 0, 10, decisions))[("pi", "filed")]
    # k = 0 for timing: the curve is the data's, rounded to 6 decimals
    assert row["curve"] == pytest.approx(curve_from_data(cell.observed).share_open, abs=5e-7)
    half = curve_from_data(cell.observed, tail_speed=0.5).share_open
    assert row["detail"]["curve_half_tail"] == pytest.approx(half, abs=5e-7)
    z = credibility(cell.recovery_groups, 10)
    assert float(row["probability"]) == pytest.approx(z * cell.recovery + (1 - z) * 0.65, abs=1e-4)
    assert float(row["years"]) == pytest.approx(cells_from_json([row])[0].curve.mean_years(), abs=1e-4)


def test_committed_proposal_is_reproducible():
    """Rebuilding from the committed court file and step 3 results gives the committed proposal."""
    committed = json.loads(rp.PROPOSAL.read_text())
    k_timing, k_recovery, decisions = rp.step3_choices()
    rebuilt = rp.build(bp.load_public_cases(bp.PUBLIC_CASES), pc.DATA_END, k_timing, k_recovery, decisions)
    assert committed["source_sha256"] == rp.file_sha256(bp.PUBLIC_CASES)
    assert {k: v for k, v in committed.items() if k != "source_sha256"} == json.loads(json.dumps(rebuilt))
    assert len(cells_from_json(committed["cells"])) == 9  # every curve is a valid curve


def test_committed_proposal_follows_step_3():
    committed = json.loads(rp.PROPOSAL.read_text())
    changed = {(c["case_type"], part) for c in committed["cells"] for part in ("timing", "recovery")
               if c["detail"][f"{part}_changed"]}
    assert changed == {("pi", "timing"), ("pi", "recovery"), ("class_action", "timing")}
    assert (committed["k_timing"], committed["k_recovery"]) == ("0", "10")
