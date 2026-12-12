"""Tests for validation/case_studies.py, on small hand-made JPML counts and IDB records."""

from datetime import date

import case_studies as cs
import idb_analysis as ia
import pandas as pd
import pytest

COUNTS = pd.DataFrame(
    [
        ("2025-06-02", "2741", "Roundup Products Liability Litigation", 4_400, 5_000),
        ("2025-06-02", "3004", "Paraquat Products Liability Litigation", 6_000, 7_500),
        ("2025-06-02", "9999", "Some Other Litigation", 10, 20),
        ("2026-01-05", "2741", "Roundup Products Liability Litigation", 4_500, 5_200),
        ("2026-06-01", "2741", "Roundup Products Liability Litigation", 3_900, 5_300),
        ("2026-06-01", "3004", "Paraquat Products Liability Litigation", 6_600, 8_400),
    ],
    columns=["report_date", "mdl", "litigation", "pending", "total"],
)


def idb_record(**overrides) -> dict:
    base = {"DISTRICT": "65", "NOS": "365.0", "ORIGIN": "1.0", "CLASSACT": "-8.0", "DISP": "10.0", "JUDGMENT": "-8.0", "PROSE": "0.0", "MDLDOCK": "2741",
            "STATUSCD": "L", "FILEDATE": "2024-01-01", "TERMDATE": "2024-01-22", "TDATEUSE": "2024-01-01"}
    return {**base, **overrides}


def test_mdl_table_keeps_the_case_studies_and_adds_resolved():
    table = cs.mdl_table(COUNTS)
    assert set(table["mdl"]) == {"2741", "3004"}  # MDL 9999 dropped
    first = table.iloc[0]
    assert (first["name"], first["report_date"]) == ("Roundup", "2025-06-02")
    assert first["resolved"] == 600 and first["resolved_share"] == 0.12
    assert table["report_date"].tolist()[:3] == ["2025-06-02", "2026-01-05", "2026-06-01"]  # sorted per MDL


def test_summarize_finds_first_last_peak_and_last_year():
    s = cs.summarize(cs.mdl_table(COUNTS), "2741")
    assert s["first"]["report_date"] == "2025-06-02" and s["last"]["report_date"] == "2026-06-01"
    assert (s["peak_pending"], s["peak_date"]) == (4_500, "2026-01-05")
    assert s["year_base_date"] == "2025-06-02"  # 364 days earlier: counts as a year
    assert s["new_actions_last_year"] == 300  # 5,300 - 5,000
    assert s["resolved_last_year"] == 800  # (5,300 - 3,900) - (5,000 - 4,400)


def test_summarize_without_a_full_year_of_reports():
    short = COUNTS[COUNTS["report_date"] >= "2026-01-05"]
    s = cs.summarize(cs.mdl_table(short), "2741")
    assert s["year_base_date"] is None and s["new_actions_last_year"] is None
    with pytest.raises(ValueError, match="1234"):
        cs.summarize(cs.mdl_table(COUNTS), "1234")


def test_idb_table_measures_transfers_and_untagged_mdl_court_records():
    rows = [idb_record()] * 3  # closed in a sending court by MDL transfer, 21 days after filing
    rows += [idb_record(DISP="12.0", TERMDATE="2024-03-01")]  # one tagged record that ended otherwise
    rows += [idb_record(STATUSCD="S", DISP="-8.0", TERMDATE="1900-01-01", TDATEUSE="")]  # still open
    # In the Roundup court (N.D. Cal., district 71): MDL product-liability cases, one with a docket number.
    rows += [idb_record(DISTRICT="71", ORIGIN="6.0", MDLDOCK="-8", DISP="12.0")] * 4
    rows += [idb_record(DISTRICT="71", ORIGIN="6.0", MDLDOCK="3047", DISP="12.0")]
    rows += [idb_record(DISTRICT="71", ORIGIN="1.0", MDLDOCK="-8", DISP="12.0")]  # not MDL: not counted
    rows += [idb_record(MDLDOCK="3004", DISTRICT="54", ORIGIN="13.0", DISP="10.0")]
    df = ia.clean(pd.DataFrame(rows).replace("", None))
    table = cs.idb_table(df).set_index("mdl")

    roundup = table.loc["2741"]
    assert (roundup["tagged_records"], roundup["tagged_closed"], roundup["tagged_closed_by_transfer"]) == (5, 4, 3)
    assert roundup["median_months_to_close"] == round(21 / ia.MONTH_DAYS, 1)
    assert (roundup["mdl_court"], roundup["court_mdl_records"], roundup["court_records_with_docket"]) == (
        "N.D. Cal.", 5, 1)

    paraquat = table.loc["3004"]
    assert (paraquat["tagged_records"], paraquat["mdl_court"], paraquat["court_mdl_records"]) == (1, "S.D. Ill.", 1)


def test_markdown_carries_the_computed_numbers(tmp_path):
    table = cs.mdl_table(COUNTS)
    summaries = [cs.summarize(table, m) for m in cs.STUDIES]
    df = ia.clean(pd.DataFrame([idb_record()] * 3).replace("", None))
    doc = tmp_path / "case_studies.md"
    cs.write_markdown(summaries, cs.idb_table(df), doc, today=date(2026, 12, 11))
    text = doc.read_text()
    assert "on 2026-12-11" in text
    assert "| Roundup (2741) | 2025-06-02 | 4,400 / 5,000 | 12.0% | 2026-06-01 | 3,900 / 5,300 | 26.4% |" in text
    assert "300 new actions and 800 resolved (since 2025-06-02)" in text
    assert "| Roundup (2741) | 3 | 3 of 3 (100.0%) | 0.7 | N.D. Cal. | 0 | 0 |" in text
    assert "cannot be tied to Roundup" in text

    cs.write_markdown(summaries, None, doc, today=date(2026, 12, 11))
    assert "IDB section skipped" in doc.read_text()


def test_main_writes_everything_and_skips_a_missing_idb(tmp_path, monkeypatch, capsys):
    counts = tmp_path / "counts.csv"
    assert cs.main(counts) == 1  # no counts file yet
    COUNTS.to_csv(counts, index=False)
    for name, value in {"MDL_OUT": "mdl.csv", "IDB_OUT": "idb.csv", "DOC": "doc.md"}.items():
        monkeypatch.setattr(cs, name, tmp_path / value)

    assert cs.main(counts, slim=tmp_path / "missing.csv.gz", today=date(2026, 12, 11)) == 0
    out = capsys.readouterr().out
    assert "Roundup" in out and "IDB part skipped" in out
    assert len(pd.read_csv(tmp_path / "mdl.csv")) == 5
    assert not (tmp_path / "idb.csv").exists()

    slim = tmp_path / "slim.csv.gz"
    pd.DataFrame([idb_record()] * 3).to_csv(slim, index=False)
    assert cs.main(counts, slim=slim, today=date(2026, 12, 11)) == 0
    idb = pd.read_csv(tmp_path / "idb.csv", dtype={"mdl": str}).set_index("mdl")
    assert idb.loc["2741", "tagged_closed_by_transfer"] == 3
    assert "## Why the FJC Integrated Database cannot show" in (tmp_path / "doc.md").read_text()
