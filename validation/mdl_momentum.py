"""MDL momentum for the MDL tracker: 12-month change, trend label and stage lane.

Run from the repository root (after jpml_parse.py):

    python validation/mdl_momentum.py

Applies the rules in docs/mdl_tracker_plan.md (committed before this code) to
validation/output/jpml_mdl_counts.csv and writes:

- validation/output/mdl_momentum.csv: one row per tracked MDL (pending, 12-month
  change, label, lane, share still pending, first listed);
- validation/output/mdl_momentum_series.csv: pending at every report, for each
  tracked MDL (the page's sparklines).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
COUNTS = HERE / "output" / "jpml_mdl_counts.csv"  # from jpml_parse.py
ROWS_OUT = HERE / "output" / "mdl_momentum.csv"
SERIES_OUT = HERE / "output" / "mdl_momentum_series.csv"

# The plan's rules (docs/mdl_tracker_plan.md). Change them only with a dated addendum there.
MIN_PENDING = 500  # tracked if this many actions pending in the latest report...
YEAR_DAYS = 365  # ...and compared with the report closest to a year earlier,
WINDOW_DAYS = 60  # if one lies within this many days of that day
FAST = 0.25  # up 25% or more
GROWING = 0.10  # up 10% to 25%
SHRINKING = -0.10  # down 10% or more
EMERGING_MONTHS = 24  # first listed within this many months (and not in the first report)
WINDING_SHARE = 0.50  # share still pending below this: most cases have left the MDL

ROW_COLUMNS = ["mdl", "litigation", "report_date", "pending", "total", "share_pending", "year_ago_date",
               "pending_year_ago", "change", "change_pct", "label", "lane", "first_listed",
               "in_first_report"]


def _docket(value) -> str:
    """'02885' and '2885' are the same MDL (as in mdl_profiles.py)."""
    return str(value).strip().lstrip("0")


def load_counts(path: Path = COUNTS) -> pd.DataFrame:
    counts = pd.read_csv(path, dtype={"mdl": str})
    counts["mdl"] = counts["mdl"].map(_docket)
    counts["report_date"] = pd.to_datetime(counts["report_date"])
    return counts


def year_ago(report_dates, latest: pd.Timestamp) -> pd.Timestamp | None:
    """The report closest to a year before `latest`, if one is within the window; else None."""
    target = latest - pd.Timedelta(days=YEAR_DAYS)
    best = None
    for d in sorted(pd.to_datetime(pd.Series(list(report_dates))).unique()):
        d = pd.Timestamp(d)
        gap = abs((d - target).days)
        if gap <= WINDOW_DAYS and (best is None or gap < abs((best - target).days)):
            best = d
    return best


def trend_label(change_pct: float | None, new: bool, has_year_ago: bool) -> str:
    """The plan's trend label, first rule that fits wins."""
    if new:
        return "New"
    if not has_year_ago or change_pct is None:
        return "Not enough history"
    if change_pct >= FAST:
        return "Fast"
    if change_pct >= GROWING:
        return "Growing"
    if change_pct <= SHRINKING:
        return "Shrinking"
    return "Flat"


def stage_lane(months_listed: float, in_first_report: bool, change_pct: float | None,
               share_pending: float | None) -> str:
    """The plan's stage lane, first rule that fits wins."""
    if not in_first_report and months_listed < EMERGING_MONTHS:
        return "Emerging"
    shrinking = change_pct is not None and change_pct <= SHRINKING
    mostly_gone = share_pending is not None and share_pending < WINDING_SHARE
    if shrinking or mostly_gone:
        return "Winding down"
    if change_pct is not None and change_pct >= GROWING:
        return "Growing"
    return "Mature"


def momentum(counts: pd.DataFrame, extra_mdls=()) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rows for every tracked MDL, and each tracked MDL's pending count at every report."""
    dates = counts["report_date"]
    latest_date, first_date = dates.max(), dates.min()
    then = year_ago(dates.unique(), latest_date)
    latest = counts[dates == latest_date].set_index("mdl")
    earlier = counts[dates == then].set_index("mdl") if then is not None else None
    extra = {_docket(m) for m in extra_mdls}
    tracked = [m for m in latest.index if latest.at[m, "pending"] >= MIN_PENDING or m in extra]

    rows = []
    for mdl in tracked:
        now = latest.loc[mdl]
        history = counts[counts["mdl"] == mdl]
        first_listed = history["report_date"].min()
        in_first = first_listed == first_date
        new = earlier is not None and mdl not in earlier.index
        before = None if earlier is None or new else int(earlier.at[mdl, "pending"])
        change = None if before is None else int(now["pending"]) - before
        change_pct = None if before in (None, 0) else change / before
        share = float(now["pending"]) / float(now["total"]) if now["total"] else None
        months_listed = (latest_date - first_listed).days / 30.4375
        rows.append({
            "mdl": mdl, "litigation": now["litigation"], "report_date": latest_date.date().isoformat(),
            "pending": int(now["pending"]), "total": int(now["total"]),
            "share_pending": None if share is None else round(share, 4),
            "year_ago_date": None if then is None else then.date().isoformat(),
            "pending_year_ago": before, "change": change,
            "change_pct": None if change_pct is None else round(change_pct, 4),
            "label": trend_label(change_pct, new, then is not None),
            "lane": stage_lane(months_listed, in_first, change_pct, share),
            "first_listed": first_listed.date().isoformat(), "in_first_report": bool(in_first),
        })
    table = pd.DataFrame(rows, columns=ROW_COLUMNS).sort_values("pending", ascending=False, ignore_index=True)
    series = counts[counts["mdl"].isin(tracked)][["mdl", "report_date", "pending"]].sort_values(
        ["mdl", "report_date"], ignore_index=True)
    series["report_date"] = series["report_date"].dt.date.map(lambda d: d.isoformat())
    return table, series


def portfolio_mdls() -> list[str]:
    """The MDLs the demo firms hold cases in (api/app/synthetic.py), always tracked."""
    sys.path.insert(0, str(HERE.parent / "api"))  # synthetic.py needs only the standard library
    from app.synthetic import MDLS

    return [d for d, _ in MDLS if d]


def main(counts_path: Path = COUNTS, rows_out: Path = ROWS_OUT, series_out: Path = SERIES_OUT) -> int:
    if not counts_path.exists():
        print(f"{counts_path} not found: run validation/jpml_parse.py first")
        return 1
    table, series = momentum(load_counts(counts_path), portfolio_mdls())
    rows_out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(rows_out, index=False)
    series.to_csv(series_out, index=False)
    print(f"latest report {table['report_date'].iloc[0]}, compared with {table['year_ago_date'].iloc[0]}")
    print(f"{len(table)} MDLs tracked, {int(table['pending'].sum()):,} actions pending")
    print(table["label"].value_counts().to_string())
    print(table["lane"].value_counts().to_string())
    print(table.head(12)[["mdl", "litigation", "pending", "change_pct", "label", "lane"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
