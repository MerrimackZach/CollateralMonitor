"""API integration tests. Every write is rolled back when its test ends."""
from datetime import date, timedelta
from decimal import Decimal
from typing import get_args

import pytest

from app.write_schemas import CaseType, Stage
from engine.transition import _PROBABILITY

FIRM = {
    "name": "Pytest Firm",
    "state": "IL",
    "commitment_amount": "2000000",
    "outstanding_balance": "500000",
}
CASE = {
    "case_type": "mass_tort",
    "stage": "discovery",
    "filed_date": "2024-01-01",
    "projected_fee": "40000",
    "jurisdiction": "NY",
}
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def new_firm(client, **overrides):
    r = client.post("/firms", json={**FIRM, **overrides})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def new_case(client, firm_id, **overrides):
    r = client.post(f"/firms/{firm_id}/cases", json={**CASE, **overrides})
    assert r.status_code == 201, r.text
    return r.json()["id"]


# --- reading ---

def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_list_firms_includes_the_demo_firms(client):
    names = {f["name"] for f in client.get("/firms").json()}
    assert {"Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie"} <= names


def test_firm_detail(client):
    alpha = firm_id_named(client, "Demo Firm Alpha")
    body = client.get(f"/firms/{alpha}").json()
    assert body["case_count"] == 73
    assert body["facility"]["commitment_amount"] == "3000000.00"
    assert body["facility"]["outstanding_balance"] == "1074000.00"  # resized for net fees
    assert body["facility"]["min_coverage_ratio"] == "1.50"


@pytest.mark.parametrize(
    "path",
    ["", "/cases", "/valuation", "/borrowing-base", "/simulation"],
)
def test_missing_firm_is_404(client, path):
    r = client.get(f"/firms/999999{path}")
    assert r.status_code == 404
    assert "not found" in r.json()["detail"]


def test_case_filters(client):
    alpha = firm_id_named(client, "Demo Firm Alpha")
    bravo = firm_id_named(client, "Demo Firm Bravo")
    r = client.get(f"/firms/{alpha}/cases", params={"case_type": "class_action"})
    assert len(r.json()) == 3
    r = client.get(f"/firms/{bravo}/cases", params={"case_type": "class_action"})
    assert len(r.json()) == 2
    r = client.get(f"/firms/{alpha}/cases", params={"limit": 5})
    assert len(r.json()) == 5


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 501}, {"offset": -1}])
def test_case_paging_is_validated(client, params):
    alpha = firm_id_named(client, "Demo Firm Alpha")
    assert client.get(f"/firms/{alpha}/cases", params=params).status_code == 422


# --- analytics, checked against the earlier reports ---

def test_valuation_matches_report(client):
    alpha = firm_id_named(client, "Demo Firm Alpha")
    body = client.get(f"/firms/{alpha}/valuation").json()
    # Net fees and maturity, as of 2026-12-27 (docs/borrowing_base.md).
    # Before net fees: $7,397,850, $9,388,888, $5,005,778; with net fees only: $4,140,991, $2,002,311.
    assert float(body["total_present_value"]) == pytest.approx(3_227_534, abs=1)
    assert float(body["total_expected_fee"]) == pytest.approx(5_177_946, abs=1)
    assert float(body["total_projected_fee"]) == pytest.approx(14_567_423, abs=1)  # the whole fee, unchanged
    by_type = {t["case_type"]: t for t in body["by_type"]}
    assert float(by_type["class_action"]["present_value"]) == pytest.approx(
        1_450_714, abs=1
    )


def test_borrowing_base_matches_report(client):
    bravo = firm_id_named(client, "Demo Firm Bravo")
    body = client.get(f"/firms/{bravo}/borrowing-base").json()
    # Net fees, the resized $2.09M loan and its 2028-12-31 maturity, as of 2026-12-27.
    # Before: $10,382,334.07, $2,861,249.48, 2.67x, $138,750.52; net fees only: $1,993,346.29, 2.59x.
    assert body["total_present_value"] == "3288684.36"
    assert body["borrowing_base"] == "1189306.08"
    assert body["available_credit"] == "0.00"
    assert body["coverage_ratio"] == "1.44"
    assert body["coverage_breached"] is True  # below the 1.5x minimum: half its value arrives after maturity
    assert body["borrowing_base_deficiency"] == "900693.92"


def test_simulation_matches_report(client):
    bravo = firm_id_named(client, "Demo Firm Bravo")
    params = {"mass_tort_correlation": 0.3, "class_action_correlation": 0.2}
    body = client.get(f"/firms/{bravo}/simulation", params=params).json()
    assert body["n_scenarios"] == 10_000
    # Net fees and maturity; before: mean $10,501,175, P10 $5,719,728, P50 $10,829,479, P90 $15,049,668, 0.22%
    assert body["mean"] == pytest.approx(3_319_886, abs=1)
    assert body["p10"] == pytest.approx(2_216_308, abs=1)
    assert body["p50"] == pytest.approx(2_832_378, abs=1)
    assert body["p90"] == pytest.approx(5_202_231, abs=1)
    assert body["shortfall_probability"] == pytest.approx(0.0584)


@pytest.mark.parametrize(
    "query",
    ["scenarios=50", "mass_tort_correlation=1.5", "seed=-1"],
)
def test_simulation_rejects_bad_parameters(client, query):
    alpha = firm_id_named(client, "Demo Firm Alpha")
    assert client.get(f"/firms/{alpha}/simulation?{query}").status_code == 422


# --- firms: create, update, delete ---

def test_new_firm_with_only_a_balance_is_in_breach(client):
    fid = new_firm(client)
    body = client.get(f"/firms/{fid}/borrowing-base").json()
    assert body["borrowing_base"] == "0.00"
    assert body["coverage_ratio"] == "0.00"
    assert body["coverage_breached"] is True
    assert body["borrowing_base_deficiency"] == "500000.00"


def test_zero_balance_means_no_ratio(client):
    fid = new_firm(client)
    r = client.patch(f"/firms/{fid}/facility", json={"outstanding_balance": "0"})
    assert r.status_code == 200
    body = client.get(f"/firms/{fid}/borrowing-base").json()
    assert body["coverage_ratio"] is None
    assert body["coverage_breached"] is False
    assert Decimal(body["borrowing_base_deficiency"]) == 0


def test_facility_update_rules(client):
    fid = new_firm(client)
    url = f"/firms/{fid}/facility"
    assert client.patch(url, json={"outstanding_balance": "9000000"}).status_code == 422
    assert client.patch(url, json={"commitment_amount": "100000"}).status_code == 422
    assert client.patch(url, json={}).status_code == 422
    assert client.patch(url, json={"outstanding_balance": None}).status_code == 422
    r = client.patch(url, json={"min_coverage_ratio": "2.00"})
    assert r.status_code == 200
    assert r.json()["min_coverage_ratio"] == "2.00"


@pytest.mark.parametrize(
    "overrides",
    [
        {"state": "il"},
        {"commitment_amount": "-1"},
        {"commitment_amount": "0"},
        {"name": "   "},
        {"outstanding_balance": "3000000"},
    ],
)
def test_firm_create_rules(client, overrides):
    r = client.post("/firms", json={**FIRM, **overrides})
    assert r.status_code == 422


def test_duplicate_firm_name_conflicts(client):
    new_firm(client)
    assert client.post("/firms", json=FIRM).status_code == 409


def test_cannot_delete_firm_with_cases(client):
    fid = new_firm(client)
    new_case(client, fid)
    r = client.delete(f"/firms/{fid}")
    assert r.status_code == 409
    assert "1 cases" in r.json()["detail"]
    assert client.get(f"/firms/{fid}").status_code == 200  # still there


def test_delete_empty_firm(client):
    fid = new_firm(client)
    assert client.delete(f"/firms/{fid}").status_code == 204
    assert client.get(f"/firms/{fid}").status_code == 404


# --- cases: create, update, delete ---

def test_case_valuation_matches_hand_check(client):
    fid = new_firm(client)
    new_case(client, fid)
    body = client.get(f"/firms/{fid}/valuation").json()
    assert body["case_count"] == 1
    assert body["total_expected_fee"] == "26000.00"
    assert body["total_present_value"] == "17486.80"


def test_stage_can_advance_but_not_go_backward(client):
    fid = new_firm(client)
    cid = new_case(client, fid)
    url = f"/firms/{fid}/cases/{cid}"
    r = client.patch(url, json={"stage": "settlement_talks"})
    assert r.status_code == 200
    assert r.json()["stage"] == "settlement_talks"
    assert client.patch(url, json={"stage": "filed"}).status_code == 409
    assert client.get(url).json()["stage"] == "settlement_talks"  # unchanged


@pytest.mark.parametrize(
    "overrides",
    [
        {"case_type": "patent"},
        {"stage": "appeal"},
        {"filed_date": TOMORROW},
        {"projected_fee": "-5"},
        {"projected_fee": "0"},
        {"jurisdiction": "ny"},
    ],
)
def test_case_create_rules(client, overrides):
    fid = new_firm(client)
    r = client.post(f"/firms/{fid}/cases", json={**CASE, **overrides})
    assert r.status_code == 422
    assert client.get(f"/firms/{fid}").json()["case_count"] == 0  # nothing saved


def test_case_update_rejects_bad_bodies(client):
    fid = new_firm(client)
    cid = new_case(client, fid)
    url = f"/firms/{fid}/cases/{cid}"
    assert client.patch(url, json={}).status_code == 422
    assert client.patch(url, json={"jurisdiction": "ny"}).status_code == 422
    assert client.patch(url, json={"stage": None}).status_code == 422
    assert client.patch(url, json={"stage": "appeal"}).status_code == 422


def test_case_belongs_to_its_firm(client):
    alpha = firm_id_named(client, "Demo Firm Alpha")
    fid = new_firm(client)
    cid = new_case(client, fid)
    wrong = f"/firms/{alpha}/cases/{cid}"
    assert client.get(wrong).status_code == 404
    assert client.patch(wrong, json={"stage": "discovery"}).status_code == 404
    assert client.delete(wrong).status_code == 404
    assert client.get(f"/firms/{fid}/cases/{cid}").status_code == 200  # still there


def test_delete_case(client):
    fid = new_firm(client)
    cid = new_case(client, fid)
    assert client.delete(f"/firms/{fid}/cases/{cid}").status_code == 204
    assert client.get(f"/firms/{fid}/cases/{cid}").status_code == 404
    assert client.delete(f"/firms/{fid}").status_code == 204


# --- keeping two lists in step ---

def test_allowed_values_match_the_engine():
    assert set(get_args(CaseType)) == set(_PROBABILITY)
    for stages in _PROBABILITY.values():
        assert set(get_args(Stage)) == set(stages)