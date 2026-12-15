"""Tests for GET /public/options and POST /public/compare (comparable public cases, step 3)."""
from decimal import Decimal

import pandas as pd
import pytest

import app.public_data_pdf as pdf_module


def write_public(folder):
    """300 PI cases (nature of suit 360, court 17): 100 settle at 6 months, 100 settle at 18,
    100 still open at 40; plus 250 MDL 2738 mass torts still open at 30 months."""
    output = folder / "output"
    output.mkdir()

    def block(n, months, resolved, case_type="pi", nos=360, district="17", mdl=None):
        return pd.DataFrame({
            "case_type": case_type, "nos": nos, "district": district, "mdl_docket": mdl, "origin": 1,
            "pro_se": "no", "filed": "2022-01-03", "followed_months": months, "resolved": resolved,
            "paper_closure": 0, "recovered": 1 if resolved else None,
            "outcome": "settled" if resolved else "still open"}, index=range(n))

    pd.concat([block(100, 6.0, 1), block(100, 18.0, 1), block(100, 40.0, 0),
               block(250, 30.0, 0, case_type="mass_tort", nos=365, district="12", mdl="2738")],
              ignore_index=True).to_csv(output / "public_cases.csv.gz", index=False)
    (folder / "district_names.csv").write_text("code,name\n17,E.D. North Carolina\n12,D. New Jersey\n")
    (output / "mdl_profiles.csv").write_text("mdl,litigation\n2738,Johnson & Johnson Talcum Powder\n")
    return output


@pytest.fixture
def public(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_module, "OUTPUT", write_public(tmp_path))


def test_options(client, public):
    body = client.get("/public/options").json()
    assert body["courts"]["pi"] == [{"value": "17", "label": "17 E.D. North Carolina", "cases": 300}]
    assert body["nos"]["pi"][0] == {"value": "360", "label": "360 other personal injury", "cases": 300}
    assert body["mdls"] == [{"value": "2738", "label": "MDL 2738 Johnson & Johnson Talcum Powder", "cases": 250}]


def test_compare_a_case_twelve_months_old(client, public):
    body = client.post("/public/compare", json={
        "case_type": "pi", "filed_date": "2025-12-14", "as_of": "2026-12-14", "stage": "discovery",
        "projected_fee": "100000", "nos": 360, "district": "17"}).json()
    assert body["age_months"] == pytest.approx(11.99, abs=0.01)
    assert (body["match_level"], body["comparable_cases"], body["at_risk"]) == ("nos_court", 300, 200)
    assert body["median_months_left"] == pytest.approx(6.0, abs=0.05)  # half of the 200 settle at 18 months
    assert body["end_within"]["12"] == {"value": 0.5, "cases": 200, "few_cases": False}
    assert body["end_within"]["36"]["value"] is None  # the data follows them only 28 months further
    assert body["recovery"] == {"value": 1.0, "cases": 100, "few_cases": False}
    assert body["age_percentile"] == 0.0 and body["outcomes"] == {"settled": 1.0}
    assert len(body["curve_months"]) == len(body["comparables_curve"]) == len(body["model_curve"])
    assert body["model"]["probability"] == 0.75 and body["model"]["years"] == 1.2  # the model at discovery
    comps = body["comparables"]
    assert comps["probability"] == 1.0 and comps["at_least_years"] is False
    assert Decimal(comps["present_value"]) > Decimal(body["model"]["present_value"])  # sooner and surer


def test_compare_an_mdl_case_with_few_endings(client, public):
    body = client.post("/public/compare", json={
        "case_type": "mass_tort", "filed_date": "2025-06-14", "as_of": "2026-12-14", "mdl_docket": "02738"}).json()
    assert (body["match_level"], body["match_description"]) == ("mdl", "cases in MDL 2738")
    assert body["median_months_left"] is None and body["recovery"]["value"] is None
    assert body["comparables"] is None  # no comparable has ended: nothing to value it from


def test_bad_input(client, public):
    late = client.post("/public/compare", json={"case_type": "pi", "filed_date": "2027-01-01", "as_of": "2026-12-14"})
    assert late.status_code == 422 and "after the comparison date" in late.json()["detail"]
    assert client.post("/public/compare", json={"case_type": "boat", "filed_date": "2025-01-01"}).status_code == 422
    assert client.post("/public/compare", json={"case_type": "pi", "filed_date": "2025-01-01",
                                                "projected_fee": "-5"}).status_code == 422


def test_missing_file_answers_503(client, tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_module, "OUTPUT", tmp_path)
    response = client.post("/public/compare", json={"case_type": "pi", "filed_date": "2025-01-01"})
    assert response.status_code == 503 and "export_public_cases.py" in response.json()["detail"]
