"""Tests for GET /public-data and GET /public-data/report.pdf (needs the seeded database)."""
# The small validation/output folder the PDF tests use.
from test_public_data_pdf import write_outputs

import app.public_data_pdf as pdf_module


def test_public_data_endpoint(client, monkeypatch, tmp_path):
    write_outputs(tmp_path)
    monkeypatch.setattr(pdf_module, "OUTPUT", tmp_path)
    body = client.get("/public-data").json()
    assert [c["question"] for c in body["cards"]][0] == "How long do cases take?"
    assert {c["confidence"] for c in body["cards"]} <= {"Strong", "Moderate", "Illustrative"}
    assert len(body["findings"]) >= 6
    assert len(body["comparisons"]) == 9  # 3 case types x 3 measures
    pi = next(c for c in body["comparisons"] if c["case_type"] == "pi" and c["measure"] == "median_months")
    assert (pi["model"], pi["public"]) == (21.2, 12.3)
    assert [c["case_type"] for c in body["curves"]] == ["pi", "class_action", "mass_tort"]
    assert all(len(c["months"]) == len(c["public"]) == len(c["model"]) for c in body["curves"])
    assert [m["mdl"] for m in body["mdls"]] == ["2885", "2738", "2973"]
    assert body["mdls"][1]["median_months"] is None and len(body["mdls"][0]["share_open"]) == 61
    assert body["typical_mdl"]["median_months"] == 33.1


def test_missing_results_answer_503(client, monkeypatch, tmp_path):
    monkeypatch.setattr(pdf_module, "OUTPUT", tmp_path)
    response = client.get("/public-data")
    assert response.status_code == 503 and "part2_fits.csv" in response.json()["detail"]
    assert client.get("/public-data/report.pdf").status_code == 503


def test_report_pdf_endpoint(client, monkeypatch, tmp_path):
    write_outputs(tmp_path)
    monkeypatch.setattr(pdf_module, "OUTPUT", tmp_path)
    response = client.get("/public-data/report.pdf")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert 'filename="public-data-validation-' in response.headers["content-disposition"]
