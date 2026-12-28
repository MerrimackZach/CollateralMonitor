"""The firm study's analysis (engine/firm_analysis.py, app/firm_study.py): checked on data with known answers."""
import csv
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from app import firm_study as fs
from engine.firm_analysis import (
    Effect,
    analyze,
    ranks,
    spearman,
    standardized_coefficients,
)
from engine.transition import LookupTransitionModel

COMMITTED = Path(__file__).resolve().parents[2] / "docs" / "firm_study" / "firms.csv"


def test_ranks_share_ties():
    assert list(ranks(np.array([10, 30, 20, 20]))) == [1.0, 4.0, 2.5, 2.5]


def test_spearman_by_hand():
    x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    assert spearman(x, x**3) == pytest.approx(1.0)  # any steady rise counts, not only a straight line
    assert spearman(x, -np.exp(x)) == pytest.approx(-1.0)
    assert spearman(x, np.array([2.0, 1.0, 4.0, 3.0, 5.0])) == pytest.approx(0.8)  # 1 - 6*4/(5*24)
    assert spearman(x, np.ones(5)) == 0.0


def test_regression_recovers_known_effects():
    """y = 3 + 2*a - 1*b (+ noise), with a and b correlated: the coefficients come back, per standard deviation."""
    rng = np.random.default_rng(1)
    a = rng.normal(0, 2, 5_000)
    b = 0.5 * a + rng.normal(0, 1, 5_000)
    c = np.full(5_000, 7.0)  # doesn't vary: coefficient 0
    y = 3 + 2 * a - 1 * b + rng.normal(0, 0.1, 5_000)
    coef = standardized_coefficients(np.column_stack([a, b, c]), y)
    assert coef[0] == pytest.approx(2 * a.std(), rel=0.02)
    assert coef[1] == pytest.approx(-1 * b.std(), rel=0.02)
    assert coef[2] == 0.0


def test_bootstrap_ranges_and_verdicts():
    rng = np.random.default_rng(2)
    a, b, noise = rng.normal(size=300), rng.normal(size=300), rng.normal(size=300)
    copy = a + rng.normal(0, 0.05, 300)  # nearly the same as a: strong alone, nothing once a is in
    effects = {e.feature: e for e in analyze({"a": a, "b": b, "copy": copy}, {"y": a + 0.3 * noise}, n_boot=300)}
    assert effects["a"].drives and effects["a"].verdict == "raises"
    assert effects["a"].coefficient_low < effects["a"].coefficient < effects["a"].coefficient_high
    assert effects["b"].verdict == "no clear effect"
    assert effects["copy"].spearman > 0.9 and effects["copy"].verdict in ("explained by other features", "lowers",
                                                                           "raises")
    lower = Effect("y", "x", -0.5, -0.6, -0.4, -1.0, -1.5, -0.5)
    assert lower.drives and lower.verdict == "lowers"
    alone = Effect("y", "x", 0.5, 0.4, 0.6, 0.1, -0.1, 0.3)
    assert not alone.drives and alone.verdict == "explained by other features"


def test_same_answer_twice():
    rng = np.random.default_rng(3)
    data = {"a": rng.normal(size=50)}
    assert analyze(data, {"y": data["a"] * 2}, n_boot=50) == analyze(data, {"y": data["a"] * 2}, n_boot=50)


def row(breach, ranges, watch=False):
    return fs.FirmRow(0, 50, 0.0, 0.5, 0.5, 0.1, 0.3, 0.0, 30.0, 0.8, 2.0, 1.0, 1.0, 1.0, 2.0, 2.0, 0.0,
                      breach, breach, watch, "ok", ranges)


def test_ranges_summary_by_hand():
    rows = [row(0.01, 0.03), row(0.04, 0.06, True), row(0.2, 0.18), row(0.8, 0.6, True)]
    s = fs.ranges_summary(rows)
    assert (s.firms, s.raised, s.below_half, s.raised_below_half) == (4, 2, 3, 2)
    assert (s.above_half, s.lowered_above_half, s.watch_point) == (1, 1, 2)
    assert s.watch_ranges_crossing == 1  # 4% -> 6%
    assert s.median_change == pytest.approx(0.0)  # changes +0.02, +0.02, -0.02, -0.2


def test_features_and_results_read_the_row():
    r = replace(row(0.1, 0.15), n_cases=100)
    assert fs.FEATURES["log_cases"](r) == pytest.approx(np.log(100))
    assert fs.RESULTS["ranges_change"](r) == pytest.approx(0.05)
    assert "pi_share" not in fs.FEATURES  # the three shares add to 1: two say everything


def test_committed_csv_is_the_study():
    """The committed firms.csv is what the code produces: rebuild three firms and compare."""
    with COMMITTED.open() as fh:
        saved = list(csv.DictReader(fh))
    assert len(saved) == fs.N_FIRMS
    model = LookupTransitionModel()
    for i in (0, 150, 299):
        fresh = fs.measure(fs.build(i, model), model)
        assert int(saved[i]["n_cases"]) == fresh.n_cases
        for field in ("breach", "breach_ranges", "shortfall", "loan", "present_value"):
            assert float(saved[i][field]) == pytest.approx(getattr(fresh, field), abs=1e-5, rel=1e-9)


def test_analyze_only_from_the_saved_file(tmp_path, capsys):
    rows = fs.run_study(25, n_scenarios=500)
    path = tmp_path / "firms.csv"
    fs.write_rows(rows, path)
    fs.main(["--analyze", "--out", str(path), "--boot", "50"])
    with (tmp_path / "analysis.csv").open() as fh:
        effects = list(csv.DictReader(fh))
    assert len(effects) == len(fs.FEATURES) * len(fs.RESULTS)
    assert {e["verdict"] for e in effects} <= {"raises", "lowers", "explained by other features", "no clear effect"}
    assert "RangesSummary" in capsys.readouterr().out
