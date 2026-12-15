"""Tests for validation/export_public_cases.py (comparable cases, step 1)."""

import export_public_cases as ex
import idb_analysis as ia
import pandas as pd


def record(**overrides) -> dict:
    """A settled personal-injury case filed 2022-01-03, ended a year later."""
    base = {"DISTRICT": "71", "NOS": "350.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "13.0",
            "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "-8", "STATUSCD": "L", "FILEDATE": "2022-01-03",
            "TERMDATE": "2023-01-03", "TDATEUSE": "2023-01-01"}
    return {**base, **overrides}


OPEN = {"STATUSCD": "S", "DISP": "-8.0", "TERMDATE": "1900-01-01", "TDATEUSE": ""}


def rows() -> list[dict]:
    return [
        record(),  # settled PI case
        record(DISP="12.0", TERMDATE="2022-02-01", TDATEUSE="2022-02-01", PROSE="1.0"),  # early voluntary dismissal
        record(DISP="10.0", TERMDATE="2022-03-04", TDATEUSE="2022-03-01"),  # transferred: still going elsewhere
        record(**OPEN, PROSE="-8.0"),  # still open
        record(NOS="365.0", ORIGIN="13.0", MDLDOCK="02885", DISP="18.0", TERMDATE="2022-01-03",
               TDATEUSE="2022-01-01"),  # mass tort, paper closure on the day of filing
        record(NOS="350.0", FILEDATE="2020-05-01"),  # filed before the cohort starts: left out
    ]


def test_public_cases_columns_and_values():
    cases = ex.public_cases(ia.clean(pd.DataFrame(rows()).replace("", None)))
    assert list(cases.columns) == ex.COLUMNS and len(cases) == 5
    pi = cases[cases["case_type"].eq("pi")].reset_index(drop=True)
    assert pi["resolved"].tolist() == [1, 1, 0, 0]
    assert pi["recovered"].tolist()[:2] == [1, 0] and pi["recovered"].isna().tolist()[2:] == [True, True]
    assert pi["pro_se"].tolist() == ["no", "yes", "no", "unknown"]
    assert pi.loc[3, "outcome"] == "still open" and pi.loc[2, "outcome"] == "transferred or remanded"
    assert pi.loc[0, "followed_months"] == round(365 / ia.MONTH_DAYS, 3)
    mt = cases[cases["case_type"].eq("mass_tort")].iloc[0]
    assert (mt["mdl_docket"], mt["paper_closure"], mt["resolved"], mt["followed_months"]) == ("2885", 1, 1, 0.0)
    assert pd.isna(cases[cases["case_type"].eq("pi")].iloc[0]["mdl_docket"])


def test_main_writes_the_file(tmp_path, capsys):
    slim, out = tmp_path / "slim.csv.gz", tmp_path / "public_cases.csv.gz"
    assert ex.main(slim, out) == 1  # no slim file yet
    pd.DataFrame(rows()).to_csv(slim, index=False)
    assert ex.main(slim, out) == 0
    written = pd.read_csv(out, dtype={"mdl_docket": str})
    assert len(written) == 5 and set(written["case_type"]) == {"pi", "mass_tort"}
    assert "5 cases" in capsys.readouterr().out
