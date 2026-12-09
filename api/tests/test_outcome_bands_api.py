"""Tests for the outcome bands in the simulation reply."""
import pytest

HIGH = {"mass_tort_correlation": 0.6, "class_action_correlation": 0.4}


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def simulate(client, fid, params=None):
    r = client.get(f"/firms/{fid}/simulation", params=params or {})
    assert r.status_code == 200, r.text
    return r.json()


def test_bands_follow_from_shortfall_and_breach(client):
    # Bravo at high correlation has both breaches and shortfalls, so all three
    # bands are in play. The bands use the exact breach figure (after the caps).
    body = simulate(client, firm_id_named(client, "Demo Firm Bravo"), HIGH)
    bands = body["outcome_bands"]
    shortfall = body["shortfall_probability"]
    breach = body["exact_breach_probability"]

    assert bands["below_loan"] == pytest.approx(shortfall)
    assert bands["between"] == pytest.approx(breach - shortfall)
    assert bands["above_line"] == pytest.approx(1 - breach)
    assert sum(bands.values()) == pytest.approx(1.0)
    assert bands["between"] > 0


def test_no_loan_puts_every_future_above_the_line(client):
    r = client.post(
        "/firms",
        json={"name": "Bands Test Firm", "state": "IL", "commitment_amount": "1000000"},
    )
    assert r.status_code == 201, r.text
    body = simulate(client, r.json()["id"])
    assert body["outcome_bands"] == {
        "above_line": 1.0,
        "between": 0.0,
        "below_loan": 0.0,
    }
