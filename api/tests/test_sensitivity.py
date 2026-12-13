"""Tests for validation/sensitivity.py and the censored_codes option of the cohort."""

from datetime import date

import compare_assumptions as ca
import idb_analysis as ia
import pandas as pd
import sensitivity as sv


def record(**overrides) -> dict:
    """A personal-injury case filed 2022-01-03."""
    base = {"DISTRICT": "3C", "NOS": "350.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "13.0",
            "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "-8", "STATUSCD": "L", "FILEDATE": "2022-01-03",
            "TERMDATE": "2023-01-03", "TDATEUSE": "2023-01-01"}
    return {**base, **overrides}


SAME_DAY_CLOSING = {"DISP": "18.0", "TERMDATE": "2022-01-03", "TDATEUSE": "2022-01-01"}


def rows() -> list[dict]:
    """20 cases settled after a year, 20 statistically closed the day they were filed."""
    return [record() for _ in range(20)] + [record(**SAME_DAY_CLOSING) for _ in range(20)]


def test_cohort_can_censor_more_codes():
    df = ia.clean(pd.DataFrame(rows()))
    assert ca.cohort(df)["resolved"].sum() == 40  # registered: closings count as resolved
    censored = ca.cohort(df, censored_codes=sv.VERSIONS["closings censored"])
    assert censored["resolved"].sum() == 20
    assert censored["followed_months"].tolist() == ca.cohort(df)["followed_months"].tolist()  # same follow-up


def test_measures_under_both_versions():
    table, stages = sv.evaluate(ia.clean(pd.DataFrame(rows())))
    pi = table[table["case_type"].eq("pi")].set_index("version")
    assert pi.loc["registered", "closings_counted_resolved"] == 20
    assert pi.loc["closings censored", "closings_counted_resolved"] == 0
    assert pi.loc["registered", "median_months"] == 0.0  # half the cases "ended" on day one
    assert pi.loc["closings censored", "median_months"] == 12.0
    assert (pi.loc["registered", "narrow_recovery"], pi.loc["closings censored", "narrow_recovery"]) == (0.5, 1.0)
    assert len(stages) == 12  # 3 case types x 2 stages x 2 versions


def test_markdown_and_main(tmp_path, monkeypatch, capsys):
    slim = tmp_path / "slim.csv.gz"
    pd.DataFrame(rows()).to_csv(slim, index=False)
    for name, value in {"DOC": "doc.md", "TABLE": "table.csv", "STAGES": "stages.csv"}.items():
        monkeypatch.setattr(sv, name, tmp_path / value)
    assert sv.main(tmp_path / "missing.csv.gz") == 1
    assert sv.main(slim, today=date(2026, 12, 13)) == 0
    text = (tmp_path / "doc.md").read_text()
    assert "on 2026-12-13" in text
    assert "| `pi` | 20 of 40 (50.0%) | 0.0 / 12.0 | 0.0% / 0.0% | 50.0% / 100.0% |" in text
    assert "| `mass_tort` | 0 of 0 (n/a) | not reached / not reached |" in text
    assert "## Test 5 under both versions" in text and "nan" not in text
    assert len(pd.read_csv(tmp_path / "table.csv")) == 6
    assert "wrote docs/doc.md" in capsys.readouterr().out
