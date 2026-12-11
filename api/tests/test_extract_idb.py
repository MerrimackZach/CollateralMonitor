"""Tests for validation/extract_idb.py. The SAS reader is replaced by small
in-memory chunks, so no real IDB file is needed."""

import gzip

import extract_idb as ex
import pandas as pd
import pytest


def chunk(rows: list[dict]) -> pd.DataFrame:
    """A chunk shaped like the IDB: every KEEP column plus the two name columns."""
    base = {col: -8 for col in ex.KEEP}
    base.update({"PLT": "SMITH", "DEF": "ACME CORP", "COUNTY": "11001"})
    frame = pd.DataFrame([{**base, **r} for r in rows])
    for col in ex.DATE_COLUMNS:
        frame[col] = pd.to_datetime(frame[col].where(frame[col] != -8))
    return frame


ROWS_A = [
    {"DOCKET": "0100001", "NOS": 365, "DISP": 13, "FILEDATE": "2021-01-04",
     "TERMDATE": "2023-02-01", "STATUSCD": "L", "TAPEYEAR": 2023},
    {"DOCKET": "0100002", "NOS": 365, "DISP": -8, "FILEDATE": "2024-05-06",
     "STATUSCD": "S", "TAPEYEAR": 2026},
]
ROWS_B = [
    {"DOCKET": "0100003", "NOS": 190, "DISP": 12, "FILEDATE": "2022-03-01",
     "TERMDATE": "2022-09-30", "STATUSCD": "L", "TAPEYEAR": 2022},
]


def test_extract_keeps_columns_drops_names_and_counts(tmp_path):
    dest = tmp_path / "slim.csv.gz"
    summary = ex.extract_chunks([chunk(ROWS_A), chunk(ROWS_B)], dest)

    out = pd.read_csv(dest, dtype=str)
    assert list(out.columns) == ex.KEEP  # exactly the kept columns, in order
    assert not {"PLT", "DEF", "COUNTY"} & set(out.columns)
    with gzip.open(dest, "rt") as f:
        text = f.read()
    assert "SMITH" not in text and "ACME" not in text  # names never written anywhere

    assert len(out) == 3 and summary.rows == 3
    assert out["DOCKET"].tolist() == ["0100001", "0100002", "0100003"]  # leading zeros kept
    assert out.loc[0, "FILEDATE"] == "2021-01-04"  # dates as plain ISO dates
    assert pd.isna(out.loc[1, "TERMDATE"])  # pending: no termination date
    assert out.loc[1, "DISP"] == "-8"  # codes kept as published

    assert summary.pending == 1
    assert summary.counts["STATUSCD"] == {"L": 2, "S": 1}
    assert summary.counts["DISP"]["13"] == 1


def test_missing_column_fails_and_leaves_no_file(tmp_path):
    dest = tmp_path / "slim.csv.gz"
    bad = chunk(ROWS_A).drop(columns=["DISP"])
    with pytest.raises(ValueError, match="DISP"):
        ex.extract_chunks([bad], dest)
    assert not dest.exists()
    assert not dest.with_name(dest.name + ".part").exists()


def test_empty_source_fails(tmp_path):
    with pytest.raises(ValueError, match="no rows"):
        ex.extract_chunks([], tmp_path / "slim.csv.gz")


def test_name_columns_are_never_in_keep():
    assert not ex.NAME_COLUMNS & set(ex.KEEP)
    assert set(ex.DATE_COLUMNS) <= set(ex.KEEP)
    assert set(ex.COUNTED) <= set(ex.KEEP)


def test_report_lists_counts_largest_first():
    summary = ex.Summary(rows=3, pending=1)
    summary.counts["DISP"].update(["13", "13", "12"])
    text = ex.report(summary)
    assert "rows: 3" in text and "no termination date: 1" in text
    assert text.index("13") < text.index("12")


def test_main_explains_a_missing_source(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ex, "SOURCE", tmp_path / "nope.sas7bdat")
    assert ex.main() == 1
    assert "unzip" in capsys.readouterr().out
