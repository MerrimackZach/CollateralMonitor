"""Tests for the PDF summary. Each PDF is read back with pypdf."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from app.report import gather_report
from app.report_pdf import (
    _check_detail,
    label,
    millions,
    money,
    pct,
    pct_range,
    pct_with_range,
    ratio,
    render_pdf,
)
from app.schemas import ProbabilityIntervalOut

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
    # Bravo's borrowing base and deficiency with net fees and maturity (docs/borrowing_base.md).
    assert "$1,189,306" in text
    assert "$900,694" in text
    # The high-correlation P10, formatted the way the table shows it.
    assert millions(report.simulations[2].run.p10) in text


def interval(low, high):
    return ProbabilityIntervalOut(standard_error=0.0, low=low, high=high)


def test_range_formats():
    assert pct_range(interval(0.0578, 0.0681)) == "5.8% to 6.8%"
    # A zero count: rounding leaves a speck instead of 0, read as "under".
    assert pct_range(interval(1e-17, 0.0038)) == "under 0.4%"
    assert pct_range(interval(0.0, 0.00038)) == "under 0.1%"
    assert pct_with_range(0.0628, interval(0.0578, 0.0681)) == "6.3% (5.8% to 6.8%)"
    assert pct_with_range(0.0628, None) == "6.3%"


def test_bravo_pdf_shows_the_api_ranges(client, session):
    report = gather_report(session, firm_id_named(client, "Demo Firm Bravo"))
    text = text_of(render_pdf(report))
    for row in report.simulations:
        r = row.run
        # The ranges printed are the API's, formatted, never recalculated.
        assert pct_with_range(r.shortfall_probability, r.shortfall_interval) in text
        # "Below covenant line" is the exact figure; "Before caps" the raw one.
        assert (
            pct_with_range(r.exact_breach_probability, r.exact_breach_interval) in text
        )
        assert pct(r.covenant_breach_probability) in text
    assert "95% range for sampling noise" in text
    assert "Before caps" in text


def test_pdf_explains_a_warning_raised_by_the_range(client, session):
    # No demo firm now sits just under 5% with a range reaching it, so this uses Bravo's report
    # with the figures it had before net fees: 4.89%, range 4.48% to 5.33%.
    report = gather_report(session, firm_id_named(client, "Demo Firm Bravo"))
    sim = report.covenant.simulation.model_copy(
        update={"exact_breach_probability": 0.0489, "exact_breach_interval": interval(0.0448, 0.0533)})
    near = replace(report, covenant=report.covenant.model_copy(update={"simulation": sim}))
    words = _check_detail("simulated_breach", "watch", near)
    assert "so that risk can't be ruled out" in words
    clear = _check_detail("simulated_breach", "watch", report)  # Bravo's own figure is far above 5%
    assert "so that risk can't be ruled out" not in clear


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


def test_firm_below_its_covenant_line_says_how_far_short(client, session):
    # One $100,000 PI case against a $1,000,000 loan: the covenant line is
    # 1.5 x $1,000,000 = $1,500,000, far above what the case can be worth, so
    # the cushion is negative and the PDF reports the shortfall instead.
    fid = new_firm(client, "Short Cushion Firm", outstanding="1000000")
    r = client.post(
        f"/firms/{fid}/cases",
        json={
            "case_type": "pi",
            "stage": "discovery",
            "filed_date": "2024-01-01",
            "projected_fee": "100000",
            "jurisdiction": "IL",
        },
    )
    assert r.status_code == 201, r.text

    report = gather_report(session, fid)
    assert Decimal(report.covenant.cushion.amount) < 0
    text = text_of(render_pdf(report))
    assert "short of the covenant line" in text
    assert "BREACH" in text
