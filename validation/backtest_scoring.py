"""Backtest, step 2: score predicted chances against what happened (docs/backtest_plan.md).

Only arithmetic lives here: arrays of predictions and outcomes in, scores out. Nothing
in this file reads the case data, so every function can be checked on small hand-made
examples (api/tests/test_backtest_scoring.py).

Words used below:
    predicted  the chance a predictor gave each case, 0 to 1
    happened   what actually happened to each case, 1 (yes) or 0 (no)
    benchmark  the one-average-for-every-case predictor the others must beat
    group      the MDL (or court) a case belongs to; cases in a group end together
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

# Settings and pass marks, from the plan. They do not change after results are seen.
N_BINS = 10
LOG_LOSS_LIMIT = 0.001  # predictions are held to 0.1% .. 99.9% for log loss only
N_RESAMPLES = 2_000
SEED = 42
MAX_CALIBRATION_GAP = 0.10


def _check(predicted, happened) -> tuple[np.ndarray, np.ndarray]:
    """Both as float arrays, or an error: bad input must stop the run, not skew a score."""
    p, y = np.asarray(predicted, dtype=float), np.asarray(happened, dtype=float)
    if p.ndim != 1 or p.shape != y.shape:
        raise ValueError("predicted and happened must be two lists of the same length")
    if p.size == 0:
        raise ValueError("there are no cases to score")
    if not np.all((p >= 0) & (p <= 1)):  # also catches missing values (NaN)
        raise ValueError("every prediction must be between 0 and 1")
    if not np.all((y == 0) | (y == 1)):
        raise ValueError("every outcome must be 0 or 1")
    return p, y


# ---------- scores ----------

def brier_score(predicted, happened) -> float:
    """Average of (predicted - happened) squared. 0 is perfect; lower is better."""
    p, y = _check(predicted, happened)
    return float(np.mean((p - y) ** 2))


def brier_skill(score: float, benchmark_score: float) -> float | None:
    """1 - score / benchmark: above 0 beats the benchmark, 0 ties, below 0 is worse.

    None when the benchmark is perfect (a score of 0), since nothing can be divided by 0.
    """
    return None if benchmark_score == 0 else 1 - score / benchmark_score


def log_loss(predicted, happened, limit: float = LOG_LOSS_LIMIT) -> float:
    """Average of -log(the chance given to what actually happened). Lower is better."""
    p, y = _check(predicted, happened)
    p = np.clip(p, limit, 1 - limit)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


# ---------- calibration ----------

def calibration_table(predicted, happened, n_bins: int = N_BINS) -> pd.DataFrame:
    """One row per bin that has cases: average prediction, share that happened, and the gap.

    A prediction exactly on an edge goes in the bin above it (0.10 is in 10-20%), except
    1.0, which stays in the last bin.
    """
    p, y = _check(predicted, happened)
    edges = np.arange(n_bins + 1) / n_bins
    which = np.digitize(p, edges[1:-1])  # 0 for the first bin, n_bins - 1 for the last
    rows = []
    for b in range(n_bins):
        inside = which == b
        if inside.any():
            mean_p, share = float(p[inside].mean()), float(y[inside].mean())
            rows.append({"bin_low": float(edges[b]), "bin_high": float(edges[b + 1]), "cases": int(inside.sum()),
                         "predicted": mean_p, "actual": share, "gap": abs(mean_p - share)})
    return pd.DataFrame(rows)


def calibration_gap(table: pd.DataFrame) -> float:
    """Average gap across bins, each bin counting by its number of cases."""
    return float(np.average(table["gap"], weights=table["cases"]))


# ---------- 95% ranges ----------

@dataclass(frozen=True)
class Range:
    low: float
    high: float


@dataclass(frozen=True)
class Comparison:
    """One predictor's Brier score beside the benchmark's, on the same cases."""

    brier: float
    brier_range: Range
    difference: float  # predictor - benchmark: below 0 is better than the benchmark
    difference_range: Range
    skill: float | None


def compare_with_benchmark(
    predictions: Mapping[str, np.ndarray],
    happened,
    groups,
    benchmark: str = "benchmark",
    n_resamples: int = N_RESAMPLES,
    seed: int = SEED,
) -> dict[str, Comparison]:
    """Score every predictor, with 95% ranges from a cluster bootstrap.

    Each resample draws whole groups at random with replacement, as many as there are,
    then rescores every predictor on that same draw. A Brier score is total squared
    error / number of cases, so each group is boiled down to those two numbers once and
    a resample only adds them up. This gives the same answer as copying the cases around.
    """
    if benchmark not in predictions:
        raise ValueError(f"predictions must include {benchmark!r}")
    names = list(predictions)
    checked = [_check(predictions[name], happened) for name in names]
    y = checked[0][1]
    if len(groups) != y.size:
        raise ValueError("groups must have one entry per case")
    codes, labels = pd.factorize(np.asarray(groups, dtype=object))  # -1 marks a missing group
    if (codes < 0).any():
        raise ValueError("every case needs a group")
    n_groups = len(labels)
    if n_groups < 2:
        raise ValueError("a 95% range needs at least two groups")

    cases = np.bincount(codes, minlength=n_groups).astype(float)
    errors = np.column_stack([np.bincount(codes, weights=(p - y) ** 2, minlength=n_groups) for p, _ in checked])

    # times_drawn[r, g]: how many times resample r drew group g (each row adds up to n_groups)
    rng = np.random.default_rng(seed)
    times_drawn = rng.multinomial(n_groups, np.full(n_groups, 1 / n_groups), size=n_resamples).astype(float)
    resampled = (times_drawn @ errors) / (times_drawn @ cases)[:, None]  # one row per resample, one column per name

    actual = errors.sum(axis=0) / cases.sum()
    base = names.index(benchmark)
    return {
        name: Comparison(
            brier=float(actual[i]),
            brier_range=_middle_95(resampled[:, i]),
            difference=float(actual[i] - actual[base]),
            difference_range=_middle_95(resampled[:, i] - resampled[:, base]),
            skill=brier_skill(float(actual[i]), float(actual[base])),
        )
        for i, name in enumerate(names)
    }


def _middle_95(values: np.ndarray) -> Range:
    low, high = np.percentile(values, [2.5, 97.5])
    return Range(float(low), float(high))


# ---------- pass marks ----------

def beats_benchmark(difference_range: Range) -> str:
    """Mark 1: "pass" if the whole range is below 0, "miss" if it is all above, else "tie"."""
    if difference_range.high < 0:
        return "pass"
    return "miss" if difference_range.low > 0 else "tie"


def is_calibrated(gap: float) -> str:
    """Mark 2: "pass" when the calibration gap is 10 percentage points or less."""
    return "pass" if gap <= MAX_CALIBRATION_GAP else "miss"
