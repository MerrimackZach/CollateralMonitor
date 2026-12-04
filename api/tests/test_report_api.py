"""Tests for the PDF download endpoint. Every write is rolled back."""
from datetime import date

from app.models import Firm
from app.report import file_slug


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def test_download_is_a_pdf_attachment(client):
    fid = firm_id_named(client, "Demo Firm Bravo")
    r = client.get(f"/firms/{fid}/report.pdf")

    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    expected = f"collateral-summary-demo-firm-bravo-{date.today().isoformat()}.pdf"
    assert r.headers["content-disposition"] == f'attachment; filename="{expected}"'


def test_file_slug():
    assert file_slug("Demo Firm Bravo") == "demo-firm-bravo"
    assert file_slug("Smith & Jones <LLP>") == "smith-jones-llp"
    assert file_slug("!!!") == "firm"  # nothing usable left


def test_docs_list_the_pdf_endpoint(client):
    paths = client.get("/openapi.json").json()["paths"]
    reply = paths["/firms/{firm_id}/report.pdf"]["get"]["responses"]["200"]
    assert "application/pdf" in reply["content"]


def test_firm_without_a_facility_is_409(client, session):
    firm = Firm(name="No Facility Firm", state="NY")
    session.add(firm)
    session.flush()
    r = client.get(f"/firms/{firm.id}/report.pdf")
    assert r.status_code == 409
    assert "no facility" in r.json()["detail"]


def test_missing_firm_is_404(client):
    assert client.get("/firms/999999/report.pdf").status_code == 404
