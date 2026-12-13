"""Tests for validation/stages_recovery.py (Tests 5 and 6 of the part-2 plan)."""

import compare_assumptions as ca
import idb_analysis as ia
import pandas as pd
import pytest
import stages_recovery as sr

from engine.transition import _YEARS


def record(**overrides) -> dict:
    """A resolved personal-injury case filed 2022-01-03."""
    base = {"DISTRICT": "71", "NOS": "350.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "13.0",
            "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "-8", "STATUSCD": "L", "FILEDATE": "2022-01-03",
            "TERMDATE": "2023-01-03", "TDATEUSE": "2023-01-01"}
    return {**base, **overrides}


def ended_after(days: int, **overrides) -> dict:
    end = pd.Timestamp("2022-01-03") + pd.Timedelta(days=days)
    return record(TERMDATE=end.date().isoformat(), TDATEUSE=end.replace(day=1).date().isoformat(), **overrides)


OPEN = {"STATUSCD": "S", "DISP": "-8.0", "TERMDATE": "1900-01-01", "TDATEUSE": ""}


def cohort(rows: list[dict]) -> pd.DataFrame:
    return ca.cohort(ia.clean(pd.DataFrame(rows).replace("", None)))


def test_stage_years_match_the_engine():
    for case_type, stages in sr.STAGE_YEARS.items():
        for stage, years in stages.items():
            assert years == float(_YEARS[case_type][stage])


def test_remaining_after_keeps_only_cases_still_open_at_that_age():
    c = cohort([
        ended_after(200),  # ended before 12 months: not in the discovery group
        ended_after(500),  # ended at about 16.4 months: 4.4 months remaining
        record(DISP="10.0", TERMDATE="2022-03-04"),  # transferred at 2 months: never open in court at 12
        record(**OPEN),  # still open on 2026-09-30
    ])
    pi = ca.groups(c)["pi"]
    months, ended = sr.remaining_after(pi, 12.0)
    assert len(months) == 2
    assert months.iloc[0] == pytest.approx(500 / ca.MONTH_DAYS - 12)
    assert ended.tolist() == [True, False]


def test_stage_tests_compare_remaining_time_with_the_stage_table():
    # 20 pi cases each ending 6 months after the 12-month mark: remaining median 6 months.
    rows = [ended_after(round(18 * ca.MONTH_DAYS)) for _ in range(20)]
    table = sr.stage_tests(cohort(rows)).set_index(["case_type", "stage"])
    discovery = table.loc[("pi", "discovery")]
    assert discovery["cases_open_at_age"] == 20
    assert discovery["public_median_months"] == pytest.approx(6.0, abs=0.05)
    assert discovery["model_median_months"] == pytest.approx(12 * 1.2 * 0.8825, abs=0.05)  # 12.7 months
    assert not discovery["stage_pass"]  # 12.7 / 6 = 2.1x
    settlement = table.loc[("pi", "settlement_talks")]
    assert settlement["cases_open_at_age"] == 0 and pd.isna(settlement["stage_pass"])  # all ended by 24 months
    assert pd.isna(table.loc[("mass_tort", "discovery"), "stage_pass"])  # no mass-tort cases at all


def test_recovery_splits_voluntary_dismissals_by_timing():
    c = cohort([
        ended_after(400, DISP="13.0"),  # settled: counts
        ended_after(60, DISP="12.0"),  # early voluntary dismissal: does not count
        ended_after(400, DISP="12.0"),  # late voluntary dismissal: counts
        ended_after(400, DISP="6.0", JUDGMENT="2.0"),  # judgment for defendant: does not count
        ended_after(400, DISP="6.0", JUDGMENT="1.0"),  # judgment for plaintiff: counts
    ])
    row = sr.recovery_tests(c).set_index("case_type").loc["pi"]
    assert (row["voluntary_early"], row["voluntary_late"]) == (1, 1)
    assert row["low"] == 0.4 and row["narrow_estimate"] == 0.6
    assert row["recovery_pass"]  # 65% is within 10 points of 60%
    assert (row["judged_cases"], row["plaintiff_win_rate"]) == (2, 0.5)


def test_markdown_sections():
    rows = [ended_after(round(18 * ca.MONTH_DAYS)) for _ in range(20)]
    c = cohort(rows)
    text = "\n".join(sr.markdown(sr.stage_tests(c), sr.recovery_tests(c)))
    assert "## Test 5: later stages" in text and "## Test 6: recovery, narrowed" in text
    assert "| `pi` | discovery (12 mo) | 20 | 12.7 mo | 6.0 mo | 2.12x | **miss** |" in text
    assert "| `mass_tort` | discovery (12 mo) | 0 | 52.9 mo" not in text  # stage medians, not filed
    assert "| `mass_tort` | discovery (12 mo) | 0 | 37.1 mo | n/a | n/a | not measurable |" in text
    assert "nan" not in text
