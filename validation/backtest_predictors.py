"""Backtest, step 3: go back to a freeze date and make the predictions (docs/backtest_plan.md).

Run from the repository root to check this step on the real file:

    python validation/backtest_predictors.py

It prints checks only (case counts, the leak test, and the fast engine against the
original). It never scores a prediction or shows how a case ended: that is step 4.

How the future is kept out: freeze() cuts every case back to the freeze date, and
predict() is only ever given its result. Nothing after the freeze date can reach a
predictor, because it is no longer in the table.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "api"))  # so the script finds the engine when run directly

from compare_assumptions import COHORT_START, MONTH_DAYS  # noqa: E402
from stages_recovery import STAGE_AGE_MONTHS  # noqa: E402

from engine.comparables import (  # noqa: E402
    MIN_AT_RISK,
    CaseProfile,
    find_comparables,
    load_public_cases,
    lognormal_open,
    project,
)
from engine.inputs import CaseInput  # noqa: E402
from engine.transition import LookupTransitionModel  # noqa: E402

PUBLIC_CASES = HERE / "output" / "public_cases.csv.gz"
STILL_OPEN = "still open"
CASE_TYPES = ("mass_tort", "pi", "class_action")


@dataclass(frozen=True)
class Setting:
    """One row of the plan's table: a freeze date and how far ahead to predict."""

    freeze: pd.Timestamp
    months: int
    plan_cases: int  # the number of cases the plan says this setting has

    @property
    def window_end(self) -> pd.Timestamp:
        return self.freeze + pd.DateOffset(months=self.months)

    @property
    def look_back(self) -> pd.Timestamp:
        return self.freeze - pd.DateOffset(months=self.months)


SETTINGS = (
    Setting(pd.Timestamp("2024-09-30"), 12, 122_851),
    Setting(pd.Timestamp("2024-09-30"), 24, 52_492),
    Setting(pd.Timestamp("2023-09-30"), 12, 102_870),
    Setting(pd.Timestamp("2025-09-30"), 12, 123_746),
)


# ---------- going back in time ----------

def end_dates(cases: pd.DataFrame) -> pd.Series:
    """The day each case ended, left the court, or was last seen open."""
    days = (cases["followed_months"] * MONTH_DAYS).round()  # the file stores months; this recovers whole days
    return cases["filed"] + pd.to_timedelta(days, unit="D")


def freeze(public: pd.DataFrame, when: pd.Timestamp) -> pd.DataFrame:
    """The public cases exactly as they stood on the freeze date.

    Cases filed later are removed. A case that ended later is turned back into an open
    one: follow-up stops on the freeze date and its ending is blanked.
    """
    frozen = public[public["filed"] <= when].copy()
    end = end_dates(frozen)
    later = end > when
    frozen["followed_months"] = (end.where(~later, when) - frozen["filed"]).dt.days / MONTH_DAYS
    frozen.loc[later, "resolved"] = 0
    frozen.loc[later, "paper_closure"] = 0
    frozen.loc[later, "recovered"] = pd.NA
    frozen.loc[later, "outcome"] = STILL_OPEN
    return frozen


def to_predict(frozen: pd.DataFrame, setting: Setting) -> pd.DataFrame:
    """The open cases to predict: age plus horizon must fit inside the history available."""
    history = (setting.freeze - COHORT_START).days / MONTH_DAYS
    fits = frozen["followed_months"] + setting.months <= history
    return frozen[frozen["outcome"].eq(STILL_OPEN) & fits]


# ---------- predictor 1: the stage model ----------

def stage_for_age(age_months: pd.Series) -> pd.Series:
    """Age stands in for stage: under 12 months filed, under 24 discovery, then settlement talks."""
    stage = pd.Series("filed", index=age_months.index, dtype=object)
    for name, start in STAGE_AGE_MONTHS.items():  # discovery at 12, then settlement_talks at 24
        stage[age_months >= start] = name
    return stage


def stage_model(case_type: str, stage: str, months: int) -> tuple[float, float]:
    """(chance of ending within `months`, chance of recovery) from the app's own assumptions."""
    case = CaseInput(case_type=case_type, stage=stage, filed_date=date(2024, 1, 1),
                     projected_fee=Decimal(1), jurisdiction="")  # only type and stage matter here
    outlook = LookupTransitionModel().outlook(case)
    return 1 - lognormal_open(outlook.years_remaining, months), float(outlook.probability)


# ---------- predictor 2: the benchmark ----------

@dataclass(frozen=True)
class Average:
    ended: float  # share of the look-back's cases that ended within the horizon
    recovered: float  # share of those that recovered
    cases: int


def look_back_average(frozen: pd.DataFrame, setting: Setting, paper_closures: bool = True) -> Average:
    """Go back one more horizon: of the cases open then, what share had ended by the freeze date?

    Cases that moved to another court in between are left out, as in the scores.
    paper_closures=False also leaves out stays and statistical closings (a sensitivity check).
    """
    open_then = frozen[(frozen["filed"] <= setting.look_back) & (end_dates(frozen) > setting.look_back)]
    ended = open_then["resolved"].eq(1)
    known = ended | open_then["outcome"].eq(STILL_OPEN)
    if not paper_closures:
        known &= open_then["paper_closure"].eq(0)
    done = open_then[known & ended]
    cases = int(known.sum())
    return Average(
        ended=len(done) / cases if cases else float("nan"),
        recovered=float(done["recovered"].astype(float).mean()) if len(done) else float("nan"),
        cases=cases,
    )


# ---------- predictor 3: the comparable-cases engine, in batches ----------

class Pool:
    """One group of comparable cases, counted by day, to answer for any age quickly.

    engine.comparables rebuilds its survival curve for every case it is asked about.
    Cases with the same matches share almost all of that work, so here each group is
    counted once. The arithmetic is the engine's, and check_engine() compares the two.
    """

    def __init__(self, cases: pd.DataFrame, paper_closures: bool = True):
        days = (cases["followed_months"] * MONTH_DAYS).round().to_numpy(dtype=int)
        ended = cases["resolved"].eq(1).to_numpy(dtype=bool)
        if not paper_closures:
            ended = ended & cases["paper_closure"].eq(0).to_numpy(dtype=bool)
        recovered = cases["recovered"].astype(float).to_numpy()
        judged = ended & ~np.isnan(recovered)
        size = int(days.max()) + 1
        self.last_day = size - 1
        self.endings = np.bincount(days[ended], minlength=size)
        # still_followed[d]: cases followed for d days or more (the engine's "at risk")
        self.still_followed = _from_day_on(np.bincount(days, minlength=size))
        self.outcomes_from = _from_day_on(np.bincount(days[judged], minlength=size))
        self.recoveries_from = _from_day_on(np.bincount(days[judged], weights=recovered[judged], minlength=size))

    def at_risk(self, age_days: int) -> int:
        """Cases followed past this age."""
        return int(self.still_followed[age_days + 1]) if age_days < self.last_day else 0

    def end_within(self, age_days: int, months: int) -> float | None:
        """Kaplan-Meier chance of ending in the next `months`; None past the follow-up."""
        if self.at_risk(age_days) == 0 or months > self.last_day / MONTH_DAYS - age_days / MONTH_DAYS:
            return None
        window = slice(age_days + 1, int(age_days + months * MONTH_DAYS) + 1)
        stay_open = np.cumprod(1 - self.endings[window] / self.still_followed[window])[-1]
        return round(1 - float(stay_open), 4)

    def recovery(self, age_days: int) -> float | None:
        """Share that recovered among cases that ended after this age."""
        if self.at_risk(age_days) == 0 or self.outcomes_from[age_days + 1] == 0:
            return None
        return round(float(self.recoveries_from[age_days + 1] / self.outcomes_from[age_days + 1]), 4)


def _from_day_on(per_day: np.ndarray) -> np.ndarray:
    """Running total from the last day backwards: how many on day d or later."""
    return per_day[::-1].cumsum()[::-1]


PROFILE = ["case_type", "nos", "district", "mdl_docket", "age_days"]


class BatchEngine:
    """find_comparables() and project() for many cases, using one Pool per group."""

    def __init__(self, frozen: pd.DataFrame, paper_closures: bool = True):
        def pools(keys: list[str]) -> dict[tuple, Pool]:
            return {key: Pool(group, paper_closures) for key, group in frozen.groupby(keys, dropna=True)}

        # the engine's four steps, most specific first
        self.steps = [(level, keys, pools(keys)) for level, keys in (
            ("mdl", ["mdl_docket"]),
            ("nos_court", ["case_type", "nos", "district"]),
            ("nos", ["case_type", "nos"]),
            ("case_type", ["case_type"]),
        )]

    def match(self, profile: dict) -> tuple[str, Pool]:
        """The first step with at least MIN_AT_RISK cases still open at this age."""
        for level, keys, pools in self.steps:
            values = tuple(profile[k] for k in keys)
            pool = None if any(pd.isna(v) for v in values) else pools.get(values)
            if level == "case_type" or (pool is not None and pool.at_risk(profile["age_days"]) >= MIN_AT_RISK):
                return level, pool
        raise AssertionError("unreachable: the case-type step always returns")

    def predict(self, cases: pd.DataFrame, months: int) -> pd.DataFrame:
        """Match level, chance of ending and recovery share for each case; blank where there is no answer."""
        wanted = cases.assign(age_days=_age_days(cases))[PROFILE]
        rows = []
        for profile in wanted.drop_duplicates().to_dict("records"):
            level, pool = self.match(profile)
            age = profile["age_days"]
            rows.append({**profile, "level": level, "ended": pool.end_within(age, months),
                         "recovered": pool.recovery(age)})
        answers = pd.DataFrame(rows).astype({"ended": float, "recovered": float})
        answers["nos"] = answers["nos"].astype("Int64")
        merged = wanted.merge(answers, on=PROFILE, how="left", validate="many_to_one")
        return merged[["level", "ended", "recovered"]].set_axis(cases.index)


def _age_days(cases: pd.DataFrame) -> pd.Series:
    return (cases["followed_months"] * MONTH_DAYS).round().astype(int)


# ---------- all predictions for one setting ----------

def predict(frozen: pd.DataFrame, setting: Setting, paper_closures: bool = True) -> pd.DataFrame:
    """Every predictor's two chances for every case to predict, one row per case.

    Takes the frozen table only. `group` is the MDL, or the court when there is none:
    the groups of the cluster bootstrap. Where the engine has no answer, engine_* is
    blank; the benchmark's number is filled in when scoring, so the gaps stay countable.
    """
    cases = to_predict(frozen, setting)
    out = pd.DataFrame({"case_type": cases["case_type"], "stage": stage_for_age(cases["followed_months"]),
                        "mdl_docket": cases["mdl_docket"]}, index=cases.index)
    out["group"] = ("MDL " + cases["mdl_docket"]).where(cases["mdl_docket"].notna(), "court " + cases["district"])

    everyone = look_back_average(frozen, setting, paper_closures)
    out["benchmark_ended"], out["benchmark_recovered"] = everyone.ended, everyone.recovered
    for case_type in CASE_TYPES:
        here = out["case_type"].eq(case_type)
        own = look_back_average(frozen[frozen["case_type"].eq(case_type)], setting, paper_closures)
        out.loc[here, "type_average_ended"] = own.ended
        out.loc[here, "type_average_recovered"] = own.recovered
        for stage in out.loc[here, "stage"].unique():
            rows = here & out["stage"].eq(stage)
            ended, recovered = stage_model(case_type, stage, setting.months)
            out.loc[rows, "stage_ended"], out.loc[rows, "stage_recovered"] = ended, recovered

    engine = BatchEngine(frozen, paper_closures).predict(cases, setting.months)
    out["engine_level"] = engine["level"]
    out["engine_ended"], out["engine_recovered"] = engine["ended"], engine["recovered"]
    return out


# ---------- checks ----------

def check_engine(frozen: pd.DataFrame, setting: Setting, predictions: pd.DataFrame,
                 sample: int = 500, seed: int = 42, paper_closures: bool = True) -> int:
    """Compare the batch engine with the original on a random sample; stop at any difference.

    Returns how many cases were compared.
    """
    chosen = predictions.sample(min(sample, len(predictions)), random_state=seed)
    for index, fast in chosen.iterrows():
        case = frozen.loc[index]
        profile = CaseProfile(
            case_type=case["case_type"], age_months=case["followed_months"],
            nos=None if pd.isna(case["nos"]) else int(case["nos"]),
            district=None if pd.isna(case["district"]) else case["district"],
            mdl_docket=None if pd.isna(case["mdl_docket"]) else case["mdl_docket"],
        )
        match = find_comparables(frozen, profile)
        slow = project(match, profile, include_paper_closures=paper_closures)
        pairs = [(fast["engine_ended"], slow.end_within[setting.months]), (fast["engine_recovered"], slow.recovery)]
        same = all(pd.isna(a) if b is None else a == b for a, b in pairs)
        if fast["engine_level"] != match.level or not same:
            raise AssertionError(f"case {index}: the batch engine gave {fast['engine_level']} {pairs[0][0]} "
                                 f"{pairs[1][0]}, the original {match.level} {pairs[0][1]} {pairs[1][1]}")
    return len(chosen)


def scramble_future(public: pd.DataFrame, when: pd.Timestamp, seed: int = 0) -> pd.DataFrame:
    """A copy of the cases with everything after `when` replaced by nonsense, for the leak test."""
    rng = np.random.default_rng(seed)
    fake = public.copy()
    later = ((end_dates(public) > when) & (public["filed"] <= when)).to_numpy()
    n = int(later.sum())
    known_days = (when - fake.loc[later, "filed"]).dt.days.to_numpy()
    fake.loc[later, "followed_months"] = (known_days + rng.integers(1, 3000, n)) / MONTH_DAYS
    fake.loc[later, "resolved"] = rng.integers(0, 2, n)
    fake.loc[later, "paper_closure"] = rng.integers(0, 2, n)
    fake.loc[later, "recovered"] = rng.integers(0, 2, n)
    fake.loc[later, "outcome"] = rng.choice(["settled", "trial verdict", "transferred or remanded"], n)
    return fake[(fake["filed"] <= when) | (rng.random(len(fake)) < 0.5)]  # drop half the cases filed later


def main() -> int:
    public = load_public_cases(PUBLIC_CASES)
    for setting in SETTINGS:
        frozen = freeze(public, setting.freeze)
        predictions = predict(frozen, setting)
        print(f"{setting.freeze.date()}, {setting.months} months ahead")
        if len(predictions) != setting.plan_cases:
            raise AssertionError(f"{len(predictions):,} cases to predict, but the plan says {setting.plan_cases:,}")
        print(f"  cases to predict match the plan: {len(predictions):,}")
        scrambled = predict(freeze(scramble_future(public, setting.freeze), setting.freeze), setting)
        pd.testing.assert_frame_equal(predictions, scrambled, check_exact=True)
        print("  leak test: scrambling the future changed no prediction")
        print(f"  batch engine matches the original on {check_engine(frozen, setting, predictions)} random cases")
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
