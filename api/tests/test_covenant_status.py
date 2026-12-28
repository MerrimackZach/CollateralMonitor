"""Tests for the covenant status endpoint. Every write is rolled back."""
from decimal import Decimal

import pytest

from app.models import Firm

DEMO_FIRMS = ("Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie")
SEVERITY = {"ok": 0, "watch": 1, "breach": 2}
MODERATE = {"mass_tort_correlation": 0.3, "class_action_correlation": 0.2}


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def covenant_status(client, fid):
    r = client.get(f"/firms/{fid}/covenant-status")
    assert r.status_code == 200, r.text
    return r.json()


def new_firm(client, outstanding):
    r = client.post(
        "/firms",
        json={
            "name": "Covenant Test Firm",
            "state": "IL",
            "commitment_amount": "2000000",
            "outstanding_balance": outstanding,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def levels(body):
    return {c["key"]: c["level"] for c in body["checks"]}


# --- the demo firms ---

@pytest.mark.parametrize("name", DEMO_FIRMS)
def test_numbers_match_the_borrowing_base_endpoint(client, name):
    fid = firm_id_named(client, name)
    body = covenant_status(client, fid)
    base = client.get(f"/firms/{fid}/borrowing-base").json()
    for field in (
        "outstanding",
        "counted_value",
        "coverage_ratio",
        "min_coverage_ratio",
        "borrowing_base",
        "available_credit",
        "borrowing_base_deficiency",
    ):
        assert body[field] == base[field], field


@pytest.mark.parametrize("name", DEMO_FIRMS)
def test_cushion_follows_from_the_reply(client, name):
    body = covenant_status(client, firm_id_named(client, name))
    counted = Decimal(body["counted_value"])
    line = Decimal(body["min_coverage_ratio"]) * Decimal(body["outstanding"])
    cushion = body["cushion"]
    assert Decimal(cushion["covenant_line"]) == line.quantize(Decimal("0.01"))
    assert Decimal(cushion["amount"]) == counted - Decimal(cushion["covenant_line"])
    assert cushion["share"] == pytest.approx(
        float(Decimal(cushion["amount"]) / counted), abs=1e-4
    )


@pytest.mark.parametrize("name", DEMO_FIRMS)
def test_overall_level_is_the_worst_check(client, name):
    body = covenant_status(client, firm_id_named(client, name))
    worst = max(body["checks"], key=lambda c: SEVERITY[c["level"]])
    assert body["level"] == worst["level"]
    assert set(levels(body)) == {
        "coverage",
        "cushion",
        "borrowing_base",
        "simulated_breach",
    }


def test_bravo_is_over_its_borrowing_base(client):
    # With net fees and maturity, Bravo owes $2.09M against a $1,189,306 borrowing base (docs/borrowing_base.md).
    body = covenant_status(client, firm_id_named(client, "Demo Firm Bravo"))
    assert levels(body)["borrowing_base"] == "breach"
    assert levels(body)["coverage"] == "breach"  # 1.44x misses the 1.5x minimum
    assert body["level"] == "breach"
    assert Decimal(body["borrowing_base_deficiency"]) > 0


def test_simulated_risk_matches_the_simulation_endpoint(client):
    fid = firm_id_named(client, "Demo Firm Bravo")
    body = covenant_status(client, fid)
    sim = client.get(f"/firms/{fid}/simulation", params=MODERATE).json()

    assert body["simulation"]["n_scenarios"] == sim["n_scenarios"]
    assert body["simulation"]["seed"] == sim["seed"]
    assert body["simulation"]["breach_probability"] == sim["covenant_breach_probability"]
    assert (
        body["simulation"]["exact_breach_probability"]
        == sim["exact_breach_probability"]
    )

    # The alert compares the upper end of the exact figure's 95% range.
    expected = (
        "watch"
        if sim["exact_breach_interval"]["high"]
        >= body["thresholds"]["watch_breach_probability"]
        else "ok"
    )
    assert levels(body)["simulated_breach"] == expected


def test_thresholds_are_reported(client):
    body = covenant_status(client, firm_id_named(client, "Demo Firm Alpha"))
    assert body["thresholds"] == {
        "watch_cushion_share": 0.15,
        "watch_breach_probability": 0.05,
    }


# --- new firms ---

def test_no_loan_means_no_cushion_and_no_simulation(client):
    fid = new_firm(client, outstanding="0")
    body = covenant_status(client, fid)
    assert levels(body) == {"coverage": "ok", "borrowing_base": "ok"}
    assert body["cushion"] is None
    assert body["simulation"] is None
    assert body["coverage_ratio"] is None
    assert body["level"] == "ok"


def test_a_loan_with_no_cases_breaches(client):
    # Nothing counts, so coverage is 0x, the whole balance is a deficiency,
    # and every simulated future ends at $0, below the $750,000 covenant line.
    fid = new_firm(client, outstanding="500000")
    body = covenant_status(client, fid)
    assert levels(body) == {
        "coverage": "breach",
        "borrowing_base": "breach",
        "simulated_breach": "watch",
    }
    assert body["cushion"] is None  # no counted value to measure against
    assert body["simulation"]["breach_probability"] == 1.0
    assert body["simulation"]["exact_breach_probability"] == 1.0
    assert Decimal(body["borrowing_base_deficiency"]) == Decimal("500000")
    assert body["level"] == "breach"


# --- errors ---

def test_firm_without_a_facility_is_409(client, session):
    firm = Firm(name="No Facility Firm", state="NY")
    session.add(firm)
    session.flush()
    r = client.get(f"/firms/{firm.id}/covenant-status")
    assert r.status_code == 409
    assert "no facility" in r.json()["detail"]


def test_missing_firm_is_404(client):
    assert client.get("/firms/999999/covenant-status").status_code == 404
