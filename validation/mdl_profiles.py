"""Part 2, Analysis B: mass torts MDL by MDL (docs/public_data_validation_plan_2.md).

Run from the repository root (after extract_idb.py and jpml_parse.py):

    python validation/mdl_profiles.py

The pooled mass-tort figures in Tests 1 to 6 are dominated by one MDL (3M
earplugs, MDL 2885). Here every MDL with at least 500 cases in the mass-tort
group gets its own Kaplan-Meier curve, median, share open at 3 years and
outcome shares. The typical MDL is the median of the MDL medians, reported
next to the pooled figure and the model. Names come from the JPML reports.
Writes:
    docs/public_data_mdls.md                  the results
    validation/output/mdl_profiles.csv        one row per MDL
    validation/output/mdl_curves.csv          each MDL's share still open, month 0 to 60
"""

from __future__ import annotations

import statistics
import sys
from datetime import date
from math import inf
from pathlib import Path

import compare_assumptions as ca
import drivers as dr
import idb_analysis as ia
import numpy as np
import pandas as pd
import stages_recovery as sr

HERE = Path(__file__).resolve().parent
DOC = HERE.parent / "docs" / "public_data_mdls.md"
PROFILES = HERE / "output" / "mdl_profiles.csv"
CURVES = HERE / "output" / "mdl_curves.csv"
JPML = HERE / "output" / "jpml_mdl_counts.csv"  # from jpml_parse.py

MIN_MDL_CASES = 500  # the plan
OPEN_AT_MONTHS = 36.0
CURVE_MONTHS = np.arange(0, 61)  # whole months, 0 to 60
CLOSING_CODES = frozenset({16, 18})  # stayed, statistically closed (see the sensitivity check)
NO_DOCKET = "no docket number"


def _docket(value) -> str:
    """"02885" and "2885" are the same MDL."""
    return str(value).strip().lstrip("0")


def jpml_latest(path: Path | None = None) -> pd.DataFrame:
    """Each MDL's name and counts in the latest JPML report that lists it (empty if not parsed yet)."""
    path = path or JPML  # looked up at call time, so tests can point JPML elsewhere
    if not path.exists():
        return pd.DataFrame(columns=["litigation", "jpml_date", "jpml_pending", "jpml_total"])
    counts = pd.read_csv(path, dtype={"mdl": str}).sort_values("report_date")
    latest = counts.groupby(counts["mdl"].map(_docket)).last()
    return pd.DataFrame({
        "litigation": latest["litigation"], "jpml_date": latest["report_date"],
        "jpml_pending": latest["pending"], "jpml_total": latest["total"],
    })


def profile(g: pd.DataFrame) -> dict:
    """Kaplan-Meier median and share open, recovery and how resolved cases ended, for one set of cases."""
    curve = ca.kaplan_meier(g["followed_months"], g["resolved"])
    median = ca.km_median(curve)
    done = g[g["resolved"]]
    n = len(done)
    outcomes = done["outcome"].value_counts(normalize=True)
    return {
        "cases": len(g), "resolved": n,
        "median_months": None if median is None else round(median, 1),
        "open_at_36_months": round(ca.km_share_open_at(curve, OPEN_AT_MONTHS), 3),
        "narrow_recovery": round(float(dr.narrow_recovered(done).mean()), 3) if n else None,
        "paper_closures": round(float(done["disp"].isin(CLOSING_CODES).mean()), 3) if n else None,
        "main_ending": outcomes.index[0] if n else None,
        "main_ending_share": round(float(outcomes.iloc[0]), 3) if n else None,
        "curve": [round(ca.km_share_open_at(curve, m), 4) for m in CURVE_MONTHS],
    }


def typical(values: pd.Series) -> float | None:
    """Median across MDLs; an MDL whose own median was not reached counts as longer than any
    that was. With an even count, median_high takes the slower of the two middle MDLs (the
    cautious choice for a lender) instead of averaging them."""
    if values.empty:
        return None
    middle = statistics.median_high([inf if pd.isna(v) else float(v) for v in values])
    return None if middle == inf else middle


def _median_share(values: pd.Series) -> float | None:
    """Plain median of a share across MDLs (every MDL has one, so nothing is unreached)."""
    values = values.dropna()
    return None if values.empty else round(float(values.median()), 3)


def evaluate(df: pd.DataFrame, jpml: pd.DataFrame | None = None, min_cases: int = MIN_MDL_CASES,
             names: dict[str, str] | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(one row per MDL, curves, summary) for the mass-tort group of Tests 1 to 6."""
    jpml = jpml_latest() if jpml is None else jpml
    names = dr.district_names() if names is None else names
    g = ca.groups(ca.cohort(df))["mass_tort"]
    docket = g["mdl_docket"].map(_docket, na_action="ignore").fillna(NO_DOCKET)
    counts = docket[docket.ne(NO_DOCKET)].value_counts()
    rows, curves = [], []
    for mdl in counts.index[counts >= min_cases]:
        cases = g[docket.eq(mdl)]
        p = profile(cases)
        court = cases["district"].value_counts().index[0]
        row = {"mdl": mdl, "litigation": jpml["litigation"].get(mdl, "not in the JPML reports"),
               "court": f"{court} {names[court]}" if court in names else f"district {court}",
               **{k: v for k, v in p.items() if k != "curve"}}
        if mdl in jpml.index:
            r = jpml.loc[mdl]
            row["jpml_date"] = r["jpml_date"]
            row["jpml_resolved_share"] = round(1 - r["jpml_pending"] / r["jpml_total"], 3) if r["jpml_total"] else None
        rows.append(row)
        curves.append(pd.DataFrame({"mdl": mdl, "months": CURVE_MONTHS, "share_open": p["curve"]}))
    profiles = pd.DataFrame(rows, columns=[
        "mdl", "litigation", "court", "cases", "resolved", "median_months", "open_at_36_months",
        "narrow_recovery", "paper_closures", "main_ending", "main_ending_share", "jpml_date", "jpml_resolved_share",
    ])
    pooled = profile(g)
    summary = {
        "group_cases": len(g),
        "in_profiled_mdls": int(profiles["cases"].sum()),
        "no_docket": int(docket.eq(NO_DOCKET).sum()),
        "smaller_mdls": int(counts[counts < min_cases].sum()),
        "mdls": len(profiles),
        "median_not_reached": int(profiles["median_months"].isna().sum()),
        "pooled": {k: pooled[k] for k in ("median_months", "open_at_36_months", "narrow_recovery")},
        "typical": {
            "median_months": typical(profiles["median_months"]),
            "open_at_36_months": _median_share(profiles["open_at_36_months"]),
            "narrow_recovery": _median_share(profiles["narrow_recovery"]),
        },
        "model": {
            "median_months": round(ca.model_median_months(ca.MODEL["mass_tort"][1]), 1),
            "open_at_36_months": round(ca.model_share_open(ca.MODEL["mass_tort"][1]), 3),
            "narrow_recovery": ca.MODEL["mass_tort"][0],
        },
    }
    empty = pd.DataFrame(columns=["mdl", "months", "share_open"])
    return profiles, (pd.concat(curves, ignore_index=True) if curves else empty), summary


# ---------- write-up ----------

def _months(x) -> str:
    return "not reached" if x is None or pd.isna(x) else f"{x:.1f}"


def write_markdown(profiles: pd.DataFrame, summary: dict, path: Path = DOC, today: date | None = None) -> None:
    today = today or date.today()
    pct = sr._pct
    pooled, typ, model = summary["pooled"], summary["typical"], summary["model"]
    lines = [
        "# Public-data validation, part 2: mass torts MDL by MDL (Analysis B)",
        "",
        f"Generated by `python validation/mdl_profiles.py` on {today.isoformat()}, following Analysis B in "
        "`docs/public_data_validation_plan_2.md`. Same cohort as Tests 1 to 6: the `mass_tort` group (product "
        "liability cases in an MDL), filed from 2021-10-01, followed to 2026-09-30. Descriptive: no pass marks.",
        "",
        "## The typical MDL",
        "",
        "| Measure | Typical MDL | Pooled (Tests 1 to 6) | Model |",
        "|---|---|---|---|",
        f"| Median months to resolution | {_months(typ['median_months'])} | {_months(pooled['median_months'])} | "
        f"{model['median_months']:.1f} |",
        f"| Share open at 3 years | {pct(typ['open_at_36_months'])} | {pct(pooled['open_at_36_months'])} | "
        f"{pct(model['open_at_36_months'])} |",
        f"| Narrow recovery | {pct(typ['narrow_recovery'])} | {pct(pooled['narrow_recovery'])} | "
        f"{pct(model['narrow_recovery'])} |",
        "",
        f"The typical MDL is the median across the {summary['mdls']} MDLs below, each counted once whatever its "
        f"size; the pooled figure counts every case, so the largest MDLs set it. {summary['median_not_reached']} of "
        f"the {summary['mdls']} MDLs had not resolved half their cases by the end of the window; they count as "
        "slower than every MDL that had.",
        "",
        f"Coverage: {summary['in_profiled_mdls']:,} of the group's {summary['group_cases']:,} cases are in these "
        f"MDLs. {summary['no_docket']:,} carry no MDL docket number (mostly cases inside the MDL court, which the "
        f"IDB often leaves blank) and {summary['smaller_mdls']:,} are in MDLs with fewer than "
        f"{MIN_MDL_CASES} cases.",
        "",
        "## Each MDL",
        "",
        "| MDL | Litigation (JPML) | Court | Cases | Median months | Open at 3 years | Narrow recovery | "
        "Paper closures | Most resolved cases ended as | JPML: share of all actions resolved |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for _, r in profiles.iterrows():
        ending = "n/a" if r["main_ending"] is None or pd.isna(r["main_ending"]) else \
            f"{r['main_ending']} ({pct(r['main_ending_share'])})"
        jpml = "n/a" if pd.isna(r.get("jpml_resolved_share")) else \
            f"{pct(r['jpml_resolved_share'])} (as of {r['jpml_date']})"
        lines.append(
            f"| {r['mdl']} | {r['litigation']} | {r['court']} | {r['cases']:,} | {_months(r['median_months'])} | "
            f"{pct(r['open_at_36_months'])} | {pct(r['narrow_recovery'])} | {pct(r['paper_closures'])} | "
            f"{ending} | {jpml} |"
        )
    lines += [
        "",
        "Notes:",
        "",
        "- **Paper closures** are stays and statistical closings (DISP 16, 18) among resolved cases; they count as "
        "resolved here as in the registered tests (see `docs/public_data_sensitivity.md`).",
        "- **Narrow recovery** is Test 6's estimate. In an MDL a settlement often shows up as the claimant's own "
        "late voluntary dismissal, which this counts; a dismissal of a claim that did not qualify looks the same "
        "in the data.",
        "- **JPML share resolved** covers every action ever in the MDL, including those filed before this cohort, "
        "so it can differ from the cohort's own figures.",
        "- The model values every mass tort with one curve. The spread across MDLs is the size of the error that "
        "choice can make for a portfolio concentrated in one litigation.",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def main(slim: Path | None = None, today: date | None = None) -> int:
    slim = slim or ia.SOURCE
    if not slim.exists():
        print(f"{slim} not found: run validation/extract_idb.py first")
        return 1
    if not JPML.exists():
        print(f"{JPML.name} not found: MDL names will be missing (run validation/jpml_parse.py for them)")
    profiles, curves, summary = evaluate(ia.load(slim))
    PROFILES.parent.mkdir(parents=True, exist_ok=True)
    profiles.to_csv(PROFILES, index=False, lineterminator="\n")
    curves.to_csv(CURVES, index=False, lineterminator="\n")
    write_markdown(profiles, summary, DOC, today=today)
    print(profiles[["mdl", "litigation", "cases", "median_months", "open_at_36_months", "narrow_recovery",
                    "paper_closures"]].to_string(index=False))
    print("\ntypical:", summary["typical"], "\npooled: ", summary["pooled"], "\nmodel:  ", summary["model"])
    print(f"\nwrote docs/{DOC.name}, {PROFILES.name}, {CURVES.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
