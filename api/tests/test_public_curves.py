"""Tests for validation/public_curves.py: the stacked snapshots and the nine cells."""

import backtest_predictors as bp
import numpy as np
import pandas as pd
import public_curves as pc
import pytest
from test_backtest_predictors import YEAR, case, random_cases, table

END = pd.Timestamp("2025-09-30")


def test_snapshot_dates_go_back_to_the_start_of_the_file():
    assert [d.year for d in pc.snapshot_dates(pd.Timestamp("2026-09-30"))] == [2022, 2023, 2024, 2025]
    assert pc.snapshot_dates(pd.Timestamp("2023-09-30")) == [pd.Timestamp("2022-09-30")]
    assert pc.snapshot_dates(pd.Timestamp("2022-09-30")) == []


def test_stacking_by_hand():
    public = table(
        case("2022-03-01", "2023-12-31", recovered=1),  # filed at the 2022 snapshot, discovery at 2023
        case("2024-01-01", "2024-03-01"),  # never open on a snapshot date
        case("2024-06-01", "2026-01-01"),  # ended after the data stops: still open
        case("2024-06-01", "2025-01-01", "transferred or remanded"),
    )
    stacked = pc.stacked_cases(public, END)
    rows = stacked[["case", "stage", "days_left", "ended"]].values.tolist()
    assert rows == [
        [0, "filed", 457, True],  # 2022-09-30 to 2023-12-31
        [0, "discovery", 92, True],  # 2023-09-30 to 2023-12-31
        [2, "filed", 365, False],  # 2024-09-30 to the last day of data
        [3, "filed", 93, False],  # moved court: "at least this long"
    ]
    assert stacked["recovered"].isna().tolist() == [False, False, True, True]


def test_a_case_counts_once_in_a_cell():
    """Open for four years: settlement talks on three snapshots, but one row, from the first."""
    stacked = pc.stacked_cases(table(case("2021-10-01", None)), pd.Timestamp("2026-09-30"))
    assert stacked["stage"].tolist() == ["filed", "discovery", "settlement_talks"]
    assert stacked["days_left"].tolist()[-1] == 730  # from 2024-09-30, not 2025-09-30
    many = pc.stacked_cases(random_cases(), pd.Timestamp("2026-09-30"))
    assert not many.duplicated(["case", "stage"]).any()


def test_nothing_after_the_data_ends_is_used():
    public = random_cases()
    real = pc.stacked_cases(public, END)
    fake = pc.stacked_cases(bp.scramble_future(public, END, seed=4), END)
    pd.testing.assert_frame_equal(real, fake, check_exact=True)


def test_measure_by_hand():
    # Four cases: one ends in month 2 and one in month 4; one is lost sight of in month 3, one still open.
    cases = pd.DataFrame({"days_left": [50, 80, 110, 400], "ended": [True, False, True, False],
                          "recovered": [1, np.nan, 0, np.nan], "group": ["a", "a", "b", "b"]})
    cell = pc.measure(cases, "pi", "filed")
    # 1 of 4 ends: 75% open. Then 1 of the 2 still followed ends: 37.5%.
    assert cell.observed[:5] == pytest.approx((1, 1, 0.75, 0.75, 0.375))
    assert len(cell.observed) - 1 == 13  # 400 days cover 13 whole months
    assert (cell.recovery, cell.cases, cell.ended, cell.groups, cell.effective_groups) == (0.5, 4, 2, 2, 2)


def test_a_full_year_of_follow_up_reaches_month_twelve():
    cases = pd.DataFrame({"days_left": [365, 365], "ended": [True, False], "recovered": [1, np.nan],
                          "group": ["a", "b"]})
    assert len(pc.measure(cases, "pi", "filed").observed) == 13  # an ending on the last day still counts
    assert pc.measure(cases, "pi", "filed").observed[12] == 0.5


def test_agrees_with_the_backtest_average_when_the_question_is_the_same():
    """One snapshot and no transfers: the curve at 12 months is the backtest's look-back average."""
    public = random_cases()
    public = public[public["outcome"].ne("transferred or remanded")]
    end = pd.Timestamp("2023-09-30")
    setting = bp.Setting(end, YEAR.months, 0)
    for key, cell in pc.public_cells(public, end).items():
        same_type = bp.freeze(public[public["case_type"].eq(key[0])], end)
        average = bp.look_back_average(same_type, setting)
        assert key[1] == "filed"  # the file is too young for later stages
        assert (cell.cases, 1 - cell.observed[12]) == (average.cases, pytest.approx(average.ended))
        assert cell.recovery == pytest.approx(average.recovered)


def test_real_file_matches_the_plan():
    cells = pc.public_cells(bp.load_public_cases(bp.PUBLIC_CASES), pc.DATA_END)
    assert {k: (c.cases, round(c.effective_groups, 1)) for k, c in cells.items()} == pc.PLAN_SIZES
