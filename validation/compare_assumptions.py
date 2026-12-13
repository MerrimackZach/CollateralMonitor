"""Compare the model's filed-stage assumptions with federal cases (the FJC IDB).

Run from the repository root (after extract_idb.py):

    python validation/compare_assumptions.py

Follows docs/public_data_validation_plan.md exactly. Writes:
    docs/public_data_validation.md               the results, test by test
    validation/output/validation_results.csv     one row per case type and test
    validation/output/km_curves.csv              share of cases still open by age, per group

Time to resolution uses the Kaplan-Meier estimate: follow every case filed from
fiscal 2022 on; a case still open on 2026-09-30, or one that left the court by
transfer or remand, counts as "at least this long" (censored) instead of
ended. Chance of recovery is a range from how terminated cases ended.
"""

from __future__ import annotations

import sys
from datetime import date
from math import exp, log
from pathlib import Path
from statistics import NormalDist

import pandas as pd

HERE = Path(__file__).resolve().parent
DOC = HERE.parent / "docs" / "public_data_validation.md"
RESULTS = HERE / "output" / "validation_results.csv"
CURVES = HERE / "output" / "km_curves.csv"

# The model's filed-stage assumptions (api/engine/transition.py) and timing spread
# (api/engine/simulation.py). A test checks these match the engine.
MODEL = {  # case type: (probability of recovery, mean years to resolution)
    "pi": (0.65, 2.0),
    "class_action": (0.45, 4.0),
    "mass_tort": (0.55, 5.0),
}
SIGMA = 0.5

COHORT_START = pd.Timestamp("2021-10-01")  # first day of fiscal 2022
AS_OF = pd.Timestamp("2026-09-30")  # pending records are as of this date
MONTH_DAYS = 365.25 / 12
TRANSFER_CODES = {0, 1, 10, 11}  # DISP: transferred or remanded, so not resolved in this court
LOW_DISP = {13, 5}  # settled, consent judgment
PLAINTIFF_JUDGMENT = {1, 3}  # JUDGMENT: for plaintiff, for both
VOLUNTARY = 12

# Pass marks, from the plan
MEDIAN_RATIO = (0.5, 1.5)
THREE_YEAR_POINTS = 0.15
RECOVERY_SLACK = 0.05


# ---------- model side ----------

def model_median_months(mean_years: float, sigma: float = SIGMA) -> float:
    """Median of a lognormal whose mean is mean_years: mean * exp(-sigma^2 / 2), in months."""
    return 12 * mean_years * exp(-sigma**2 / 2)


def model_share_open(mean_years: float, years: float = 3.0, sigma: float = SIGMA) -> float:
    """Share of lognormal resolution times longer than `years`."""
    mu = log(mean_years) - sigma**2 / 2
    return 1 - NormalDist().cdf((log(years) - mu) / sigma)


# ---------- Kaplan-Meier ----------

def kaplan_meier(months: pd.Series, ended: pd.Series) -> pd.DataFrame:
    """Share still open after each event time.

    At each time t with d cases ending among n still being followed, the share
    open is multiplied by (1 - d/n). Cases censored at t are still counted at
    t and drop out afterwards (the usual convention).
    """
    data = pd.DataFrame({"months": months.astype(float), "ended": ended.astype(bool)}).dropna()
    at_risk = len(data)
    share = 1.0
    rows = [{"months": 0.0, "share_open": 1.0, "at_risk": at_risk}]
    for t, group in data.groupby("months", sort=True):
        d = int(group["ended"].sum())
        if d:
            share *= 1 - d / at_risk
            rows.append({"months": float(t), "share_open": share, "at_risk": at_risk})
        at_risk -= len(group)
    return pd.DataFrame(rows)


def km_median(curve: pd.DataFrame) -> float | None:
    """First time the share open is 50% or less; None if it never gets there."""
    reached = curve[curve["share_open"] <= 0.5]
    return None if reached.empty else float(reached["months"].iloc[0])


def km_share_open_at(curve: pd.DataFrame, months: float) -> float:
    """Share still open at a given age (the step function's value)."""
    return float(curve[curve["months"] <= months]["share_open"].iloc[-1])


# ---------- public side ----------

def cohort(df: pd.DataFrame, censored_codes: frozenset[int] | set[int] = frozenset(TRANSFER_CODES)) -> pd.DataFrame:
    """Cases in C-5 scope filed from fiscal 2022 on, with months followed and whether they ended.

    Cases ending with a DISP code in `censored_codes` (transfers and remands by default)
    count as "at least this long" instead of resolved.
    """
    c = df[df["in_c5"] & (df["filed"] >= COHORT_START)].copy()
    censored = c["terminated"] & c["disp"].isin(censored_codes)
    c["resolved"] = c["terminated"] & ~censored & c["months"].notna()
    open_months = (AS_OF - c["filed"]).dt.days / MONTH_DAYS
    c["followed_months"] = c["months"].where(c["terminated"], open_months)
    return c[c["followed_months"].notna()]


def groups(c: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The public group matched to each model case type (see the plan)."""
    return {
        "pi": c[c["case_group"].eq("personal injury") & ~c["mdl"] & ~c["class_action"]],
        "class_action": c[c["class_action"] & ~c["mdl"]],
        "mass_tort": c[c["case_group"].eq("product liability") & c["mdl"]],
    }


def recovery_range(g: pd.DataFrame) -> tuple[float, float, int]:
    """(low, high, cases) from resolved cases: low = settled, consent or plaintiff judgment;
    high adds voluntary dismissals."""
    done = g[g["resolved"]]
    if done.empty:
        return float("nan"), float("nan"), 0
    low = done["disp"].isin(LOW_DISP) | done["judgment"].isin(PLAINTIFF_JUDGMENT)
    high = low | done["disp"].eq(VOLUNTARY)
    return float(low.mean()), float(high.mean()), len(done)


# ---------- the tests ----------

def evaluate(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Run both tests for every case type. Returns (results, curves, notes)."""
    c = cohort(df)
    results, curves, notes = [], [], {}
    for case_type, g in groups(c).items():
        prob, mean_years = MODEL[case_type]
        curve = kaplan_meier(g["followed_months"], g["resolved"])
        curves.append(curve.assign(case_type=case_type))
        follow_up = float(g["followed_months"].max()) if len(g) else 0.0

        public_median = km_median(curve)
        model_median = model_median_months(mean_years)
        if public_median is None:
            median_pass = model_median > follow_up
            ratio = None
        else:
            ratio = model_median / public_median
            median_pass = MEDIAN_RATIO[0] <= ratio <= MEDIAN_RATIO[1]

        public_open3 = km_share_open_at(curve, 36.0)
        model_open3 = model_share_open(mean_years)
        open3_pass = abs(model_open3 - public_open3) <= THREE_YEAR_POINTS

        low, high, resolved_n = recovery_range(g)
        recovery_pass = (low - RECOVERY_SLACK) <= prob <= (high + RECOVERY_SLACK) if resolved_n else None

        results.append({
            "case_type": case_type, "cases": len(g), "resolved": int(g["resolved"].sum()),
            "follow_up_months": round(follow_up, 1),
            "model_median_months": round(model_median, 1),
            "public_median_months": None if public_median is None else round(public_median, 1),
            "median_ratio": None if ratio is None else round(ratio, 2), "median_pass": median_pass,
            "model_open_3y": round(model_open3, 3), "public_open_3y": round(public_open3, 3),
            "open_3y_pass": open3_pass,
            "model_recovery": prob, "public_recovery_low": round(low, 3), "public_recovery_high": round(high, 3),
            "recovery_cases": resolved_n, "recovery_pass": recovery_pass,
        })
        if case_type == "mass_tort" and len(g):
            notes["mass_tort_top_mdls"] = g["mdl_docket"].fillna("(no docket number)").value_counts(
                normalize=True).head(3).round(3).to_dict()
    return pd.DataFrame(results), pd.concat(curves, ignore_index=True), notes


# ---------- write-up ----------

def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def _missing(x) -> bool:
    return x is None or pd.isna(x)


def _verdict(passed: bool | None) -> str:
    if _missing(passed):
        return "not measurable"
    return "pass" if passed else "**miss**"


def describe_misses(results: pd.DataFrame) -> list[str]:
    """One sentence per miss, with its size and direction."""
    lines = []
    for _, r in results.iterrows():
        t = r["case_type"]
        if not r["median_pass"]:
            if _missing(r["public_median_months"]):
                lines.append(f"- `{t}` median: public median is beyond {r['follow_up_months']} months of follow-up, "
                             f"but the model's is {r['model_median_months']} months.")
            else:
                way = "slower" if r["median_ratio"] > 1 else "faster"
                lines.append(f"- `{t}` median: the model is {way} than federal cases "
                             f"({r['model_median_months']} vs {r['public_median_months']} months, "
                             f"{r['median_ratio']}x).")
        if not r["open_3y_pass"]:
            way = "more" if r["model_open_3y"] > r["public_open_3y"] else "fewer"
            lines.append(f"- `{t}` three years: the model leaves {way} cases open "
                         f"({_pct(r['model_open_3y'])} vs {_pct(r['public_open_3y'])}).")
        if not _missing(r["recovery_pass"]) and not r["recovery_pass"]:
            way = "above" if r["model_recovery"] > r["public_recovery_high"] else "below"
            lines.append(f"- `{t}` recovery: the model's {_pct(r['model_recovery'])} is {way} the public range "
                         f"({_pct(r['public_recovery_low'])} to {_pct(r['public_recovery_high'])}).")
    return lines or ["- None: every assumption is inside its pass mark."]


def write_markdown(results: pd.DataFrame, notes: dict, path: Path = DOC, today: date | None = None) -> None:
    lines = [
        "# Public-data validation: results",
        "",
        f"Generated by `python validation/compare_assumptions.py` on {(today or date.today()).isoformat()}, "
        "following `docs/public_data_validation_plan.md` (committed before this script). Model values are "
        "for a case at the **filed** stage. Public values: federal cases in the FJC Integrated Database "
        "filed from 2021-10-01, followed to 2026-09-30.",
        "",
        "## Test 1: time to resolution (Kaplan–Meier)",
        "",
        "| Case type | Cases (resolved) | Model median | Public median | Ratio | Result | Model open at 3 years | "
        "Public open at 3 years | Result |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for _, r in results.iterrows():
        public = (f"> {r['follow_up_months']} mo" if _missing(r["public_median_months"])
                  else f"{r['public_median_months']} mo")
        ratio = "n/a" if _missing(r["median_ratio"]) else f"{r['median_ratio']}x"
        lines.append(
            f"| `{r['case_type']}` | {r['cases']:,} ({r['resolved']:,}) | {r['model_median_months']} mo | {public} | "
            f"{ratio} | {_verdict(r['median_pass'])} | {_pct(r['model_open_3y'])} | {_pct(r['public_open_3y'])} | "
            f"{_verdict(r['open_3y_pass'])} |"
        )
    lines += [
        "",
        f"Pass marks: model median between {MEDIAN_RATIO[0]}x and {MEDIAN_RATIO[1]}x the public median; share "
        f"open at 3 years within {round(100 * THREE_YEAR_POINTS)} percentage points.",
        "",
        "## Test 2: chance of recovery",
        "",
        "| Case type | Resolved cases | Model | Public range (low to high) | Result |",
        "|---|---|---|---|---|",
    ]
    for _, r in results.iterrows():
        public = ("n/a" if not r["recovery_cases"]
                  else f"{_pct(r['public_recovery_low'])} to {_pct(r['public_recovery_high'])}")
        lines.append(
            f"| `{r['case_type']}` | {r['recovery_cases']:,} | {_pct(r['model_recovery'])} | {public} | "
            f"{_verdict(r['recovery_pass'])} |"
        )
    lines += [
        "",
        "Low = settled, consent judgment or judgment for the plaintiff; high adds voluntary dismissals. Pass "
        f"mark: inside the range widened by {round(100 * RECOVERY_SLACK)} points each side.",
        "",
        "## Misses, with size and direction",
        "",
        *describe_misses(results),
        "",
        "No assumption is changed here; whether to change `docs/assumptions.md` is a separate decision.",
    ]
    if "mass_tort_top_mdls" in notes:
        top = ", ".join(f"{k} {_pct(v)}" for k, v in notes["mass_tort_top_mdls"].items())
        lines += ["", f"Mass-tort group mix (largest MDL docket numbers by share of cases): {top}."]
    lines += [
        "",
        "## Reading these results",
        "",
        "- A pass means plausible for federal cases, not right for a funded portfolio.",
        "- Selection bias: lenders fund cases they judged strong, so funded cases should recover more often "
        "than the public range suggests, and may resolve at a different speed.",
        "- Federal courts only; state-court cases are not in the IDB.",
        "- Five-year window: long-running groups may not reach their median inside it.",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main(slim: Path | None = None, today: date | None = None) -> int:
    import idb_analysis  # same folder

    slim = slim or idb_analysis.SOURCE
    if not slim.exists():
        print(f"{slim} not found: run validation/extract_idb.py first")
        return 1
    results, curves, notes = evaluate(idb_analysis.load(slim))
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(RESULTS, index=False, lineterminator="\n")
    curves.round({"months": 2, "share_open": 4}).to_csv(CURVES, index=False, lineterminator="\n")
    write_markdown(results, notes, DOC, today=today)
    cols = ["case_type", "cases", "model_median_months", "public_median_months", "median_pass",
            "model_open_3y", "public_open_3y", "open_3y_pass", "model_recovery", "public_recovery_low",
            "public_recovery_high", "recovery_pass"]
    print(results[cols].to_string(index=False))
    print(f"\nwrote docs/{DOC.name}, {RESULTS.name}, {CURVES.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
