"""Summarize the FJC IDB civil file into tidy tables for charts and Tableau.

Run from the repository root (after extract_idb.py):

    python validation/idb_analysis.py

Reads validation/raw/idb_civil_slim.csv.gz, checks it against the published
Table C-5 for FY2025 (count and median must match), and writes:

    validation/output/idb_durations.csv  months from filing to disposition
    validation/output/idb_outcomes.csv   how cases ended (settled, dismissed, ...)
    validation/output/idb_pending.csv    cases still open, and how many are 3+ years old

Every table covers the same case types as C-5 (so prisoner petitions and the
other excluded types are left out) and is split by fiscal year (or snapshot),
case group, MDL vs non-MDL and class action, because MDL cases behave very
differently from the rest.
Only counts and summary statistics are written; no case-level rows.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "raw" / "idb_civil_slim.csv.gz"
OUTPUT = HERE / "output"

MONTH_DAYS = 365.25 / 12  # average days in a month, so durations are in months
MIN_CASES = 10  # like C-5: no median or quartiles for groups with fewer than 10 cases
PENDING_AS_OF = pd.Timestamp("2026-09-30")  # pending records are as of the end of FY2026

# Table C-5 leaves out land condemnations, recovery of overpayments and
# enforcement of judgments, prisoner petitions and deportation reviews. As NOS
# codes (checked: this set reproduces the published FY2025 count exactly):
C5_EXCLUDED_NOS = frozenset({210, 150, 151, 152, 153, 510, 530, 535, 540, 550, 555, 560, 460, 463})
C5_PUBLISHED = {2025: (355_243, 15.6)}  # fiscal year: (cases, median months)

# A case is in an MDL if it arrived that way (ORIGIN 6: transferred in by the
# JPML; 13: filed directly into an MDL, a code that exists only since July 2016)
# or if it carries an MDL docket number. Older direct filings have ORIGIN 1 and
# only the docket number, so ORIGIN alone misses them.
MDL_ORIGINS = frozenset({6, 13})
MISSING = frozenset({"-8", "-8.0", ""})

PRODUCT_LIABILITY = frozenset({195, 245, 315, 345, 355, 365, 367, 368, 385})
PERSONAL_INJURY = frozenset({310, 320, 330, 340, 350, 360, 362})

# DISP code -> outcome group. Every code in the codebook appears exactly once.
OUTCOMES = {
    "settled": {13},
    "voluntary dismissal": {12},
    "other dismissal": {2, 3, 14},
    "judgment before trial": {4, 5, 6, 15, 17, 19, 20},
    "trial verdict": {7, 8, 9},
    "transferred or remanded": {0, 1, 10, 11},
    "stayed or statistically closed": {16, 18},
}
DISP_TO_OUTCOME = {code: name for name, codes in OUTCOMES.items() for code in codes}

COLUMNS = ["DISTRICT", "NOS", "ORIGIN", "CLASSACT", "DISP", "JUDGMENT", "PROSE", "MDLDOCK", "STATUSCD", "FILEDATE",
           "TERMDATE", "TDATEUSE"]
GROUP_KEYS = ["case_group", "mdl", "class_action"]


def fiscal_year(dates: pd.Series) -> pd.Series:
    """Federal fiscal year: October to September, named for the year it ends."""
    return (dates.dt.year + (dates.dt.month >= 10)).astype("Int64")


def case_group(nos: pd.Series) -> pd.Series:
    group = pd.Series("other", index=nos.index)
    group[nos.isin(PERSONAL_INJURY)] = "personal injury"
    group[nos.isin(PRODUCT_LIABILITY)] = "product liability"
    return group


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    """Turn the slim file's text columns into typed, labeled columns."""
    df = pd.DataFrame(index=raw.index)
    df["district"] = raw["DISTRICT"].str.strip()  # court code, e.g. "71" = N.D. California
    for col in ["NOS", "ORIGIN", "CLASSACT", "DISP", "JUDGMENT", "PROSE"]:  # JUDGMENT: 1 plaintiff, 2 defendant, 3 both
        df[col.lower()] = pd.to_numeric(raw[col]).astype("Int64")
    df["terminated"] = raw["STATUSCD"].eq("L")
    if not raw["STATUSCD"].isin(["L", "S"]).all():
        raise ValueError("STATUSCD must be L (terminated) or S (pending)")
    df["filed"] = pd.to_datetime(raw["FILEDATE"])
    # Pending records carry a 1900-01-01 placeholder termination date: blank it.
    df["ended"] = pd.to_datetime(raw["TERMDATE"]).where(df["terminated"])
    df["fy_ended"] = fiscal_year(pd.to_datetime(raw["TDATEUSE"])).where(df["terminated"])
    months = (df["ended"] - df["filed"]).dt.days / MONTH_DAYS
    # A record that ends before it was filed is a data-entry error: keep the
    # case in the counts but leave its duration blank (main() reports how many).
    df["bad_dates"] = months < 0
    df["months"] = months.where(~df["bad_dates"])
    docket = raw["MDLDOCK"].str.strip()
    has_docket = docket.notna() & ~docket.isin(MISSING)
    df["mdl_docket"] = docket.str.removesuffix(".0").where(has_docket)
    df["mdl"] = df["origin"].isin(MDL_ORIGINS) | has_docket
    df["class_action"] = df["classact"].eq(1)
    df["case_group"] = case_group(df["nos"])
    df["in_c5"] = ~df["nos"].isin(C5_EXCLUDED_NOS)
    df["outcome"] = df["disp"].map(DISP_TO_OUTCOME).where(df["terminated"])
    unknown = df["terminated"] & df["outcome"].isna()
    if unknown.any():
        raise ValueError(f"unknown DISP codes: {sorted(df.loc[unknown, 'disp'].unique())}")
    return df


def load(path: Path | None = None) -> pd.DataFrame:
    return clean(pd.read_csv(path or SOURCE, usecols=COLUMNS, dtype=str))


def c5_check(df: pd.DataFrame, fy: int) -> tuple[int, float]:
    """Cases and median months for terminated cases in C-5's scope in one fiscal year."""
    sub = df[df["terminated"] & df["in_c5"] & df["fy_ended"].eq(fy)]
    return len(sub), round(float(sub["months"].median()), 1)


def _quantiles(months: pd.Series) -> pd.Series:
    """Count, quartiles and median; quartiles left blank below MIN_CASES cases."""
    months = months.dropna()
    if len(months) >= MIN_CASES:
        p25, median, p75 = months.quantile([0.25, 0.5, 0.75])
    else:
        p25 = median = p75 = float("nan")
    return pd.Series({"cases": len(months), "p25_months": p25, "median_months": median, "p75_months": p75})


def durations(df: pd.DataFrame) -> pd.DataFrame:
    """Months from filing to disposition, terminated cases in C-5's scope."""
    done = df[df["terminated"] & df["in_c5"]]
    out = (
        done.groupby(["fy_ended", *GROUP_KEYS])["months"]
        .apply(_quantiles)
        .unstack()
        .reset_index()
    )
    out["cases"] = out["cases"].astype(int)
    return out.round({"p25_months": 1, "median_months": 1, "p75_months": 1})


def outcomes(df: pd.DataFrame) -> pd.DataFrame:
    """How terminated cases in C-5's scope ended: count and share of each outcome."""
    done = df[df["terminated"] & df["in_c5"]]
    keys = ["fy_ended", *GROUP_KEYS]
    counts = done.groupby([*keys, "outcome"]).size().rename("cases").reset_index()
    totals = counts.groupby(keys)["cases"].transform("sum")
    counts["share"] = (counts["cases"] / totals).round(4)
    return counts


def pending(df: pd.DataFrame, as_of: pd.Timestamp = PENDING_AS_OF) -> pd.DataFrame:
    """Open cases at the snapshot date, and the share open three years or more."""
    open_cases = df[~df["terminated"] & df["in_c5"]].assign(
        years_open=lambda d: (as_of - d["filed"]).dt.days / 365.25
    )
    out = (
        open_cases.groupby(GROUP_KEYS)
        .agg(cases=("years_open", "size"), three_years_plus=("years_open", lambda y: int((y >= 3).sum())))
        .reset_index()
    )
    out["share_three_years_plus"] = (out["three_years_plus"] / out["cases"]).round(4)
    out.insert(0, "as_of", as_of.date().isoformat())
    return out


def write_outputs(df: pd.DataFrame, folder: Path = OUTPUT) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    tables = {"idb_durations.csv": durations(df), "idb_outcomes.csv": outcomes(df), "idb_pending.csv": pending(df)}
    paths = {}
    for name, table in tables.items():
        path = folder / name
        table.to_csv(path, index=False, lineterminator="\n")
        paths[name] = path
    return paths


def main() -> int:
    if not SOURCE.exists():
        print(f"{SOURCE} not found: run validation/extract_idb.py first")
        return 1
    df = load()
    print(f"{len(df):,} records: {int(df['terminated'].sum()):,} terminated, {int((~df['terminated']).sum()):,} pending")
    print(f"ended before filed (duration left blank): {int(df['bad_dates'].sum()):,}")

    ok = True
    for fy, (cases, median) in C5_PUBLISHED.items():
        got_cases, got_median = c5_check(df, fy)
        match = got_cases == cases and got_median == median
        ok &= match
        print(f"C-5 FY{fy}: published {cases:,} cases, {median} months; "
              f"ours {got_cases:,}, {got_median} -> {'MATCH' if match else 'MISMATCH'}")

    for name, path in write_outputs(df).items():
        print(f"wrote {path.relative_to(HERE.parent)} ({sum(1 for _ in path.open()) - 1} rows)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
