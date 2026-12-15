"""Comparable public cases: find the federal cases most like a case and project it from them.

The public cases are validation/output/public_cases.csv.gz (written by
validation/export_public_cases.py): one row per federal case filed from October
2021, followed to September 2026, with no names. For a case of a given type and
age this module:

1. finds comparable cases, from the most specific match to the broadest
   (same MDL; same nature of suit and court; same nature of suit; same case type),
   stopping at the first with at least MIN_AT_RISK cases still open at this age;
2. projects the case from those cases only (Kaplan-Meier from the case's age:
   time left, chance of ending within 1, 2 and 3 years), with recovery and
   outcomes among the comparables that ended after reaching this age;
3. says how old the case is compared with comparable cases still open today.

Everything here is pure: a DataFrame in, numbers out. Loading the file is the
one exception (load_public_cases).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from engine.inputs import CaseInput
from engine.public_scenarios import years_from_median
from engine.simulation import DURATION_SIGMA
from engine.transition import StageOutlook

MIN_AT_RISK = 200  # comparables still open at the case's age needed to stop widening the match
MIN_RELIABLE = 30  # a figure resting on fewer cases than this is shown, but marked "few cases"
HORIZONS = (12, 24, 36)  # months ahead
CURVE_STEP = 1.0  # months between points on the projected curve
TYPES = {"case_type": str, "nos": "Int64", "district": str, "mdl_docket": str, "origin": "Int64", "pro_se": str,
         "followed_months": float, "resolved": int, "paper_closure": int, "recovered": "Int64", "outcome": str}


def load_public_cases(path: Path) -> pd.DataFrame:
    """The exported public cases, with the right types (MDL numbers stay text)."""
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: run validation/export_public_cases.py first")
    return pd.read_csv(path, dtype=TYPES, parse_dates=["filed"])


@dataclass(frozen=True)
class CaseProfile:
    """What is known about the case being compared."""

    case_type: str  # pi, class_action or mass_tort
    age_months: float  # months since filing
    nos: int | None = None  # nature of suit code
    district: str | None = None  # court code, as in validation/district_names.csv
    mdl_docket: str | None = None  # MDL number, e.g. "2885"


@dataclass(frozen=True)
class Match:
    level: str  # "mdl", "nos_court", "nos" or "case_type"
    description: str  # in words, for the screen
    cases: pd.DataFrame  # every comparable case
    at_risk: int  # of those, still open at the case's age


@dataclass(frozen=True)
class Projection:
    at_risk: int  # comparables still open at the case's age
    ended_after: int  # of those, how many then ended in court
    median_months_left: float | None  # None: fewer than half ended within the follow-up
    follow_up_months: float  # the longest time a comparable was followed past this age
    end_within: dict[int, float | None]  # months ahead -> chance of ending by then (None: past the follow-up)
    curve: list[tuple[float, float]]  # (months ahead, share still open)
    recovery: float | None  # among comparables that ended after this age
    recovery_cases: int
    outcomes: dict[str, float]  # how those comparables ended, as shares
    age_percentile: float | None  # share of comparables still open today that are younger than this case


def _docket(value: str | None) -> str | None:
    return None if value is None or str(value).strip() == "" else str(value).strip().lstrip("0")


def _at_risk(cases: pd.DataFrame, age: float) -> pd.DataFrame:
    """Comparables followed past this age: still in court when they were this old."""
    return cases[cases["followed_months"] > age]


def find_comparables(public: pd.DataFrame, case: CaseProfile, min_at_risk: int = MIN_AT_RISK) -> Match:
    """The most specific match with at least min_at_risk cases still open at the case's age.

    If even the whole case type has fewer, the case type is used anyway and the
    small count is shown, so the reader can judge.
    """
    same_type = public["case_type"].eq(case.case_type)
    docket = _docket(case.mdl_docket)
    steps: list[tuple[str, str, pd.Series]] = []
    if docket:
        steps.append(("mdl", f"cases in MDL {docket}", public["mdl_docket"].eq(docket).fillna(False)))
    if case.nos is not None and case.district:
        steps.append(("nos_court", f"nature of suit {case.nos} in court {case.district}",
                      same_type & public["nos"].eq(case.nos).fillna(False) & public["district"].eq(case.district)))
    if case.nos is not None:
        steps.append(("nos", f"nature of suit {case.nos}, any court",
                      same_type & public["nos"].eq(case.nos).fillna(False)))
    steps.append(("case_type", f"all {case.case_type.replace('_', ' ')} cases", same_type))
    for level, description, mask in steps:
        cases = public[mask.to_numpy(dtype=bool)]
        at_risk = len(_at_risk(cases, case.age_months))
        if at_risk >= min_at_risk or level == "case_type":
            return Match(level, description, cases, at_risk)
    raise AssertionError("unreachable: the case-type step always returns")


def kaplan_meier(months: np.ndarray, ended: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Share still open just after each time an ending happened. Cases not ended count
    as "at least this long" (censored)."""
    months, ended = np.asarray(months, float), np.asarray(ended, bool)
    order = np.argsort(months, kind="stable")
    months, ended = months[order], ended[order]
    times = np.unique(months[ended])
    if times.size == 0:
        return np.array([0.0]), np.array([1.0])
    at_risk = len(months) - np.searchsorted(months, times, side="left")
    events = np.searchsorted(months[ended], times, side="right") - np.searchsorted(months[ended], times, side="left")
    share = np.cumprod(1 - events / at_risk)
    return np.concatenate([[0.0], times]), np.concatenate([[1.0], share])


def share_open_at(times: np.ndarray, share: np.ndarray, t: float) -> float:
    return float(share[np.searchsorted(times, t, side="right") - 1])


def project(match: Match, case: CaseProfile, include_paper_closures: bool = True) -> Projection:
    """The case's outlook from its comparables, starting at its own age.

    include_paper_closures=False counts stays and statistical closings as still
    open, as in the sensitivity check.
    """
    cases = match.cases
    ended_flag = cases["resolved"].astype(bool)
    if not include_paper_closures:
        ended_flag &= ~cases["paper_closure"].astype(bool)
    risk = _at_risk(cases, case.age_months)
    left = (risk["followed_months"] - case.age_months).to_numpy()
    ended = ended_flag[risk.index].to_numpy()
    times, share = kaplan_meier(left, ended)
    follow_up = float(left.max()) if left.size else 0.0
    below = np.nonzero(share <= 0.5)[0]
    end_within = {h: (round(1 - share_open_at(times, share, h), 4) if h <= follow_up else None) for h in HORIZONS}
    grid = np.arange(0, min(follow_up, 60.0) + CURVE_STEP, CURVE_STEP)
    after = risk[ended]
    recovered = after["recovered"].dropna()
    still_open = cases[~cases["resolved"].astype(bool) & cases["outcome"].eq("still open")]
    return Projection(
        at_risk=len(risk),
        ended_after=int(ended.sum()),
        median_months_left=round(float(times[below[0]]), 1) if below.size else None,
        follow_up_months=round(follow_up, 1),
        end_within=end_within,
        curve=[(float(g), round(share_open_at(times, share, g), 4)) for g in grid],
        recovery=round(float(recovered.mean()), 4) if len(recovered) else None,
        recovery_cases=len(recovered),
        outcomes={k: round(float(v), 4) for k, v in after["outcome"].value_counts(normalize=True).items()},
        age_percentile=(round(float((still_open["followed_months"] < case.age_months).mean()), 4)
                        if len(still_open) else None),
    )


# ---------- valuing the case from its comparables ----------

@dataclass(frozen=True)
class FixedOutlook:
    """A TransitionModel with one answer, so engine.valuation can value a case from its comparables."""

    probability: Decimal
    years_remaining: Decimal

    def outlook(self, case: CaseInput) -> StageOutlook:
        return StageOutlook(probability=self.probability, years_remaining=self.years_remaining)


def comparable_outlook(p: Projection) -> tuple[FixedOutlook, bool] | None:
    """The comparables' chance and timing as a model's outlook, and whether the timing is
    only a lower bound (fewer than half ended within the data, so the follow-up is used).

    Timing uses the same conversion as Analysis C: a median becomes the model's mean
    with the model's own spread. None when no comparable ended after this age.
    """
    if p.recovery is None:
        return None
    months, at_least = ((p.median_months_left, False) if p.median_months_left is not None
                        else (p.follow_up_months, True))
    outlook = FixedOutlook(Decimal(str(p.recovery)).quantize(Decimal("0.0001")),
                           years_from_median(Decimal(str(months))))
    return outlook, at_least


def lognormal_open(mean_years: Decimal, months_ahead: float) -> float:
    """The model's share of cases still open after this many months (lognormal timing, the
    model's spread), for drawing its curve beside the comparables'."""
    if months_ahead <= 0:
        return 1.0
    sigma = DURATION_SIGMA
    mu = math.log(float(mean_years) * 12) - sigma**2 / 2
    return round(1 - NormalDist().cdf((math.log(months_ahead) - mu) / sigma), 4)
