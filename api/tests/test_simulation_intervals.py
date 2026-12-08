"""Tests for the sampling-noise ranges in the simulation replies."""
import pytest

from engine.uncertainty import estimate

HIGH = {"mass_tort_correlation": 0.6, "class_action_correlation": 0.4}


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def simulate(client, fid, **params):
    r = client.get(f"/firms/{fid}/simulation", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def width(interval):
    return interval["high"] - interval["low"]


def test_ranges_match_the_engine(client):
    body = simulate(client, firm_id_named(client, "Demo Firm Bravo"), **HIGH)
    n = body["n_scenarios"]
    for probability, interval in (
        (body["shortfall_probability"], body["shortfall_interval"]),
        (body["covenant_breach_probability"], body["breach_interval"]),
    ):
        expected = estimate(probability, n)
        assert interval["standard_error"] == pytest.approx(expected.standard_error)
        assert interval["low"] == pytest.approx(expected.low)
        assert interval["high"] == pytest.approx(expected.high)
        assert interval["low"] <= probability <= interval["high"]


def test_more_scenarios_give_a_narrower_range(client):
    fid = firm_id_named(client, "Demo Firm Bravo")
    small = simulate(client, fid, scenarios=1_000, **HIGH)
    large = simulate(client, fid, scenarios=100_000, **HIGH)
    # 100 times the scenarios should cut the width to roughly a tenth.
    ratio = width(large["breach_interval"]) / width(small["breach_interval"])
    assert 0.05 < ratio < 0.2


def test_no_loan_means_no_ranges(client):
    r = client.post(
        "/firms",
        json={"name": "Range Test Firm", "state": "IL", "commitment_amount": "1000000"},
    )
    assert r.status_code == 201, r.text
    body = simulate(client, r.json()["id"])
    assert body["shortfall_interval"] is None
    assert body["breach_interval"] is None


def test_covenant_status_carries_the_breach_range(client):
    fid = firm_id_named(client, "Demo Firm Bravo")
    sim = client.get(f"/firms/{fid}/covenant-status").json()["simulation"]
    expected = estimate(sim["breach_probability"], sim["n_scenarios"])
    assert sim["breach_interval"]["low"] == pytest.approx(expected.low)
    assert sim["breach_interval"]["high"] == pytest.approx(expected.high)
