"""Tests for validation/idb_analysis.py, on small hand-made records shaped like
the slim IDB file (text columns, -8 for missing, 1900-01-01 on pending rows)."""

import math

import idb_analysis as ia
import pandas as pd
import pytest


def record(**overrides) -> dict:
    """One terminated, non-MDL, other-category case filed 2023-01-02, ended 2023-07-03."""
    base = {
        "DISTRICT": "71", "NOS": "190.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "13.0", "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "-8", "STATUSCD": "L",
        "FILEDATE": "2023-01-02", "TERMDATE": "2023-07-03", "TDATEUSE": "2023-07-01",
    }
    return {**base, **overrides}


def pending_record(**overrides) -> dict:
    return record(DISP="-8.0", STATUSCD="S", TERMDATE="1900-01-01", TDATEUSE="", **overrides)


def frame(rows: list[dict]) -> pd.DataFrame:
    return ia.clean(pd.DataFrame(rows).replace("", None))


def test_every_disposition_code_has_exactly_one_outcome():
    codes = [c for group in ia.OUTCOMES.values() for c in group]
    assert sorted(codes) == list(range(21))  # 0 to 20, each once


def test_fiscal_year_starts_in_october():
    dates = pd.to_datetime(pd.Series(["2024-09-30", "2024-10-01", "2025-01-15"]))
    assert ia.fiscal_year(dates).tolist() == [2024, 2025, 2025]


def test_clean_types_labels_and_durations():
    df = frame([
        record(),
        record(NOS="365.0", ORIGIN="13.0", DISP="12.0"),
        record(NOS="350.0", CLASSACT="1.0", DISP="7.0", TDATEUSE="2023-10-01"),
        pending_record(NOS="368.0"),
    ])
    assert df["terminated"].tolist() == [True, True, True, False]
    assert df["district"].tolist() == ["71"] * 4
    assert df["case_group"].tolist() == ["other", "product liability", "personal injury", "product liability"]
    assert df["mdl"].tolist() == [False, True, False, False]
    assert df["class_action"].tolist() == [False, False, True, False]
    assert df["outcome"].tolist()[:3] == ["settled", "voluntary dismissal", "trial verdict"]
    assert df["fy_ended"].tolist()[:3] == [2023, 2023, 2024]
    assert df["months"][0] == pytest.approx(182 / ia.MONTH_DAYS)  # 2 Jan to 3 Jul = 182 days

    # The pending row's 1900-01-01 placeholder never becomes a date or a duration.
    assert pd.isna(df["ended"][3]) and pd.isna(df["months"][3])
    assert pd.isna(df["fy_ended"][3]) and pd.isna(df["outcome"][3])


def test_mdl_flag_uses_origin_or_docket_number():
    df = frame([
        record(ORIGIN="6.0"),  # transferred in by the JPML
        record(ORIGIN="13.0"),  # filed directly into an MDL, no docket number recorded
        record(MDLDOCK="2592"),  # older direct filing: ORIGIN 1 but an MDL docket number
        record(MDLDOCK=" 2244.0 "),  # stray spaces and a decimal are tidied
        record(),  # ordinary case
        record(MDLDOCK=""),  # blank docket is not an MDL
    ])
    assert df["mdl"].tolist() == [True, True, True, True, False, False]
    assert df["mdl_docket"].tolist()[2:4] == ["2592", "2244"]
    assert df["mdl_docket"][:2].isna().all() and df["mdl_docket"][4:].isna().all()


def test_case_ending_before_filing_keeps_count_but_not_duration():
    df = frame([record(TERMDATE="2022-12-31"), record()])
    assert df["bad_dates"].tolist() == [True, False]
    assert pd.isna(df["months"][0]) and not pd.isna(df["months"][1])
    assert ia.durations(df).loc[0, "cases"] == 1  # only cases with a usable duration


def test_clean_rejects_bad_codes():
    with pytest.raises(ValueError, match="DISP"):
        frame([record(DISP="99.0")])
    with pytest.raises(ValueError, match="STATUSCD"):
        frame([record(STATUSCD="X")])


def test_c5_check_applies_the_exclusions():
    rows = [record(TERMDATE="2025-01-02", TDATEUSE="2025-01-01") for _ in range(3)]
    rows += [record(NOS=str(nos) + ".0", TERMDATE="2025-01-02", TDATEUSE="2025-01-01")
             for nos in (530, 463, 210)]  # excluded: prisoner, alien detainee, condemnation
    rows += [record()]  # different fiscal year (2023)
    rows += [pending_record()]
    cases, median = ia.c5_check(frame(rows), 2025)
    assert cases == 3
    assert median == round(731 / ia.MONTH_DAYS, 1)  # 2023-01-02 to 2025-01-02 is 731 days


def test_durations_splits_mdl_and_hides_small_groups():
    rows = [record(ORIGIN="13.0", TERMDATE=f"2024-0{m}-02") for m in range(1, 10)]  # 9 MDL cases
    rows += [record(TERMDATE="2023-01-12")] * 10 + [record(TERMDATE="2023-01-22")] * 10
    table = ia.durations(frame(rows))

    mdl = table[table["mdl"]].iloc[0]
    assert mdl["cases"] == 9 and math.isnan(mdl["median_months"])  # under MIN_CASES: blank

    rest = table[~table["mdl"]].iloc[0]
    assert rest["cases"] == 20
    assert rest["median_months"] == round(15 / ia.MONTH_DAYS, 1)  # halfway between 10 and 20 days
    assert set(table.columns) >= {"fy_ended", "case_group", "mdl", "class_action", "p25_months", "p75_months"}


def test_outcome_shares_add_up_to_one_per_group():
    rows = [record(DISP="13.0")] * 3 + [record(DISP="12.0")] + [record(ORIGIN="6.0", DISP="10.0")] * 2
    table = ia.outcomes(frame(rows))
    for _, group in table.groupby(["fy_ended", "case_group", "mdl", "class_action"]):
        assert group["share"].sum() == pytest.approx(1.0)
    settled = table[(table["outcome"] == "settled") & ~table["mdl"]].iloc[0]
    assert settled["cases"] == 3 and settled["share"] == 0.75


def test_pending_counts_cases_open_three_years_or_more():
    rows = [pending_record(FILEDATE="2023-09-30"), pending_record(FILEDATE="2023-10-01"),
            pending_record(FILEDATE="2010-05-05"), record()]
    table = ia.pending(frame(rows), as_of=pd.Timestamp("2026-09-30"))
    row = table.iloc[0]
    assert row["cases"] == 3  # the terminated case is not counted
    assert row["three_years_plus"] == 2  # 2010, and 2023-09-30 (3 years and a day); 2023-10-01 is just under
    assert row["share_three_years_plus"] == round(2 / 3, 4)
    assert row["as_of"] == "2026-09-30"


def test_tables_leave_out_types_excluded_from_c5():
    rows = [record()] * 12 + [record(NOS="530.0")] * 12 + [pending_record(NOS="530.0")]
    df = frame(rows)
    assert ia.durations(df)["cases"].sum() == 12
    assert ia.outcomes(df)["cases"].sum() == 12
    assert ia.pending(df).empty


def test_write_outputs_creates_three_tidy_files(tmp_path):
    rows = [record()] * 12 + [pending_record()]
    paths = ia.write_outputs(frame(rows), tmp_path)
    assert sorted(paths) == ["idb_durations.csv", "idb_outcomes.csv", "idb_pending.csv"]
    durations = pd.read_csv(paths["idb_durations.csv"])
    assert durations.loc[0, "cases"] == 12


def test_main_reports_a_missing_source(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ia, "SOURCE", tmp_path / "nope.csv.gz")
    assert ia.main() == 1
    assert "extract_idb.py" in capsys.readouterr().out


def test_main_fails_when_c5_does_not_match(monkeypatch, tmp_path):
    source = tmp_path / "slim.csv.gz"
    pd.DataFrame([record(TERMDATE="2025-01-02", TDATEUSE="2025-01-01")] * 12).to_csv(source, index=False)
    monkeypatch.setattr(ia, "SOURCE", source)
    monkeypatch.setattr(ia, "OUTPUT", tmp_path / "out")
    monkeypatch.setattr(ia, "write_outputs", lambda df: {})
    assert ia.main() == 1  # 12 cases is not the published 355,243
    monkeypatch.setattr(ia, "C5_PUBLISHED", {2025: (12, round(731 / ia.MONTH_DAYS, 1))})
    assert ia.main() == 0
