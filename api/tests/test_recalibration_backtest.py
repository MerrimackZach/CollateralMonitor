"""Tests for validation/recalibration_backtest.py (step 3), on hand-made and invented cases only."""
import math

import backtest_predictors as bp
import numpy as np
import pandas as pd
import public_curves as pc
import pytest
import recalibration_backtest as rb

YEAR = 12


def cell(case_type="pi", stage="filed", open_at_12=0.4, months=24, n=10.0, recovery=0.9, recovery_n=4.0):
    """A public cell whose curve falls in a straight line to open_at_12 at month 12, then stays."""
    observed = tuple(1 - (1 - open_at_12) * min(m, 12) / 12 for m in range(months + 1))
    return pc.Cell(case_type, stage, observed, recovery, 100, 60, 12, n, recovery_n)


# ---------- the blend ----------

def test_never_is_exactly_todays_model_and_zero_is_the_data():
    cells = {("pi", "filed"): cell()}
    never = rb.blend_table(cells, YEAR, math.inf, math.inf).loc[("pi", "filed")]
    today_ended, today_recovered = bp.stage_model("pi", "filed", YEAR)
    assert (never["ended"], never["recovered"]) == (today_ended, today_recovered)
    data = rb.blend_table(cells, YEAR, 0, 0).loc[("pi", "filed")]
    assert data["ended"] == pytest.approx(0.6) and data["recovered"] == pytest.approx(0.9)


def test_blend_by_hand():
    # timing: n = 10, k = 10, so Z = 0.5; recovery: n = 4, k = 12, so Z = 0.25
    row = rb.blend_table({("pi", "filed"): cell()}, YEAR, 10, 12).loc[("pi", "filed")]
    today_ended, today_recovered = bp.stage_model("pi", "filed", YEAR)
    assert (row["z_timing"], row["z_recovery"]) == (0.5, 0.25)
    assert row["ended"] == pytest.approx(0.5 * 0.6 + 0.5 * today_ended)
    assert row["recovered"] == pytest.approx(0.25 * 0.9 + 0.75 * today_recovered)


def test_cells_without_enough_data_keep_todays_figures():
    short = {("pi", "filed"): cell(months=11, recovery=None)}  # data stops before 12 months; nothing ended
    table = rb.blend_table(short, YEAR, 0, 0)
    assert len(table) == 9  # every case type and stage, with or without data
    for key, row in table.iterrows():
        assert (row["ended"], row["recovered"]) == bp.stage_model(*key, YEAR)
        assert row["z_timing"] == row["z_recovery"] == 0


def test_cases_get_their_own_cells_figures():
    cells = {("pi", "filed"): cell(open_at_12=0.4), ("pi", "discovery"): cell(stage="discovery", open_at_12=0.8)}
    cases = pd.DataFrame({"case_type": ["pi", "pi", "mass_tort"], "stage": ["discovery", "filed", "filed"]},
                         index=[7, 3, 5])
    chances = rb.blended(cases, rb.blend_table(cells, YEAR, 0, 0))
    assert chances.index.tolist() == [7, 3, 5]
    assert chances["ended"].tolist()[:2] == pytest.approx([0.2, 0.6])
    assert chances.loc[5, "ended"] == bp.stage_model("mass_tort", "filed", YEAR)[0]


def test_recovery_evidence_counts_only_cases_with_a_known_outcome():
    cases = pd.DataFrame({"days_left": [50, 60, 70, 400], "ended": [True, True, False, False],
                          "recovered": [1, 0, np.nan, np.nan], "group": ["a", "b", "c", "d"]})
    measured = pc.measure(cases, "pi", "filed")
    assert (measured.effective_groups, measured.recovery_groups) == (4, 2)


# ---------- choosing k ----------

def test_scored_cases():
    d = rb.Dated(bp.SETTINGS[0], pd.DataFrame(), pd.DataFrame(
        {"status": ["ended", "moved", "open", "ended"], "recovered": [1.0, np.nan, np.nan, 0.0]}), {})
    keep, y = rb.scored("timing", d)
    assert keep.tolist() == [0, 2, 3] and y.tolist() == [1, 0, 1]  # transfers left out
    keep, y = rb.scored("recovery", d)
    assert keep.tolist() == [0, 3] and y.tolist() == [1, 0]  # only cases that ended


def test_average_gives_each_case_type_and_date_equal_weight():
    scores = pd.DataFrame({"part": "timing", "k": 5.0, "freeze": ["2023", "2023", "2024", "2024", "2024"],
                           "case_type": ["pi", "mass_tort", "pi", "mass_tort", "class_action"],
                           "brier": [0.1, 0.3, 0.2, 0.2, 0.5]})
    # 2023: (0.1 + 0.3) / 2 = 0.2; 2024: (0.2 + 0.2 + 0.5) / 3 = 0.3; then (0.2 + 0.3) / 2
    assert rb.average_by_k(scores)["average"].iloc[0] == pytest.approx(0.25)


@pytest.mark.parametrize(("scores", "chosen"), [
    ({0: 0.30, 10: 0.20, 40: 0.25, math.inf: 0.40}, 10),  # a clear best
    ({0: 0.30, 10: 0.200, 40: 0.2019, math.inf: 0.40}, 40),  # within 1%: the larger k
    ({0: 0.30, 10: 0.200, 40: 0.2021, math.inf: 0.40}, 10),  # just over 1%
    ({0: 0.30, 10: 0.21, math.inf: 0.20}, math.inf),  # "never" counts as the largest
])
def test_choose_k(scores, chosen):
    averages = pd.DataFrame({"part": "timing", "k": list(scores), "average": list(scores.values())})
    assert rb.choose_k(averages, "timing") == chosen


# ---------- the whole run, on invented cases ----------

@pytest.fixture(scope="module")
def invented():
    return rb.invented_cases(n=20_000, seed=3)


def test_choosing_k_uses_nothing_after_2025_09_30(invented):
    """Scramble everything after the last outcome k is scored on: k and its scores stay the same."""
    def ks(public):
        return rb.k_scores([rb.gather(public, s) for s in rb.CHOOSE_ON])

    scrambled = bp.scramble_future(invented, pd.Timestamp("2025-09-30"), seed=9)
    pd.testing.assert_frame_equal(ks(invented), ks(scrambled))


def test_run_on_invented_cases(invented):
    result = rb.run(invented, plan_check=False)
    assert result["k_timing"] in rb.K_VALUES and result["k_recovery"] in rb.K_VALUES
    head = result["scores"][result["scores"]["check"].eq("headline")]
    assert set(head["test"]) == {"Test 10", "Test 11"}
    judged = head[head["verdict"].notna()]
    assert set(judged["predictor"]) == {"blend"} and "all" not in set(judged["scope"])  # all cases decides nothing
    assert len(judged) == 6  # three case types, two parts
    assert set(result["scores"]["check"]) == {"headline", "24 months from 2024"}
    assert len(result["cells"]) == 9


def test_real_run_writes_once_and_rehearsal_stays_out(invented, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(bp, "load_public_cases", lambda path: invented)
    monkeypatch.setattr(rb, "HERE", tmp_path / "repo" / "validation")
    monkeypatch.setattr(rb.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(rb, "TEST", bp.Setting(rb.TEST.freeze, 12, len(bp.to_predict(
        bp.freeze(invented, rb.TEST.freeze), rb.TEST))))

    assert rb.main(["--rehearsal"]) == 0
    assert not (tmp_path / "repo").exists()
    assert "REHEARSAL" in (tmp_path / "recalibration_rehearsal" / "docs" / "recalibration.md").read_text()

    assert rb.main([]) == 0
    text = (tmp_path / "repo" / "docs" / "recalibration.md").read_text()
    assert "REHEARSAL" not in text and "not funder-vetted" in text and "nan" not in text
    for name in ("k", "scores", "cells"):
        assert (tmp_path / "repo" / "validation" / "output" / f"recalibration_{name}.csv").exists()
    assert (tmp_path / "repo" / "docs" / "images" / "recalibration_k.png").stat().st_size > 10_000
    assert rb.main([]) == 1  # the plan allows one real run
    assert "dated addendum" in capsys.readouterr().out
