"""Checking a firm's case CSV (app/case_import.py, docs/case_import.md): no database, nothing saved."""
from datetime import date
from decimal import Decimal

import pytest

from app import case_import as ci

TODAY = date(2026, 12, 29)
HEAD = "case_type,stage,filed_date,projected_fee,jurisdiction"


def check(text, **kw):
    return ci.check_csv(text, today=TODAY, **kw)


def messages(report):
    return [(i.line, i.column, i.message) for i in report.errors]


def test_the_template_is_valid():
    report = check(ci.TEMPLATE)
    assert report.ok and len(report.rows) == 3 and not report.warnings
    first = report.rows[0]
    assert first == ci.ImportRow(line=2, case_type="pi", stage="discovery", filed_date=date(2024, 3, 15),
                                 projected_fee=Decimal("150000.00"), jurisdiction="NY", reference="C-0001",
                                 fee_share=Decimal("1.0000"), stage_date=date(2025, 1, 10))
    assert report.rows[1].mdl_docket == "2738" and report.rows[1].fee_share == Decimal("0.6667")


def test_a_firms_own_spellings_are_understood():
    text = ("Type,Status,Date Filed,Expected Fee,State,Ref,Share\n"
            "Personal Injury,Mediation,3/15/2024,\"$150,000\",ny,A-1,66.67%\n"
            "Class Action,Depositions,11/30/22,2500000,CA,A-2,40\n")
    report = check(text)
    assert report.ok, messages(report)
    a, b = report.rows
    assert (a.case_type, a.stage, a.filed_date, a.projected_fee, a.jurisdiction, a.fee_share) == (
        "pi", "settlement_talks", date(2024, 3, 15), Decimal("150000.00"), "NY", Decimal("0.6667"))
    assert (b.case_type, b.stage, b.filed_date, b.fee_share) == ("class_action", "discovery", date(2022, 11, 30),
                                                                  Decimal("0.4000"))


def test_the_firm_can_map_its_own_stage_names():
    text = f"{HEAD}\npi,Phase 2,2024-01-01,1000,NY\n"
    assert not check(text).ok
    report = check(text, stage_names={"Phase 2": "discovery"})
    assert report.ok and report.rows[0].stage == "discovery"
    bad = check(text, stage_names={"Phase 2": "trial"})
    assert "can only map to" in bad.errors[0].message


@pytest.mark.parametrize("column, why", [("Client Name", "client names"), ("Plaintiff", "party names"),
                                         ("Docket No", "docket numbers"), ("Case Number", "court case numbers"),
                                         ("SSN", "Social Security numbers"), ("Home Address", "addresses"),
                                         ("Notes", "free-text notes"), ("Assigned Attorney", "people's names")])
def test_identifying_columns_are_refused_by_name(column, why):
    report = check(f"{HEAD},{column}\npi,filed,2024-01-01,1000,NY,x\n")
    assert not report.ok and not report.rows
    assert report.errors[0].column == column and why in report.errors[0].message


def test_unknown_and_missing_columns():
    report = check("case_type,stage,filed_date,projected_fee,Color\npi,filed,2024-01-01,1000,red\n")
    found = messages(report)
    assert (1, "Color", "Unknown column 'Color'. Use only: " + ", ".join(ci.COLUMNS)) in found
    assert (1, "jurisdiction", "Missing the required column jurisdiction") in found
    assert check("Type,case_type,stage,filed_date,projected_fee,jurisdiction\n").errors[0].message == (
        "Two columns both mean case_type")


@pytest.mark.parametrize("value, what", [("1:23-cv-04567", "federal docket number"), ("23-cv-1234", "docket number"),
                                         ("jane@example.com", "email address"), ("123-45-6789", "Social Security"),
                                         ("(716) 555-0100", "phone number")])
def test_identifying_values_are_refused_anywhere(value, what):
    report = check(f"{HEAD},reference\npi,filed,2024-01-01,1000,NY,{value}\n")
    assert not report.ok and what in report.errors[0].message
    assert value not in report.errors[0].message  # the message never repeats what it found


def test_every_problem_in_a_row_is_reported():
    report = check(f"{HEAD},mdl_docket,fee_share,stage_date\nboat,trial,2099-01-01,-5,ZZ,27,150,someday\n")
    columns = [i.column for i in report.errors]
    assert columns == ["case_type", "stage", "filed_date", "projected_fee", "jurisdiction", "mdl_docket", "fee_share",
                       "stage_date"]
    assert all(i.line == 2 for i in report.errors)


def test_value_rules():
    def one(row, header=HEAD):
        return messages(check(f"{header}\n{row}\n"))
    assert one(",filed,2024-01-01,1000,NY") == [(2, "case_type", "Required")]
    assert one("pi,filed,15 March 2024,1000,NY")[0][2].startswith("Use a date like")
    assert one("pi,filed,2024-01-01,0,NY") == [(2, "projected_fee", "Must be more than 0")]
    assert one("pi,filed,2024-01-01,1000,NY,2738", HEAD + ",mdl_docket") == [
        (2, "mdl_docket", "Only a mass tort can belong to an MDL")]
    assert one("pi,filed,2024-06-01,1000,NY,2024-01-01", HEAD + ",stage_date") == [
        (2, "stage_date", "Can't be before the filing date")]
    assert one("pi,filed,2024-01-01,1000,NY,a b", HEAD + ",reference")[0][1] == "reference"
    assert one("pi,filed,2024-01-01,1000,NY,0%", HEAD + ",fee_share")[0][2].startswith("Must be more than 0")


def test_duplicates():
    text = (f"{HEAD},reference\npi,filed,2024-01-01,1000,NY,R1\npi,filed,2024-01-01,1000,NY,R2\n"
            "pi,filed,2024-01-01,1000,NY,r1\n")
    report = check(text)
    assert messages(report) == [(4, "reference", "Reference r1 is also on line 2")]
    assert [(w.line, w.message) for w in report.warnings] == [(3, "Same details as line 2: a duplicate?")]
    again = check(f"{HEAD},reference\npi,filed,2024-01-01,1000,NY,OLD-7\n", existing_references={"old-7"})
    assert messages(again) == [(2, "reference", "The firm already has a case OLD-7")]


def test_stale_cases_are_flagged_not_refused():
    report = check(f"{HEAD},stage_date\npi,filed,2019-06-01,1000,NY,\npi,discovery,2020-01-01,1000,NY,2022-01-01\n")
    assert report.ok and len(report.rows) == 2
    assert [(w.line, w.column) for w in report.warnings] == [(2, "stage"), (3, "stage_date")]
    assert "7.6 years after filing" in report.warnings[0].message


def test_file_level_problems():
    assert check("").errors[0].message == "The file is empty"
    assert check(f"{HEAD}\n").errors[0].message == "The file has a header but no cases"
    assert check(f"{HEAD}\npi,filed\n").errors[0].message == "Has 2 values but there are 5 columns"
    assert "larger than" in check("x" * (ci.MAX_BYTES + 1)).errors[0].message
    assert "UTF-8" in check(b"case_type\xff\xfe").errors[0].message
    many = f"{HEAD}\n" + "pi,filed,2024-01-01,1000,NY\n" * (ci.MAX_ROWS + 1)
    assert "More than 5,000 cases" in check(many).errors[-1].message


def test_excel_quirks():
    """Excel's byte-order mark and blank lines don't get in the way."""
    report = check(("\ufeff" + ci.TEMPLATE + "\n,,,,,,,,\n").encode())
    assert report.ok and len(report.rows) == 3
