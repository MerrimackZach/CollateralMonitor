"""Tests for validation/jpml_parse.py, using lines copied from real JPML reports."""

import csv
from datetime import date

import jpml_parse as jp
import pytest

HEADER = [
    "United States Judicial Panel on Multidistrict Litigation Report Date: 5/16/2022",
    "MDL Statistics Report - Distribution of Pending MDL Dockets by Actions Pending",
    "District Judge (Title) Docket No. Litigation Actions Now",
    "Pending",
    "Total Actions",
]
ROUNDUP = "CAN Vince Chhabria (U.S. District Judge) MDL -2741   IN RE: Roundup Products Liability Litigation 4,061 4,290"
PARAQUAT = ("ILS Nancy J. Rosenstengel (Chief Judge, USDC) MDL -3004   IN RE: Paraquat Products Liability "
            "Litigation 1,153 1,276")
SMALL = "GAN Leigh Martin May (U.S. District Judge) MDL -2974   IN RE: Paragard IUD Products Liability Litigation 921 936"
GLUED = ("MN Donovan W. Frank (Sr. District Judge) MDL -2441   IN RE: Stryker Rejuvenate and ABG II Hip Implant "
         "Products Liability Litigation993,624")


def summaries(pending: tuple[int, int], total: tuple[int, int]) -> list[str]:
    """The report's two summary lines, for given (count, sum) pairs."""
    return [f"{pending[0]} MDLs with 1,000 or more Pending Actions 10.81% {pending[1]:,} 97.33%",
            f"{total[0]}   MDLs with 1,000 or more Actions 23.24% {total[1]:,} 98.52%"]


# Roundup + Paraquat: both have 1,000+ pending (4,061 + 1,153) and 1,000+ total (4,290 + 1,276).
SUMMARIES = summaries((2, 5_214), (2, 5_566))


def test_parses_date_rows_and_both_summaries():
    report = jp.parse_lines([*HEADER, ROUNDUP, PARAQUAT, SMALL, *SUMMARIES])
    assert report.report_date == date(2022, 5, 16)
    assert report.rows[0] == {"mdl": "2741", "litigation": "Roundup Products Liability Litigation",
                              "pending": 4061, "total": 4290}
    assert [r["mdl"] for r in report.rows] == ["2741", "3004", "2974"]
    assert report.summaries == {"pending": (2, 5214), "total": (2, 5566)}
    assert jp.check(report) == []


def test_row_without_court_code_at_a_page_break():
    line = "Vince Chhabria (U.S. District Judge) MDL -2741   IN RE: Roundup Products Liability Litigation 4,279 4,848"
    report = jp.parse_lines([*HEADER, line])
    assert report.rows == [{"mdl": "2741", "litigation": "Roundup Products Liability Litigation",
                            "pending": 4279, "total": 4848}]


def test_long_name_wrapped_onto_the_next_line():
    lines = [*HEADER,
             "CAN William H. Orrick, III (U.S. District Judge) MDL -2913   IN RE: Juul Labs, Inc., Marketing,",
             "Sales Practices, and Products Liability Litigation 5,102 7,068",
             ROUNDUP]
    report = jp.parse_lines(lines)
    assert report.rows[0]["litigation"] == "Juul Labs, Inc., Marketing, Sales Practices, and Products Liability Litigation"
    assert (report.rows[0]["pending"], report.rows[0]["total"]) == (5102, 7068)
    assert report.rows[1]["mdl"] == "2741"  # the next MDL is still read on its own


def test_splits_lists_every_well_formed_cut():
    assert jp.splits("993,624") == [(9, 93624), (99, 3624)]  # "993" + ",624" is not a number
    assert jp.splits("4,0614,290") == [(4061, 4290)]  # commas leave only one reading
    assert jp.splits("124") == [(1, 24)]  # 12 / 4 fails: pending above total
    assert jp.splits("026") == [(0, 26)]  # "02" is never how a count is printed
    assert jp.splits("1,0002,000") == [(1000, 2000)]


def test_glued_row_is_settled_by_the_total_summary():
    # With 99 / 3,624 the 1,000+ total-actions line holds 3 MDLs summing 5,566 + 3,624.
    lines = [*HEADER, ROUNDUP, PARAQUAT, GLUED, *summaries((2, 5_214), (3, 9_190))]
    report = jp.parse_lines(lines)
    stryker = report.rows[2]
    assert (stryker["pending"], stryker["total"]) == (99, 3624)
    assert stryker["litigation"].endswith("Hip Implant Products Liability Litigation")
    assert "options" not in stryker
    assert report.resolved == ["2441"]
    assert jp.check(report) == []


def test_glued_row_picks_the_other_split_when_the_summary_says_so():
    lines = [*HEADER, ROUNDUP, PARAQUAT, GLUED, *summaries((2, 5_214), (3, 5_566 + 93_624))]
    stryker = jp.parse_lines(lines).rows[2]
    assert (stryker["pending"], stryker["total"]) == (9, 93624)


def test_glued_row_that_no_split_explains_stops_the_script():
    with pytest.raises(ValueError, match="0 ways"):
        jp.parse_lines([*HEADER, ROUNDUP, PARAQUAT, GLUED, *summaries((2, 5_214), (3, 1))])
    with pytest.raises(ValueError, match="cannot settle"):
        jp.parse_lines([*HEADER, ROUNDUP, GLUED])  # no summary lines to decide with


def test_two_fitting_readings_are_settled_by_a_later_total():
    # Two glued rows that both read 99 / 3,624 or 9 / 93,624. The summary says two MDLs
    # have 1,000+ total actions summing 3,624 + 93,624: true whichever row gets which.
    twin = "XX Some Judge MDL -1111   IN RE: Twin Litigation993,624"
    tie = [*HEADER, GLUED, twin, *summaries((0, 0), (2, 3_624 + 93_624))]
    with pytest.raises(ValueError, match="2 ways"):
        jp.parse_lines(tie)
    report = jp.parse_lines(tie, later={"2441": 3_637})  # 2441's total in a later report
    stryker, other = report.rows
    assert (stryker["pending"], stryker["total"]) == (99, 3624)  # 93,624 would exceed 3,637
    assert (other["pending"], other["total"]) == (9, 93624)
    assert report.resolved == ["2441", "1111"]


def test_later_totals_takes_the_first_clean_report_after_a_date():
    early = [HEADER[0], GLUED]
    middle = [HEADER[0].replace("5/16/2022", "3/16/2023"),
              "MN Donovan W. Frank (Sr. District Judge) MDL -2441 IN RE: Stryker Litigation 80 3,630"]
    late = [HEADER[0].replace("5/16/2022", "5/1/2024"),
            "MN Donovan W. Frank (Sr. District Judge) MDL -2441 IN RE: Stryker Litigation 68 3,637", ROUNDUP]
    totals = jp.later_totals([late, early, middle], date(2022, 5, 16))
    assert totals == {"2441": 3630, "2741": 4290}
    assert jp.later_totals([late, early, middle], date(2024, 5, 1)) == {}


def test_glued_row_with_one_possible_split_needs_no_summary():
    line = "XX Some Judge MDL -1234   IN RE: Widget Litigation124"
    row = jp.parse_lines([*HEADER, line]).rows[0]
    assert (row["pending"], row["total"]) == (1, 24)


GOLD_KING_CLEAN = ("NM William P. Johnson (Chief Judge, USDC) MDL -2824 IN RE: Gold King Mine Release in San Juan "
                   "County, Colorado, on August 5, 2015 7 7")
GOLD_KING_GLUED = GOLD_KING_CLEAN.replace("2015 7 7", "201577")


def test_name_ending_in_digits_is_taken_off_using_another_report():
    names = jp.known_names([GOLD_KING_CLEAN])  # a later report where the row reads cleanly
    assert names == {"2824": "Gold King Mine Release in San Juan County, Colorado, on August 5, 2015"}
    report = jp.parse_lines([*HEADER, GOLD_KING_GLUED, ROUNDUP, *SUMMARIES], names)
    row = report.rows[0]
    assert (row["mdl"], row["pending"], row["total"]) == ("2824", 7, 7)
    assert report.rows[1]["mdl"] == "2741"  # the lines after it are not swallowed
    assert row["litigation"].endswith("on August 5, 2015")


def test_name_ending_in_digits_without_a_known_name_stops_the_script():
    with pytest.raises(ValueError, match="2824"):
        jp.parse_lines([*HEADER, GOLD_KING_GLUED])


def test_unreadable_rows_are_all_reported_and_do_not_swallow_the_next_one():
    lines = [*HEADER, "CAN Some Judge MDL -1234   IN RE: Broken Row With No Numbers", ROUNDUP,
             "CAN Other Judge MDL -5678   IN RE: Another Broken Row"]
    with pytest.raises(ValueError, match="1234.*5678"):
        jp.parse_lines(lines)


def test_main_lists_every_unreadable_report_and_writes_nothing(tmp_path, monkeypatch, capsys):
    raw = tmp_path / "raw"
    raw.mkdir()
    for name in ("jpml_2022-05-16.pdf", "jpml_2026-08-03.pdf"):
        (raw / name).write_bytes(b"stand-in")
    broken = [*HEADER, "CAN Some Judge MDL -1234   IN RE: Broken Row With No Numbers"]
    monkeypatch.setattr(jp, "read_pdf_lines", lambda path: broken)
    assert jp.main(raw, tmp_path / "out.csv") == 1
    out = capsys.readouterr().out
    assert out.count("FAILED") == 2 and "no CSV written" in out
    assert not (tmp_path / "out.csv").exists()


def test_check_flags_mismatches_and_missing_summaries():
    report = jp.parse_lines([*HEADER, ROUNDUP, SMALL, *SUMMARIES])  # Paraquat row missing
    assert jp.check(report) == [
        "MDLs with 1,000+ pending actions: report says (2, 5214), our rows give (1, 4061)",
        "MDLs with 1,000+ total actions: report says (2, 5566), our rows give (1, 4290)",
    ]
    assert jp.check(jp.parse_lines([*HEADER, ROUNDUP])) == [
        "no '1,000 or more' summary line for pending actions",
        "no '1,000 or more' summary line for total actions",
    ]


def test_rejects_missing_date_duplicates_and_impossible_counts():
    with pytest.raises(ValueError, match="Report Date"):
        jp.parse_lines([ROUNDUP])
    with pytest.raises(ValueError, match="twice"):
        jp.parse_lines([*HEADER, ROUNDUP, ROUNDUP])
    with pytest.raises(ValueError, match="pending above total"):
        jp.parse_lines([*HEADER, ROUNDUP.replace("4,061 4,290", "4,290 4,061")])


def test_write_csv_sorts_by_date_then_mdl(tmp_path):
    later = jp.parse_lines([HEADER[0].replace("5/16/2022", "8/3/2026"), ROUNDUP, PARAQUAT])
    earlier = jp.parse_lines([*HEADER, PARAQUAT, ROUNDUP])
    path = tmp_path / "counts.csv"
    assert jp.write_csv([later, earlier], path) == 4
    rows = list(csv.DictReader(path.open()))
    assert [(r["report_date"], r["mdl"]) for r in rows] == [
        ("2022-05-16", "2741"), ("2022-05-16", "3004"), ("2026-08-03", "2741"), ("2026-08-03", "3004")]
    assert rows[0]["pending"] == "4061"


def test_main_reads_every_report_and_flags_problems(tmp_path, monkeypatch, capsys):
    raw = tmp_path / "raw"
    raw.mkdir()
    assert jp.main(raw, tmp_path / "out.csv") == 1  # no PDFs yet
    assert "download.py" in capsys.readouterr().out

    (raw / "jpml_2022-05-16.pdf").write_bytes(b"stand-in")
    (raw / "jpml_2026-08-03.pdf").write_bytes(b"stand-in")
    texts = {
        "jpml_2022-05-16.pdf": [*HEADER, ROUNDUP, PARAQUAT, GLUED, *summaries((2, 5_214), (3, 9_190))],
        "jpml_2026-08-03.pdf": [HEADER[0].replace("5/16/2022", "8/3/2026"), ROUNDUP, SMALL],  # no summaries
    }
    monkeypatch.setattr(jp, "read_pdf_lines", lambda path: texts[path.name])
    texts["jpml_2022-05-16.pdf"].insert(-2, GOLD_KING_GLUED)  # its name comes from the 2026 report
    texts["jpml_2026-08-03.pdf"].append(GOLD_KING_CLEAN)
    assert jp.main(raw, tmp_path / "out.csv") == 1  # the 2026 stand-in has no summary lines
    out = capsys.readouterr().out
    assert "4,061 /   4,290" in out
    assert "glued numbers settled by the summaries: MDL 2441" in out
    assert "CHECK" in out
    rows = list(csv.DictReader((tmp_path / "out.csv").open()))
    assert len(rows) == 7
    assert {(r["report_date"], r["pending"]) for r in rows if r["mdl"] == "2824"} == {
        ("2022-05-16", "7"), ("2026-08-03", "7")}

    texts["jpml_2026-08-03.pdf"] += summaries((1, 4_061), (1, 4_290))
    assert jp.main(raw, tmp_path / "out.csv") == 0


def test_read_pdf_lines_reads_a_real_pdf(tmp_path):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    path = tmp_path / "report.pdf"
    page = canvas.Canvas(str(path), pagesize=letter)
    page.drawString(20, 750, HEADER[0])
    page.drawString(20, 700, ROUNDUP)
    page.save()
    report = jp.parse_lines(jp.read_pdf_lines(path))
    assert report.rows[0]["pending"] == 4061
