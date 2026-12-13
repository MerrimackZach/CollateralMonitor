"""Part 2, Tests 5 and 6 (docs/public_data_validation_plan_2.md).

Test 5, later stages: the IDB has no stage field, so age stands in for stage.
Cases still open 12 months after filing stand in for "discovery", cases still
open at 24 months for "settlement_talks". Their remaining time to resolution
(Kaplan-Meier from that age on) is compared with the model's stage means.

Test 6, recovery narrowed: a voluntary dismissal more than 180 days after
filing counts as a likely settlement, an earlier one as abandonment or
refiling. The narrow estimate is part 1's lower bound plus late voluntary
dismissals. Also reported: the plaintiff win rate among cases decided by judgment.

Used by compare_part2.py, which writes the results.
"""

from __future__ import annotations

import compare_assumptions as ca
import pandas as pd

# Stage means in years (api/engine/transition.py; a test checks they match) and
# the age in months that stands in for each stage.
STAGE_YEARS = {
    "pi": {"discovery": 1.2, "settlement_talks": 0.5},
    "class_action": {"discovery": 2.5, "settlement_talks": 1.0},
    "mass_tort": {"discovery": 3.5, "settlement_talks": 1.5},
}
STAGE_AGE_MONTHS = {"discovery": 12.0, "settlement_talks": 24.0}

LATE_DAYS = 180  # a voluntary dismissal after this many days counts as a likely settlement
RECOVERY_POINTS = 0.10  # Test 6 pass mark
JUDGED = {1, 2, 3}  # JUDGMENT: plaintiff, defendant, both


def remaining_after(g: pd.DataFrame, age: float) -> tuple[pd.Series, pd.Series]:
    """Cases still open in court at `age` months, with their remaining months and whether they resolved.

    A case that ended or was transferred before `age` is not in this group.
    """
    still_open = g[g["followed_months"] > age]
    return still_open["followed_months"] - age, still_open["resolved"]


def stage_tests(cohort: pd.DataFrame) -> pd.DataFrame:
    """Test 5: one row per case type and stage."""
    rows = []
    for case_type, g in ca.groups(cohort).items():
        for stage, age in STAGE_AGE_MONTHS.items():
            months, ended = remaining_after(g, age)
            model_median = ca.model_median_months(STAGE_YEARS[case_type][stage])
            curve = ca.kaplan_meier(months, ended)
            public_median = ca.km_median(curve) if len(months) else None
            follow_up = float(months.max()) if len(months) else 0.0
            if not len(months):
                passed, ratio = None, None
            elif public_median is None:
                passed, ratio = model_median > follow_up, None
            else:
                ratio = model_median / public_median
                passed = ca.MEDIAN_RATIO[0] <= ratio <= ca.MEDIAN_RATIO[1]
            rows.append({
                "case_type": case_type, "stage": stage, "age_months": age,
                "cases_open_at_age": len(months), "resolved_after": int(ended.sum()),
                "follow_up_months": round(follow_up, 1),
                "model_median_months": round(model_median, 1),
                "public_median_months": None if public_median is None else round(public_median, 1),
                "median_ratio": None if ratio is None else round(ratio, 2),
                "stage_pass": passed,
            })
    return pd.DataFrame(rows)


def recovery_tests(cohort: pd.DataFrame) -> pd.DataFrame:
    """Test 6: one row per case type."""
    late_months = LATE_DAYS / ca.MONTH_DAYS
    rows = []
    for case_type, g in ca.groups(cohort).items():
        prob, _ = ca.MODEL[case_type]
        done = g[g["resolved"]]
        low = done["disp"].isin(ca.LOW_DISP) | done["judgment"].isin(ca.PLAINTIFF_JUDGMENT)
        voluntary = done["disp"].eq(ca.VOLUNTARY)
        late = voluntary & (done["months"] > late_months)
        narrow = low | late
        judged = done[done["judgment"].isin(JUDGED)]
        n = len(done)
        estimate = float(narrow.mean()) if n else float("nan")
        rows.append({
            "case_type": case_type, "resolved_cases": n,
            "low": round(float(low.mean()), 3) if n else None,
            "voluntary_early": int((voluntary & ~late).sum()), "voluntary_late": int(late.sum()),
            "narrow_estimate": round(estimate, 3) if n else None,
            "model_recovery": prob,
            "recovery_pass": abs(prob - estimate) <= RECOVERY_POINTS if n else None,
            "judged_cases": len(judged),
            "plaintiff_win_rate": round(float(judged["judgment"].isin(ca.PLAINTIFF_JUDGMENT).mean()), 3)
            if len(judged) else None,
        })
    return pd.DataFrame(rows)


def _missing(x) -> bool:
    return x is None or pd.isna(x)


def _verdict(passed) -> str:
    if _missing(passed):
        return "not measurable"
    return "pass" if passed else "**miss**"


def _pct(x) -> str:
    return "n/a" if _missing(x) else f"{100 * x:.1f}%"


def markdown(stages: pd.DataFrame, recovery: pd.DataFrame) -> list[str]:
    """The Test 5 and Test 6 sections of docs/public_data_validation_2.md."""
    lines = [
        "## Test 5: later stages (cases still open at 12 and 24 months)",
        "",
        "| Case type | Stage (age) | Cases still open | Model median remaining | Public median remaining | Ratio | Result |",
        "|---|---|---|---|---|---|---|",
    ]
    for _, r in stages.iterrows():
        public = (f"> {r['follow_up_months']} mo" if _missing(r["public_median_months"])
                  else f"{r['public_median_months']} mo")
        if not r["cases_open_at_age"]:
            public = "n/a"
        ratio = "n/a" if _missing(r["median_ratio"]) else f"{r['median_ratio']}x"
        lines.append(
            f"| `{r['case_type']}` | {r['stage']} ({int(r['age_months'])} mo) | {r['cases_open_at_age']:,} | "
            f"{r['model_median_months']} mo | {public} | {ratio} | {_verdict(r['stage_pass'])} |"
        )
    lines += [
        "",
        "Pass mark: model median within 0.5x to 1.5x the public median. Age stands in for stage because the IDB "
        "has no stage field; the remaining time counts from that age.",
        "",
        "## Test 6: recovery, narrowed",
        "",
        "| Case type | Resolved cases | Voluntary dismissals (early / late) | Narrow estimate | Model | Result | "
        "Plaintiff win rate when judged (cases) |",
        "|---|---|---|---|---|---|---|",
    ]
    for _, r in recovery.iterrows():
        win = ("n/a" if _missing(r["plaintiff_win_rate"])
               else f"{_pct(r['plaintiff_win_rate'])} ({r['judged_cases']:,})")
        lines.append(
            f"| `{r['case_type']}` | {r['resolved_cases']:,} | {r['voluntary_early']:,} / {r['voluntary_late']:,} | "
            f"{_pct(r['narrow_estimate'])} | {_pct(r['model_recovery'])} | {_verdict(r['recovery_pass'])} | {win} |"
        )
    lines += [
        "",
        f"Narrow estimate: settled, consent judgment, judgment for the plaintiff, or a voluntary dismissal more than "
        f"{LATE_DAYS} days after filing. Pass mark: model within ±{round(100 * RECOVERY_POINTS)} percentage points. "
        "The win rate has no pass mark: few cases are decided by judgment, and those that are differ from the rest.",
        "",
    ]
    return lines
