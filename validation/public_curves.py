"""Recalibration, step 2: real timing curves and recovery rates from the public cases.

Run from the repository root to check the cells against the plan:

    python validation/public_curves.py

It prints case and group counts only, never a curve or a recovery rate: those are
first used in step 3, when k is chosen.

The app asks "this case is at this stage today, how long is left?", so the data is asked
the same thing. On each past September 30, take the cases open that day, give each a
stage by its age, and follow it to its end or to the last day of data.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

import backtest_predictors as bp  # also puts api/ on the path, for the engine imports below
import numpy as np
import pandas as pd
from compare_assumptions import COHORT_START, MONTH_DAYS

from engine.comparables import kaplan_meier, share_open_at
from engine.curves import MONTHS, effective_groups

DATA_END = pd.Timestamp("2026-09-30")
STAGES = ("filed", "discovery", "settlement_talks")

# Cases and effective groups with data to DATA_END, from the plan and its first addendum
PLAN_SIZES = {
    ("class_action", "filed"): (20_799, 14.4), ("class_action", "discovery"): (5_934, 18.0),
    ("class_action", "settlement_talks"): (2_064, 16.9),
    ("pi", "filed"): (57_585, 39.2), ("pi", "discovery"): (17_163, 21.8), ("pi", "settlement_talks"): (5_942, 5.8),
    ("mass_tort", "filed"): (201_477, 4.4), ("mass_tort", "discovery"): (125_727, 4.1),
    ("mass_tort", "settlement_talks"): (57_771, 5.7),
}


def snapshot_dates(data_end: pd.Timestamp) -> list[pd.Timestamp]:
    """The same day in earlier years, oldest first, as far back as the file holds cases."""
    dates = []
    day = data_end - pd.DateOffset(years=1)
    while day > COHORT_START:
        dates.append(day)
        day -= pd.DateOffset(years=1)
    return dates[::-1]


def stacked_cases(public: pd.DataFrame, data_end: pd.Timestamp) -> pd.DataFrame:
    """Every case open on each snapshot date: its stage that day, and what happened next.

    Only what was known on data_end is used. Within a cell each case is used once, at its
    first snapshot there, so no case counts twice as evidence for the same figure.
    """
    known = bp.freeze(public, data_end)
    end = bp.end_dates(known)
    parts = []
    for day in snapshot_dates(data_end):
        open_then = known[(known["filed"] <= day) & (end > day)]
        age_months = (day - open_then["filed"]).dt.days / MONTH_DAYS
        in_mdl = open_then["mdl_docket"].notna()
        parts.append(pd.DataFrame({
            "case": open_then.index,
            "case_type": open_then["case_type"].to_numpy(),
            "stage": bp.stage_for_age(age_months).to_numpy(),
            "group": ("MDL " + open_then["mdl_docket"]).where(in_mdl, "court " + open_then["district"]).to_numpy(),
            "days_left": (end[open_then.index] - day).dt.days.to_numpy(),
            "ended": open_then["resolved"].eq(1).to_numpy(dtype=bool),  # transfers count as "at least this long"
            "recovered": open_then["recovered"].astype(float).to_numpy(),
        }))
    if not parts:
        raise ValueError("the data must run for at least a year past the first snapshot date")
    return pd.concat(parts, ignore_index=True).drop_duplicates(["case", "stage"], keep="first", ignore_index=True)


@dataclass(frozen=True)
class Cell:
    """What the court data shows for one case type at one stage."""

    case_type: str
    stage: str
    observed: tuple[float, ...]  # share still open after 0, 1, 2, ... months, as far as the data goes
    recovery: float | None  # among the cases that ended; None if none did
    cases: int
    ended: int
    groups: int
    effective_groups: float
    recovery_groups: float = 0.0  # effective groups among the cases that ended with a known outcome


def measure(cases: pd.DataFrame, case_type: str, stage: str) -> Cell:
    """One cell's Kaplan-Meier curve, recovery rate and amount of independent evidence."""
    days, ended = cases["days_left"].to_numpy(dtype=float), cases["ended"].to_numpy(dtype=bool)
    times, share = kaplan_meier(days, ended)
    # month m ends on this day, rounded down so that a full year of follow-up (365 days) reaches month 12
    month_ends = np.floor(np.arange(MONTHS + 1) * MONTH_DAYS)
    month_ends = month_ends[month_ends <= days.max()]
    recovered = cases.loc[ended, "recovered"].dropna()
    judged = cases.loc[recovered.index, "group"]
    return Cell(
        case_type=case_type, stage=stage,
        observed=tuple(share_open_at(times, share, d) for d in month_ends),
        recovery=float(recovered.mean()) if len(recovered) else None,
        cases=len(cases), ended=int(ended.sum()), groups=int(cases["group"].nunique()),
        effective_groups=effective_groups(cases["group"]),
        recovery_groups=effective_groups(judged),
    )


def public_cells(public: pd.DataFrame, data_end: pd.Timestamp) -> dict[tuple[str, str], Cell]:
    """Every cell that has data, keyed by (case type, stage). A missing cell keeps its original assumption."""
    stacked = stacked_cases(public, data_end)
    return {key: measure(cases, *key) for key, cases in stacked.groupby(["case_type", "stage"])}


def main() -> int:
    cells = public_cells(bp.load_public_cases(bp.PUBLIC_CASES), DATA_END)
    print(f"data to {DATA_END.date()}, snapshots on "
          + ", ".join(str(d.date()) for d in snapshot_dates(DATA_END)))
    for key, (plan_cases, plan_groups) in PLAN_SIZES.items():
        cell = cells[key]
        if (cell.cases, round(cell.effective_groups, 1)) != (plan_cases, plan_groups):
            raise AssertionError(f"{key}: {cell.cases:,} cases and {cell.effective_groups:.1f} effective groups, "
                                 f"but the plan says {plan_cases:,} and {plan_groups}")
        print(f"  {cell.case_type:13}{cell.stage:17} {cell.cases:>8,} cases  {cell.groups:>4} groups  "
              f"{cell.effective_groups:>5.1f} effective  {len(cell.observed) - 1:>3} months of data")
    print("all nine cells match the plan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
