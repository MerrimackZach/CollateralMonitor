"""Tests for validation/backtest_scoring.py, on hand-made data only (docs/backtest_plan.md)."""

from math import log

import backtest_scoring as bs
import numpy as np
import pytest

# Three cases, small enough to check with a calculator.
PREDICTED = [0.8, 0.3, 0.6]
HAPPENED = [1, 0, 0]


# ---------- Brier score and skill ----------

def test_brier_matches_the_example_in_the_plan():
    # (0.8 - 1)^2 + (0.3 - 0)^2 + (0.6 - 0)^2 = 0.04 + 0.09 + 0.36 = 0.49, over 3 cases
    assert bs.brier_score(PREDICTED, HAPPENED) == pytest.approx(0.49 / 3)


def test_brier_landmarks():
    assert bs.brier_score([1, 0], [1, 0]) == 0  # certain and right
    assert bs.brier_score([1, 0], [0, 1]) == 1  # certain and wrong
    assert bs.brier_score([0.5, 0.5], [1, 0]) == 0.25  # a coin flip


def test_skill_is_positive_only_when_better_than_the_benchmark():
    assert bs.brier_skill(0.10, 0.20) == pytest.approx(0.5)
    assert bs.brier_skill(0.20, 0.20) == 0
    assert bs.brier_skill(0.30, 0.20) == pytest.approx(-0.5)
    assert bs.brier_skill(0.10, 0.0) is None


# ---------- log loss ----------

def test_log_loss_by_hand():
    # the chances given to what happened: 0.8, 1 - 0.3 and 1 - 0.6
    expected = -(log(0.8) + log(0.7) + log(0.4)) / 3
    assert bs.log_loss(PREDICTED, HAPPENED) == pytest.approx(expected)


def test_one_certain_mistake_is_costly_but_not_infinite():
    assert bs.log_loss([0.0], [1]) == pytest.approx(-log(0.001))
    assert bs.log_loss([1.0], [0]) == pytest.approx(-log(0.001))


# ---------- calibration ----------

def test_calibration_by_hand():
    # 10-20% bin: four cases given 15%, one happened (25%), so a gap of 10 points
    # 70-80% bin: one case given 70%, it happened (100%), so a gap of 30 points
    table = bs.calibration_table([0.15, 0.15, 0.15, 0.15, 0.7], [1, 0, 0, 0, 1])
    assert table["cases"].tolist() == [4, 1]
    assert table["bin_low"].tolist() == [0.1, 0.7]
    assert table["predicted"].tolist() == pytest.approx([0.15, 0.7])
    assert table["actual"].tolist() == pytest.approx([0.25, 1.0])
    # weighted by cases: (4 x 0.10 + 1 x 0.30) / 5 = 0.14, not the plain average 0.20
    assert bs.calibration_gap(table) == pytest.approx(0.14)


def test_every_bin_edge_goes_in_the_bin_above_and_one_stays_in_the_last():
    edges = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
    table = bs.calibration_table(edges, [0] * 11)
    assert table["cases"].tolist() == [1] * 9 + [2]


def test_a_perfectly_calibrated_average_can_still_predict_badly():
    # Everyone gets 50% and half happen: no calibration gap, yet a coin flip's Brier score.
    # This is why the plan has two pass marks and not one.
    p, y = [0.5] * 10, [1, 0] * 5
    assert bs.calibration_gap(bs.calibration_table(p, y)) == 0
    assert bs.brier_score(p, y) == 0.25


# ---------- 95% ranges ----------

def test_comparison_by_hand():
    result = bs.compare_with_benchmark({"benchmark": [0.5, 0.5, 0.5], "model": PREDICTED}, HAPPENED, ["a", "b", "c"])
    assert result["model"].brier == pytest.approx(0.49 / 3)
    assert result["benchmark"].brier == pytest.approx(0.25)
    assert result["model"].difference == pytest.approx(0.49 / 3 - 0.25)
    assert result["model"].skill == pytest.approx(1 - (0.49 / 3) / 0.25)


def test_the_benchmark_ties_itself_exactly():
    result = bs.compare_with_benchmark({"benchmark": PREDICTED}, HAPPENED, ["a", "b", "c"])
    assert result["benchmark"].difference_range == bs.Range(0.0, 0.0)
    assert bs.beats_benchmark(result["benchmark"].difference_range) == "tie"


def test_shortcut_gives_the_same_answer_as_copying_cases():
    """Rebuild every resample the slow way, case by case, from the same random draws."""
    rng = np.random.default_rng(7)
    groups = np.repeat(np.arange(6), [1, 2, 3, 5, 8, 13])  # groups of very different sizes
    y = rng.integers(0, 2, groups.size)
    model, base = rng.random(groups.size), np.full(groups.size, 0.4)
    fast = bs.compare_with_benchmark({"benchmark": base, "model": model}, y, groups, n_resamples=300, seed=3)

    draws = np.random.default_rng(3).multinomial(6, np.full(6, 1 / 6), size=300)
    scores, differences = [], []
    for times in draws:
        rows = np.concatenate([np.repeat(np.flatnonzero(groups == g), times[g]) for g in range(6)])
        scores.append(bs.brier_score(model[rows], y[rows]))
        differences.append(scores[-1] - bs.brier_score(base[rows], y[rows]))
    assert (fast["model"].brier_range.low, fast["model"].brier_range.high) == pytest.approx(
        tuple(np.percentile(scores, [2.5, 97.5])))
    assert (fast["model"].difference_range.low, fast["model"].difference_range.high) == pytest.approx(
        tuple(np.percentile(differences, [2.5, 97.5])))


def test_cases_that_end_together_widen_the_range():
    """40 groups of 25 cases, each group ending the same way, hold about 40 facts and not 1,000,
    so the range should be about sqrt(25) = 5 times wider than if the cases were independent."""
    y = np.repeat([1, 0] * 20, 25)
    predictions = {"benchmark": np.full(1000, 0.5), "model": np.full(1000, 0.3)}
    together = bs.compare_with_benchmark(predictions, y, np.repeat(np.arange(40), 25))["model"].brier_range
    separate = bs.compare_with_benchmark(predictions, y, np.arange(1000))["model"].brier_range
    ratio = (together.high - together.low) / (separate.high - separate.low)
    assert ratio == pytest.approx(5, rel=0.15)


def test_same_seed_same_ranges():
    args = ({"benchmark": [0.5] * 3, "model": PREDICTED}, HAPPENED, ["a", "b", "c"])
    assert bs.compare_with_benchmark(*args) == bs.compare_with_benchmark(*args)


# ---------- pass marks ----------

@pytest.mark.parametrize(("low", "high", "verdict"), [
    (-0.05, -0.01, "pass"),  # better in the whole range
    (-0.05, 0.01, "tie"),
    (-0.05, 0.0, "tie"),  # touching zero is not a win
    (0.0, 0.05, "tie"),
    (0.01, 0.05, "miss"),
])
def test_beats_benchmark(low, high, verdict):
    assert bs.beats_benchmark(bs.Range(low, high)) == verdict


def test_calibration_mark_includes_exactly_ten_points():
    assert bs.is_calibrated(0.10) == "pass"
    assert bs.is_calibrated(0.1001) == "miss"


def test_settings_match_the_plan():
    assert (bs.N_BINS, bs.N_RESAMPLES, bs.SEED) == (10, 2_000, 42)
    assert (bs.LOG_LOSS_LIMIT, bs.MAX_CALIBRATION_GAP) == (0.001, 0.10)


# ---------- bad input stops the run ----------

@pytest.mark.parametrize(("predicted", "happened"), [
    ([0.5, 0.5], [1]),  # different lengths
    ([], []),  # nothing to score
    ([1.2], [1]),  # not a chance
    ([float("nan")], [1]),  # a missing prediction
    ([0.5], [2]),  # not a yes or no
    ([0.5], [float("nan")]),  # a missing outcome
])
def test_bad_input_is_an_error(predicted, happened):
    for score in (bs.brier_score, bs.log_loss, bs.calibration_table):
        with pytest.raises(ValueError):
            score(predicted, happened)


def test_ranges_need_a_benchmark_and_two_real_groups():
    good = {"benchmark": [0.5, 0.5]}
    with pytest.raises(ValueError, match="include"):
        bs.compare_with_benchmark({"model": [0.5, 0.5]}, [1, 0], ["a", "b"])
    with pytest.raises(ValueError, match="at least two"):
        bs.compare_with_benchmark(good, [1, 0], ["a", "a"])
    with pytest.raises(ValueError, match="needs a group"):
        bs.compare_with_benchmark(good, [1, 0], ["a", None])
    with pytest.raises(ValueError, match="one entry per case"):
        bs.compare_with_benchmark(good, [1, 0], ["a"])
