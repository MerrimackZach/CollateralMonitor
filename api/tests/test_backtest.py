"""Tests for validation/backtest.py and backtest_report.py, on made-up cases only."""

from datetime import date

import backtest as bt
import backtest_predictors as bp
import backtest_report as report
import numpy as np
import pandas as pd
import pytest
from test_backtest_predictors import YEAR, case, random_cases, table


def made_up(status: list[str], recovered: list[float], engine: list[float | None] | None = None):
    """Predictions and outcomes for a handful of cases: every predictor says 0.5, then 0.4."""
    n = len(status)
    predictions = pd.DataFrame({"case_type": "pi", "group": [f"court {i}" for i in range(n)]})
    for name in bt.PREDICTORS:
        predictions[f"{name}_ended"], predictions[f"{name}_recovered"] = 0.5, 0.4
    if engine is not None:
        predictions["engine_ended"] = pd.Series(engine, dtype=float)
    happened = pd.DataFrame({"status": status, "recovered": recovered, "paper_closure": False})
    return predictions, happened


# ---------- what happened ----------

def test_outcomes_by_the_end_of_the_window():
    public = table(
        case("2024-01-01", "2025-09-30", recovered=1),  # ends on the window's last day: counts
        case("2024-01-01", "2025-10-01", recovered=1),  # one day late: still open
        case("2024-01-01", None),
        case("2024-01-01", "2025-01-01", "transferred or remanded"),
        case("2024-01-01", "2026-01-01", "transferred or remanded"),  # moved after the window: open
        case("2024-01-01", "2025-01-01", "stayed or statistically closed", recovered=0),
    )
    found = bt.outcomes(public, public.index, YEAR)
    assert found["status"].tolist() == ["ended", "open", "open", "moved", "open", "ended"]
    assert found["paper_closure"].tolist() == [False] * 5 + [True]
    assert found["recovered"].notna().tolist() == [True, False, False, False, False, True]  # nothing leaks in late


# ---------- questions ----------

STATUS, RECOVERED = ["ended", "ended", "open", "moved"], [1, 0, np.nan, np.nan]


@pytest.mark.parametrize(("moved", "expected"), [
    ("leave out", [1, 1, 0]), ("not ended", [1, 1, 0, 0]), ("ended", [1, 1, 0, 1])])
def test_ending_question_and_transfers(moved, expected):
    assert bt.ask("ended", *made_up(STATUS, RECOVERED), moved).happened.tolist() == expected


def test_recovery_question_only_covers_cases_that_ended():
    q = bt.ask("recovered", *made_up(STATUS, RECOVERED))
    assert q.happened.tolist() == [1, 0] and q.predicted["stage"].tolist() == [0.4, 0.4]


def test_ended_in_a_recovery_multiplies_the_chances_and_covers_open_cases():
    q = bt.ask("recovery", *made_up(STATUS, RECOVERED))
    assert q.happened.tolist() == [1, 0, 0]
    assert q.predicted["stage"].tolist() == pytest.approx([0.2] * 3)  # 0.5 x 0.4


def test_engine_gaps_are_filled_with_the_benchmark_and_counted():
    q = bt.ask("ended", *made_up(STATUS[:3], RECOVERED[:3], engine=[0.9, None, 0.1]))
    assert q.predicted["engine"].tolist() == [0.9, 0.5, 0.1]
    assert q.answered.tolist() == [True, False, True]


# ---------- scoring ----------

def test_score_by_hand():
    predictions, happened = made_up(["ended", "open"] * 20, [1, np.nan] * 20, engine=[0.95, 0.05] * 20)
    scores, calibration = bt.score(bt.ask("ended", predictions, happened), {"check": "headline"})
    rows = pd.DataFrame(scores).set_index(["scope", "predictor"])
    assert rows.loc[("all", "benchmark"), "brier"] == pytest.approx(0.25)
    engine = rows.loc[("all", "engine")]
    assert engine["brier"] == pytest.approx(0.0025)  # 0.05 away from the truth every time
    assert (engine["beats_benchmark"], engine["calibrated"]) == ("pass", "pass")
    assert rows.loc[("all", "stage"), "beats_benchmark"] == "tie"  # the same numbers as the benchmark
    assert pd.isna(rows.loc[("all", "type_average"), "beats_benchmark"])  # no pass mark
    assert set(rows.index.get_level_values("scope")) == {"all", "pi"}  # no empty case types
    assert {c["predictor"] for c in calibration} == {*bt.PREDICTORS, bt.ENGINE_ONLY}


# ---------- the whole run ----------

@pytest.fixture
def small(monkeypatch, tmp_path):
    """The real script on 6,000 made-up cases, writing to a temporary folder."""
    public = random_cases()
    sizes = [bp.Setting(s.freeze, s.months, len(bp.to_predict(bp.freeze(public, s.freeze), s))) for s in bp.SETTINGS]
    new = dict(zip(bp.SETTINGS, sizes))
    monkeypatch.setattr(bp, "SETTINGS", tuple(sizes))
    monkeypatch.setattr(bt, "TESTS", {t: (kind, new[h], tuple(new[r] for r in repeats))
                                      for t, (kind, h, repeats) in bt.TESTS.items()})
    monkeypatch.setattr(bp, "check_engine", lambda *args, **kwargs: 0)  # has its own tests
    monkeypatch.setattr(bp, "load_public_cases", lambda path: public)
    monkeypatch.setattr(bt, "HERE", tmp_path / "repo" / "validation")
    monkeypatch.setattr(bt.tempfile, "gettempdir", lambda: str(tmp_path))
    return tmp_path


def test_real_run_writes_everything_once(small, capsys):
    root = small / "repo"
    assert bt.main([]) == 0
    text = (root / "docs" / "backtest.md").read_text()
    assert "REHEARSAL" not in text and "not funder-vetted" in text and "nan" not in text
    for heading in ("Verdicts", "Test 7", "Test 8", "Test 9", "Repeats", "Sensitivity", "Cases scored"):
        assert f"## {heading}" in text
    for name in ("calibration", "difference"):
        assert (root / "docs" / "images" / f"backtest_{name}.png").stat().st_size > 10_000
    scores = pd.read_csv(root / "validation" / "output" / "backtest_scores.csv")
    assert set(scores["check"]) == {
        "headline", "repeat", "transfers count as not ended", "transfers count as ended", "without paper closures",
        "without the largest MDL", "ended in a recovery"}
    coverage = pd.read_csv(root / "validation" / "output" / "backtest_coverage.csv")
    assert (coverage["moved_court"] + coverage["ended"] + coverage["still_open"] == coverage["to_predict"]).all()

    assert bt.main([]) == 1  # the plan allows one real run
    assert "dated addendum" in capsys.readouterr().out


def test_rehearsal_is_marked_and_uses_no_real_ending(small, monkeypatch):
    public = random_cases()
    public.loc[public["resolved"].eq(1), "recovered"] = 1  # every real case recovers
    monkeypatch.setattr(bp, "load_public_cases", lambda path: public)
    assert bt.main(["--rehearsal"]) == 0
    assert not (small / "repo").exists()  # the repository is left alone
    folder = small / "backtest_rehearsal"
    assert "REHEARSAL" in (folder / "docs" / "backtest.md").read_text()
    scores = pd.read_csv(folder / "validation" / "output" / "backtest_scores.csv")
    benchmark = scores[scores["test"].eq("Test 9") & scores["predictor"].eq("benchmark")
                       & scores["check"].isin(["headline", "repeat"]) & scores["scope"].eq("all")]
    assert len(benchmark) == 3 and benchmark["predicted"].between(0.4, 0.6).all()  # real history would say 1


def test_made_up_endings_keep_the_real_dates():
    public = random_cases()
    fake = bt.make_believe(public)
    pd.testing.assert_series_equal(fake["followed_months"], public["followed_months"])  # case counts still match
    assert fake["outcome"].eq("still open").equals(public["outcome"].eq("still open"))
    assert not fake["recovered"].equals(public["recovered"])


# ---------- the verdict sentences ----------

def rows_for(predictor: str, check: str = "headline", beats: str = "pass", scope: str = "all",
             freeze: str = "2024-09-30", answered: float = 1.0, calibrated: str = "pass") -> list[dict]:
    return [{"check": check, "test": test, "freeze": freeze, "scope": scope, "predictor": predictor, "brier": 0.1,
             "benchmark_brier": 0.2, "predicted": 0.3, "happened": 0.35, "calibration_gap": 0.05,
             "beats_benchmark": beats, "calibrated": calibrated, "engine_answered": answered}
            for test in report.QUESTIONS]


def test_verdicts_name_the_exceptions():
    scores = pd.DataFrame(
        rows_for("stage") + rows_for("stage", scope="pi", beats="miss") + rows_for("stage", scope="mass_tort")
        + rows_for("stage", check="repeat", beats="tie", freeze="2025-09-30")
        + rows_for("stage", check="without the largest MDL", calibrated="miss")
        + rows_for("engine", answered=0.4))
    stage, engine = report.verdict_lines(scores)[:2]
    assert "beats the benchmark (Brier 0.1000 against 0.2000) and is calibrated (gap 5.0 points)" in stage
    assert "Different by type: personal injury (miss)." in stage and "mass torts" not in stage
    assert 'calibration verdict is not robust: it changes under "without the largest MDL"' in stage
    assert "benchmark verdict is not robust" not in stage
    assert "Not stable over time: the benchmark verdict differs from 2025-09-30" in stage
    assert "Limited coverage: it answered only 40% of cases itself" in engine and "Not stable" not in engine


def test_results_page_shows_todays_date(small, monkeypatch):
    class Day(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 17)

    monkeypatch.setattr(bt, "date", Day)
    bt.main([])
    assert "on 2026-12-17" in (small / "repo" / "docs" / "backtest.md").read_text()
