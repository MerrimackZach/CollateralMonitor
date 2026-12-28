"""GET /model-study/report.pdf (database): the demo firms' assumption ranges under the version in force."""
from io import BytesIO

from pypdf import PdfReader

from app import model_study_content
from app.model_study_pdf import gather_demo_ranges


def test_demo_ranges_from_the_database(session):
    """Version 1 in the test database: the same figures as docs/assumption_ranges.md."""
    demo, version = gather_demo_ranges(session)
    by_name = {d.name: d for d in demo}
    assert version == 1 and {"Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie"} <= set(by_name)
    alpha, bravo = by_name["Demo Firm Alpha"], by_name["Demo Firm Bravo"]
    assert (alpha.point.breach, alpha.ranges.breach, alpha.own.breach) == (0.1972, 0.2167, 0.1684)
    assert (bravo.point.breach, bravo.ranges.breach, bravo.sigma_quarter.breach) == (0.8321, 0.5702, 0.7352)


def test_report_downloads(client):
    r = client.get("/model-study/report.pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith('attachment; filename="model-study-')
    words = " ".join(p.extract_text() for p in PdfReader(BytesIO(r.content)).pages)
    assert "Demo Firm Bravo" in words and "assumption version 1" in words


def test_missing_study_answers_503(client, tmp_path, monkeypatch):
    monkeypatch.setattr(model_study_content, "STUDY_DIR", tmp_path)
    r = client.get("/model-study/report.pdf")
    assert r.status_code == 503 and "firms.csv" in r.json()["detail"]
