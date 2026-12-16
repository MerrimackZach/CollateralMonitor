"""Tests for validation/mdl_momentum.py, on small hand-made tables (docs/mdl_tracker_plan.md)."""

import mdl_momentum as mm
import pandas as pd
import pytest


def counts(rows) -> pd.DataFrame:
    """rows: (report_date, mdl, pending, total)."""
    df = pd.DataFrame(rows, columns=["report_date", "mdl", "pending", "total"])
    df["litigation"] = "IN RE: MDL " + df["mdl"]
    df["report_date"] = pd.to_datetime(df["report_date"])
    return df


def dates(*days):
    return pd.to_datetime(list(days))


def test_year_ago_is_the_closest_report_within_sixty_days():
    latest = pd.Timestamp("2026-08-03")  # a year earlier is 2025-08-03
    picks = dates("2025-06-02", "2025-09-02", "2025-10-01")  # 62, 30 and 59 days away
    assert mm.year_ago(picks, latest) == pd.Timestamp("2025-09-02")
    assert mm.year_ago(dates("2025-06-02"), latest) is None  # 62 days: outside the window


def test_year_ago_window_edges():
    latest = pd.Timestamp("2026-08-03")
    assert mm.year_ago(dates("2025-10-02"), latest) == pd.Timestamp("2025-10-02")  # exactly 60 days
    assert mm.year_ago(dates("2025-10-03"), latest) is None  # 61 days


@pytest.mark.parametrize("pct, label", [
    (0.25, "Fast"), (0.249, "Growing"), (0.10, "Growing"), (0.099, "Flat"),
    (-0.099, "Flat"), (-0.10, "Shrinking"), (-0.5, "Shrinking"),
])
def test_trend_labels_at_and_beside_each_cut_off(pct, label):
    assert mm.trend_label(pct, new=False, has_year_ago=True) == label


def test_new_and_no_history_labels_come_first():
    assert mm.trend_label(0.9, new=True, has_year_ago=True) == "New"
    assert mm.trend_label(None, new=False, has_year_ago=False) == "Not enough history"


@pytest.mark.parametrize("months, in_first, pct, share, lane", [
    (23.9, False, 0.5, 0.9, "Emerging"),
    (24.0, False, 0.5, 0.9, "Growing"),  # 24 months is no longer emerging
    (10.0, True, 0.5, 0.9, "Growing"),  # in the first report: age unknown, never emerging
    (36.0, True, -0.10, 0.9, "Winding down"),
    (36.0, True, 0.30, 0.49, "Winding down"),  # most cases already left the MDL, even while growing
    (36.0, True, 0.30, 0.50, "Growing"),
    (36.0, True, 0.099, 0.9, "Mature"),
    (36.0, True, None, 0.9, "Mature"),
])
def test_stage_lanes_in_order(months, in_first, pct, share, lane):
    assert mm.stage_lane(months, in_first, pct, share) == lane


def table():
    return counts([
        # first report
        ("2024-05-01", "2738", 1000, 1200),
        ("2024-05-01", "2885", 9000, 10000),
        # a year before the latest
        ("2025-08-01", "2738", 1000, 1300),
        ("2025-08-01", "2885", 4000, 10000),
        ("2025-08-01", "3060", 400, 400),
        # latest
        ("2026-08-03", "2738", 1300, 1700),
        ("2026-08-03", "2885", 600, 10000),
        ("2026-08-03", "3060", 450, 460),
        ("2026-08-03", "3094", 2000, 2000),
        ("2026-08-03", "3200", 100, 100),
    ])


def test_momentum_measures_labels_and_scope():
    rows, series = mm.momentum(table(), extra_mdls=["03060"])
    by = rows.set_index("mdl")
    assert list(rows["mdl"]) == ["3094", "2738", "2885", "3060"]  # largest pending first; 3200 is too small
    talc = by.loc["2738"]
    assert (talc["change"], talc["change_pct"], talc["label"], talc["lane"]) == (300, 0.3, "Fast", "Growing")
    assert talc["year_ago_date"] == "2025-08-01"
    ear = by.loc["2885"]
    assert (ear["label"], ear["lane"], ear["share_pending"]) == ("Shrinking", "Winding down", 0.06)
    new = by.loc["3094"]  # created within the year: New, and Emerging (first listed 0 months ago)
    assert (new["label"], new["lane"]) == ("New", "Emerging")
    assert pd.isna(new["pending_year_ago"]) and pd.isna(new["change_pct"])  # nothing to compare with
    held = by.loc["3060"]  # under 500 pending, but a demo firm holds cases in it
    assert (held["label"], held["lane"]) == ("Growing", "Emerging")  # 400 -> 450 is +12.5%, first listed 12 months ago
    assert by.loc["2738", "in_first_report"] and not by.loc["3060", "in_first_report"]
    assert set(series["mdl"]) == {"3094", "2738", "2885", "3060"}
    assert list(series[series["mdl"] == "2738"]["pending"]) == [1000, 1000, 1300]


def test_main_writes_both_files(tmp_path):
    src = tmp_path / "counts.csv"
    out = table()
    out["report_date"] = out["report_date"].dt.date
    out.to_csv(src, index=False)
    assert mm.main(src, tmp_path / "rows.csv", tmp_path / "series.csv") == 0
    rows = pd.read_csv(tmp_path / "rows.csv", dtype={"mdl": str})
    assert {"2738", "2885", "3060", "3094"} <= set(rows["mdl"])  # demo-firm MDLs always tracked
    assert mm.main(tmp_path / "missing.csv") == 1
