"""The numbers and sentences for the model study PDF (assumption ranges + the synthetic firm study).

Everything here is worked out from the study's saved files (docs/firm_study/) and from the demo firms'
assumption-range runs, so the report stays true if the study is rerun. app/model_study_pdf.py only lays
it out. No database here: gather_demo_ranges in app/model_study_pdf.py reads the demo firms.
"""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.firm_study import FirmRow, RangesSummary, ranges_summary, read_rows
from engine.firm_analysis import Effect

# The study's saved files. FIRM_STUDY_DIR overrides it (the API container mounts them elsewhere).
STUDY_DIR = Path(os.getenv("FIRM_STUDY_DIR") or Path(__file__).resolve().parents[2] / "docs" / "firm_study")
WATCH = 0.05

FEATURE_LABEL = {
    "log_cases": "Size (log of case count)",
    "class_action_share": "Class actions' share",
    "mass_tort_share": "Mass torts' share",
    "largest_case_share": "Largest case's share",
    "top_state_share": "Largest state's share",
    "top_mdl_share": "Largest MDL's share",
    "maturity_months": "Months to maturity",
    "utilization": "Utilization",
    "value_weighted_years": "Expected years to resolution",
}
RESULT_LABEL = {"breach": "breach chance", "shortfall": "shortfall chance", "p10_to_loan": "P10 / loan",
                "ranges_change": "change from assumption ranges"}


@dataclass(frozen=True)
class RunFigures:
    """One simulation run, as the report shows it."""

    mean: float
    p10: float
    p90: float
    shortfall: float
    breach: float
    breach_low: float
    breach_high: float


@dataclass(frozen=True)
class DemoRanges:
    """One demo firm under the assumption-range settings of docs/assumption_ranges_plan.md."""

    name: str
    loan: float
    point: RunFigures
    ranges: RunFigures
    own: RunFigures  # each case draws its own range
    kappa_5: RunFigures
    kappa_30: RunFigures
    sigma_quarter: RunFigures  # sigma 0.25 with kappa 10


@dataclass(frozen=True)
class Study:
    firms: list[FirmRow]
    effects: list[Effect]
    ranges: RangesSummary

    def effect(self, result: str, feature: str) -> Effect:
        return next(e for e in self.effects if e.result == result and e.feature == feature)

    def for_result(self, result: str) -> list[Effect]:
        """Largest standardized coefficient first."""
        return sorted((e for e in self.effects if e.result == result), key=lambda e: -abs(e.coefficient))


def read_effects(path: Path) -> list[Effect]:
    with path.open() as fh:
        return [Effect(r["result"], r["feature"], *(float(r[k]) for k in (
            "spearman", "spearman_low", "spearman_high", "coefficient", "coefficient_low", "coefficient_high")))
                for r in csv.DictReader(fh)]


def missing(folder: Path = STUDY_DIR) -> list[str]:
    return [name for name in ("firms.csv", "analysis.csv") if not (folder / name).exists()]


def load_study(folder: Path = STUDY_DIR) -> Study:
    firms = read_rows(folder / "firms.csv")
    return Study(firms, read_effects(folder / "analysis.csv"), ranges_summary(firms))


def pct(v: float, places: int = 1) -> str:
    return f"{v * 100:.{places}f}%"


def pts(v: float) -> str:
    """A change in a probability, in percentage points."""
    return f"{v * 100:+.1f} pts"


@dataclass(frozen=True)
class Group:
    label: str
    firms: int
    watch_share: float
    median_breach: float


def groups(study: Study) -> list[tuple[str, list[Group]]]:
    """The firms split three ways by size, by largest case and by class-action share."""
    def cut(rows: list[FirmRow], label: str) -> Group:
        return Group(label, len(rows), sum(r.watch for r in rows) / len(rows) if rows else 0.0,
                     float(np.median([r.breach for r in rows])) if rows else 0.0)

    f = study.firms
    return [
        ("Size", [cut([r for r in f if r.n_cases < 50], "20 to 49 cases"),
                  cut([r for r in f if 50 <= r.n_cases < 150], "50 to 149 cases"),
                  cut([r for r in f if r.n_cases >= 150], "150 or more cases")]),
        ("Largest case", [cut([r for r in f if r.largest_case_share < 0.10], "under 10% of value"),
                          cut([r for r in f if 0.10 <= r.largest_case_share < 0.20], "10% to 20%"),
                          cut([r for r in f if r.largest_case_share >= 0.20], "20% or more")]),
        ("Class actions", [cut([r for r in f if r.class_action_share == 0], "none"),
                           cut([r for r in f if 0 < r.class_action_share < 0.5], "under half of value"),
                           cut([r for r in f if r.class_action_share >= 0.5], "half of value or more")]),
    ]


@dataclass(frozen=True)
class Card:
    question: str
    answer: str
    meaning: str


def _verdict_phrase(e: Effect) -> str:
    return {"raises": "raises it", "lowers": "lowers it", "explained by other features": "is explained by "
            "other features", "no clear effect": "has no clear effect"}[e.verdict]


def summary_cards(study: Study, demo: list[DemoRanges]) -> list[Card]:
    f = study.firms
    watch = sum(r.watch for r in f)
    top = [e for e in study.for_result("breach") if e.drives][:3]
    g = dict((name, rows) for name, rows in groups(study))
    big_case, small_case = g["Largest case"][2], g["Largest case"][0]
    ca = study.effect("breach", "class_action_share")
    lc = study.effect("breach", "largest_case_share")
    mat = study.effect("breach", "maturity_months")
    state = study.effect("breach", "top_state_share")
    r = study.ranges
    widen = [d for d in demo if d.ranges.p90 - d.ranges.p10 > d.point.p90 - d.point.p10]
    return [
        Card("What drives a portfolio's breach risk?",
             f"Across {len(f)} synthetic firms the alert would warn for {watch} ({pct(watch / len(f), 0)}). Holding "
             "the other features fixed, the strongest drivers are "
             + ", ".join(f"{FEATURE_LABEL[e.feature].lower()} ({e.verdict})" for e in top) + ". "
             f"{pct(big_case.watch_share, 0)} of firms whose largest case is 20% or more of value would be warned, "
             f"against {pct(small_case.watch_share, 0)} under 10%.",
             "Lumpiness is the risk: watch how much of a portfolio a few cases decide, and how slow it is."),
        Card("Do class actions matter in themselves?",
             f"Alone, class-action share correlates {ca.spearman:+.2f} with breach risk. Holding the largest case "
             f"and size fixed, it {_verdict_phrase(ca)}, while the largest case's share {_verdict_phrase(lc)}.",
             "Class actions matter because they are the biggest single fees. Single-case concentration is "
             "what to limit, whatever the case type."),
        Card("What do the lending rules absorb?",
             f"Every study loan is sized on its borrowing base. Months to maturity {_verdict_phrase(mat)} on "
             f"breach risk, and the largest state's share {_verdict_phrase(state)}: a short maturity or a "
             "capped state shrinks the borrowing base, so the loan is smaller from the start.",
             "Rules applied when a loan is sized price those risks in. Loans set some other way, like the demo "
             "firms Alpha and Bravo, can still carry them."),
        Card("What if the assumptions themselves are wrong?",
             f"Drawing the table values from ranges widened outcomes for {len(widen)} of {len(demo)} demo firms. "
             f"Across the study, breach chances rose for {r.raised} firms (median {pts(r.median_change)}); "
             + (f"all {r.above_half}" if r.lowered_above_half == r.above_half else
                f"{r.lowered_above_half} of the {r.above_half}")
             + f" firms starting at 50% or more fell, and {r.watch_ranges_crossing} firms crossed the 5% warning line.",
             "Uncertainty pushes outcomes to the extremes: a likely breach becomes less certain, an unlikely one "
             "more likely. Errors shared across many cases are what matter."),
    ]


def findings(study: Study, demo: list[DemoRanges]) -> list[str]:
    f = study.firms
    breach = np.array([r.breach for r in f])
    out = [f"{len(f)} firms: median breach chance {pct(float(np.median(breach)))}; a quarter above "
           f"{pct(float(np.percentile(breach, 75)))}; {int((breach >= 0.5).sum())} above 50%. "
           f"{sum(r.shortfall == 0 for r in f)} firms never end worth less than their loan in any simulated future."]
    for d in demo:
        out.append(f"{d.name}: breach chance {pct(d.point.breach)} with table values, {pct(d.ranges.breach)} with "
                   f"assumption ranges, {pct(d.own.breach)} when each case draws its own range.")
    return out


EXPECTATIONS = [  # written in docs/firm_study_plan.md before the study ran
    ("class_action_share", "raises", "Class-action share raises breach risk"),
    ("largest_case_share", "raises", "The largest case's share raises it"),
    ("maturity_months", "lowers", "A shorter maturity raises it (more months lowers it)"),
    ("utilization", "raises", "Higher utilization raises it"),
    ("log_cases", "lowers", "Size lowers it"),
]


def expectations(study: Study) -> list[tuple[str, str, bool]]:
    """(expectation, what happened, whether it held) for the plan's written expectations."""
    out = []
    for feature, expected, text in EXPECTATIONS:
        e = study.effect("breach", feature)
        out.append((text, e.verdict, e.verdict == expected))
    return out


CAVEATS = [
    "Every firm is synthetic, built by the demo generator: its stage mix, fee ranges and timing. The study shows "
    "what those assumptions imply across many portfolios, not what real firms look like.",
    "The 300-firm study uses assumption version 1, so every figure can be pinned by a test. The demo firms' "
    "assumption-range figures use the version in force when the report was generated.",
    "Assumption-range settings (kappa 10, sigma 0.5) are judgment informed by the backtest, not fitted; the "
    "sensitivity table shows how much they matter.",
    "The regression is linear on probabilities between 0 and 1, so its coefficients are average effects. The "
    "Spearman correlations don't depend on that.",
    "Decision support, not a prediction and not legal advice.",
]

GLOSSARY = [
    ("Breach chance", "The share of simulated futures in which counted collateral, after the concentration caps, "
     "falls below the minimum coverage ratio times the loan."),
    ("Shortfall chance", "The share of futures in which the portfolio ends worth less than the loan."),
    ("P10", "The value that 1 in 10 simulated futures falls below: bad but plausible."),
    ("Utilization", "How much of the borrowing base is lent."),
    ("Assumption ranges", "Each future draws its own win chance (a Beta distribution around the table value) and "
     "duration multiplier for every case type and stage, shared by every case in that cell."),
    ("Kappa", "How many cases of evidence a table win chance is treated as resting on; larger means narrower."),
    ("Spearman correlation", "The correlation of ranks, from -1 to +1: does one go up when the other does?"),
    ("Standardized coefficient", "How much a result moves for a one-standard-deviation change in a feature, "
     "holding the other features fixed."),
    ("Bootstrap", "Resample the firms with replacement 2,000 times and redo the analysis; the middle 95% of the "
     "answers is the 95% range."),
]
