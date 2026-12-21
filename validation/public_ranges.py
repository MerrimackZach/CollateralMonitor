"""Recalibration step 5c: how far the public data could be off, for the lending range.

docs/recalibration_plan.md, addendum 1 ("A lending range: safe, middle and aggressive").
Run from the repository root:

    python validation/public_ranges.py

For each cell, whole groups (an MDL, or a court for cases outside MDLs) are redrawn
1,000 times with replacement (seed 42), the same cluster bootstrap as the backtest. Each
redraw gives a recovery rate and a timing curve. The 10th and 90th percentiles of those
are the low and high ends of the public data. Writes validation/output/public_ranges.json,
which the app reads. Nothing here changes an assumption: the ends only widen the range.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import backtest_predictors as bp  # also puts api/ on the path
import numpy as np
import pandas as pd
import public_curves as pc
from compare_assumptions import MONTH_DAYS

from engine.curves import MONTHS, curve_from_data

OUTPUT = Path(__file__).resolve().parent / "output"
RANGES = OUTPUT / "public_ranges.json"
DRAWS = 1_000
SEED = 42
LOW, HIGH = 10, 90  # percentiles
DIGITS = 6


class CellCounts:
    """One cell's cases, counted per group and per day, so a redraw is just a weighted sum."""

    def __init__(self, cases: pd.DataFrame):
        groups, group_index = np.unique(cases["group"].to_numpy(), return_inverse=True)
        days = cases["days_left"].to_numpy(dtype=int)
        ended = cases["ended"].to_numpy(dtype=bool)
        self.groups = len(groups)
        size = (self.groups, days.max() + 1)
        self.leaving = np.zeros(size)  # cases whose follow-up stops on that day, ended or not
        self.ending = np.zeros(size)  # cases that ended on that day
        np.add.at(self.leaving, (group_index, days), 1)
        np.add.at(self.ending, (group_index[ended], days[ended]), 1)
        month_ends = np.floor(np.arange(MONTHS + 1) * MONTH_DAYS).astype(int)
        self.month_ends = month_ends[month_ends <= days.max()]  # as far as the data goes, as in pc.measure
        recovered = cases["recovered"].to_numpy(dtype=float)
        known = ended & ~np.isnan(recovered)
        self.judged = np.bincount(group_index[known], minlength=self.groups).astype(float)
        self.recoveries = np.bincount(group_index[known], weights=recovered[known], minlength=self.groups)

    def curves(self, weights: np.ndarray) -> np.ndarray:
        """Kaplan-Meier share still open at each month end, one row per set of group weights."""
        ending, leaving = weights @ self.ending, weights @ self.leaving
        at_risk = np.cumsum(leaving[:, ::-1], axis=1)[:, ::-1]  # still followed at the start of each day
        factor = 1 - np.divide(ending, at_risk, out=np.zeros_like(ending), where=at_risk > 0)
        return np.cumprod(factor, axis=1)[:, self.month_ends]

    def recovery(self, weights: np.ndarray) -> np.ndarray:
        judged = weights @ self.judged
        return np.divide(weights @ self.recoveries, judged, out=np.full_like(judged, np.nan), where=judged > 0)

    def redraws(self, draws: int, seed: int) -> np.ndarray:
        """How many times each group is picked in each redraw (each row sums to the number of groups)."""
        picks = np.random.default_rng(seed).integers(0, self.groups, size=(draws, self.groups))
        return np.stack([np.bincount(row, minlength=self.groups) for row in picks]).astype(float)


def cell_ends(cases: pd.DataFrame, draws: int = DRAWS, seed: int = SEED) -> dict:
    counts = CellCounts(cases)
    weights = counts.redraws(draws, seed)
    observed = counts.curves(weights)
    # Each redraw continued past the data with the same assumed tail as the proposal's curves
    full = np.array([curve_from_data(row).share_open for row in observed]) if observed.shape[1] > 12 else None
    recovery = counts.recovery(weights)
    recovery = recovery[~np.isnan(recovery)]
    out = {
        "groups": counts.groups, "data_months": int(observed.shape[1] - 1),
        "recovery_low": None, "recovery_high": None, "fast": None, "slow": None,
    }
    if recovery.size:
        low, high = np.percentile(recovery, [LOW, HIGH])
        out |= {"recovery_low": round(float(low), 4), "recovery_high": round(float(high), 4)}
    if full is not None:
        # Month by month: the 10th percentile of share still open is the fast end, the 90th the slow end.
        # A percentile of curves that never rise never rises either.
        fast, slow = np.percentile(full, [LOW, HIGH], axis=0)
        out |= {"fast": [round(float(v), DIGITS) for v in fast], "slow": [round(float(v), DIGITS) for v in slow]}
    return out


def build(public: pd.DataFrame, data_end: pd.Timestamp, draws: int = DRAWS, seed: int = SEED) -> dict:
    stacked = pc.stacked_cases(public, data_end)
    cells = [{"case_type": case_type, "stage": stage, **cell_ends(cases, draws, seed)}
             for (case_type, stage), cases in stacked.groupby(["case_type", "stage"])]
    return {"data_end": data_end.date().isoformat(), "draws": draws, "seed": seed,
            "percentiles": [LOW, HIGH], "cells": cells}


def main() -> int:
    ranges = build(bp.load_public_cases(bp.PUBLIC_CASES), pc.DATA_END)
    ranges["source_sha256"] = hashlib.sha256(bp.PUBLIC_CASES.read_bytes()).hexdigest()
    RANGES.write_text(json.dumps(ranges, indent=1) + "\n")
    print(f"{'case type':13}{'stage':17}{'recovery, low to high':>24}{'ends in 12 months, fast to slow':>34}")
    for c in ranges["cells"]:
        rec = "-" if c["recovery_low"] is None else f"{c['recovery_low']:.1%} to {c['recovery_high']:.1%}"
        t12 = "-" if c["fast"] is None else f"{1 - c['fast'][12]:.1%} to {1 - c['slow'][12]:.1%}"
        print(f"{c['case_type']:13}{c['stage']:17}{rec:>24}{t12:>34}")
    print(f"wrote {RANGES.relative_to(OUTPUT.parent.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
