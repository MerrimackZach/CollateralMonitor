"""Comparable cases, step 1: the name-free public cases the app compares a case with.

Run from the repository root (after extract_idb.py):

    python validation/export_public_cases.py

Keeps the same cohort and groups as Tests 1 to 6 (federal cases in C-5 scope filed
from 2021-10-01, followed to 2026-09-30; PI, class actions, mass torts) and writes
one row per case to validation/output/public_cases.csv.gz (about 1.4 MB). It is
committed, so the app can compare cases without the 527 MB court download.

Columns (no names, no docket numbers of individual cases):
    case_type        pi, class_action or mass_tort
    nos              nature of suit code
    district         court code (see validation/district_names.csv)
    mdl_docket       MDL number, blank if none was recorded
    origin           how the case arrived (IDB ORIGIN code)
    pro_se           yes, no or unknown
    filed            filing date
    followed_months  months from filing to the end, or to 2026-09-30 if still open
    resolved         1 if it ended in court (transfers and remands count as still going)
    paper_closure    1 if it ended by a stay or statistical closing (DISP 16, 18)
    recovered        among resolved cases: 1 if settled, consent judgment, plaintiff
                     judgment or a voluntary dismissal after 180 days (Test 6); blank otherwise
    outcome          how it ended, in words
"""

from __future__ import annotations

import sys
from pathlib import Path

import compare_assumptions as ca
import drivers as dr
import idb_analysis as ia
import mdl_profiles as mp
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "output" / "public_cases.csv.gz"
COLUMNS = ["case_type", "nos", "district", "mdl_docket", "origin", "pro_se", "filed", "followed_months",
           "resolved", "paper_closure", "recovered", "outcome"]


def public_cases(df: pd.DataFrame) -> pd.DataFrame:
    """One row per cohort case, in the columns above."""
    frames = []
    for case_type, g in ca.groups(ca.cohort(df)).items():
        if g.empty:
            continue
        pro_se = pd.Series("unknown", index=g.index)
        pro_se[g["prose"].isin([0]).to_numpy(dtype=bool)] = "no"
        pro_se[g["prose"].isin([1, 2, 3]).to_numpy(dtype=bool)] = "yes"
        resolved = g["resolved"].astype(bool)
        recovered = pd.Series(pd.NA, index=g.index, dtype="Int64")
        recovered[resolved] = dr.narrow_recovered(g[resolved]).astype(int)
        frames.append(pd.DataFrame({
            "case_type": case_type,
            "nos": g["nos"],
            "district": g["district"],
            "mdl_docket": g["mdl_docket"].map(mp._docket, na_action="ignore"),
            "origin": g["origin"],
            "pro_se": pro_se,
            "filed": g["filed"].dt.date,
            "followed_months": g["followed_months"].astype(float).round(3),
            "resolved": resolved.astype(int),
            "paper_closure": (resolved & g["disp"].isin(mp.CLOSING_CODES).to_numpy(dtype=bool)).astype(int),
            "recovered": recovered,
            "outcome": g["outcome"].where(g["terminated"].astype(bool), "still open"),
        }))
    return pd.concat(frames, ignore_index=True)[COLUMNS] if frames else pd.DataFrame(columns=COLUMNS)


def main(slim: Path | None = None, out: Path | None = None) -> int:
    slim, out = slim or ia.SOURCE, out or OUT
    if not slim.exists():
        print(f"{slim} not found: run validation/extract_idb.py first")
        return 1
    cases = public_cases(ia.load(slim))
    out.parent.mkdir(parents=True, exist_ok=True)
    cases.to_csv(out, index=False, lineterminator="\n")
    summary = cases.groupby("case_type").agg(cases=("resolved", "size"), resolved=("resolved", "sum"),
                                             with_mdl_docket=("mdl_docket", "count"))
    print(summary.to_string())
    print(f"\nwrote {out.relative_to(HERE.parent) if out.is_relative_to(HERE.parent) else out}: "
          f"{len(cases):,} cases, {out.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
