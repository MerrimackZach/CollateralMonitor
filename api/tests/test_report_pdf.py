"""Tests for the PDF summary. Each PDF is read back with pypdf."""
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from app.report import gather_report
from app.report_pdf import label, millions, money, pct, ratio, render_pdf

DEMO_FIRMS = ("Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie")


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def read(pdf: bytes) -> PdfReader:
    return PdfReader(BytesIO(pdf))


def text_of(pdf: bytes) -> str:
    return " ".join(page.extract_text() for page in read(pdf).pages)


def new_firm(client, name, outstanding="0"):
    r = client.post(
        "/firms",
        json={
            "name": name,
            "state": "IL",
            "commitment_amount": "1000000",
            "outstanding_balance": outstanding,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_number_formats():
    assert money(Decimal("2861249.40")) == "$2,861,249"
    assert money("138751.00") == "$138,751"
    assert millions(5_352_218.0) == "$5.35M"
    assert pct(0.0649) == "6.5%"
    assert ratio(Decimal("2.666")) == "2.67x"
    assert ratio(None) == "n/a"
    assert label("class_action") == "Class action"
    assert label("pi") == "PI"


@pytest.mark.parametrize("name", DEMO_FIRMS)
def test_each_demo_firm_fits_on_one_page(client, session, name):
    pdf = render_pdf(gather_report(session, firm_id_named(client, name)))
    assert pdf.startswith(b"%PDF")  # every PDF file begins with these bytes
    assert len(read(pdf).pages) == 1


def test_bravo_shows_the_api_numbers(client, session):
    fid = firm_id_named(client, "Demo Firm Bravo")
    report = gather_report(session, fid, as_of=date(2026, 12, 3))
    text = text_of(render_pdf(report))

    assert "Demo Firm Bravo" in text
    assert "December 3, 2026" in text
    assert "BREACH" in text
    # Bravo's borrowing base and deficiency from the handoff doc.
    assert "$2,861,249" in text
    assert "$138,751" in text
    # The high-correlation P10, formatted the way the table shows it.
    assert millions(report.simulations[2].run.p10) in text


def test_pdf_title_names_the_firm(client, session):
    report = gather_report(session, firm_id_named(client, "Demo Firm Alpha"))
    assert read(render_pdf(report)).metadata.title == (
        "Collateral Summary: Demo Firm Alpha"
    )


def test_empty_firm_without_a_loan_still_renders(client, session):
    fid = new_firm(client, "Empty Report Firm")
    text = text_of(render_pdf(gather_report(session, fid)))
    assert "No cases." in text
    assert "nothing to test" in text
    assert "no loan" in text


def test_special_characters_in_a_name_are_printed_as_written(client, session):
    # & and < have special meanings in reportlab's paragraph markup.
    fid = new_firm(client, "Smith & Jones <LLP>")
    text = text_of(render_pdf(gather_report(session, fid)))
    assert "Smith & Jones <LLP>" in text
