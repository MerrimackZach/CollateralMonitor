"""Tests for the exact breach figure in the API and the alert rule built on it."""
import pytest

from engine.uncertainty import estimate

DEMO_FIRMS = ("Demo Firm Alpha", "Demo Firm Bravo", "Demo Firm Charlie")
SETTINGS = [
    {},
    {"mass_tort_correlation": 0.3, "class_action_correlation": 0.2},
    {"mass_tort_correlation": 0.6, "class_action_correlation": 0.4},
]


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def alert(client, name):
    body = client.get(f"/firms/{firm_id_named(client, name)}/covenant-status").json()
    level = {c["key"]: c["level"] for c in body["checks"]}["simulated_breach"]
    return body["simulation"], level


@pytest.mark.parametrize("name", DEMO_FIRMS)
@pytest.mark.parametrize("params", SETTINGS)
def test_exact_is_never_below_the_figure_before_caps(client, name, params):
    body = client.get(
        f"/firms/{firm_id_named(client, name)}/simulation", params=params
    ).json()
    assert body["exact_breach_probability"] >= body["covenant_breach_probability"]
    expected = estimate(body["exact_breach_probability"], body["n_scenarios"])
    assert body["exact_breach_interval"]["low"] == pytest.approx(expected.low)
    assert body["exact_breach_interval"]["high"] == pytest.approx(expected.high)


def test_alpha_crosses_5_percent_only_once_the_caps_are_applied(client):
    # With net fees, at high correlation: 0.52% before caps, 5.10% after (docs/borrowing_base.md).
    # The caps can only lower the collateral that counts, so applying them can only add breaches.
    fid = firm_id_named(client, "Demo Firm Alpha")
    high = {"mass_tort_correlation": 0.6, "class_action_correlation": 0.4}
    sim = client.get(f"/firms/{fid}/simulation", params=high).json()
    assert sim["covenant_breach_probability"] < 0.05 <= sim["exact_breach_probability"]


def test_bravo_is_flagged_by_its_borrowing_base_not_its_simulated_risk(client):
    # With net fees: moderate 3.2%, range 2.9% to 3.6%, under the 5% alert; but the loan of
    # $2.09M is over the $1,993,346 borrowing base, so the overall level is still breach.
    fid = firm_id_named(client, "Demo Firm Bravo")
    body = client.get(f"/firms/{fid}/covenant-status").json()
    sim, level = alert(client, "Demo Firm Bravo")
    assert sim["exact_breach_interval"]["high"] < 0.05
    assert level == "ok"
    assert body["level"] == "breach"


def test_charlie_stays_clear(client):
    # With net fees, moderate setting: 0.08%, range 0.04% to 0.16%.
    sim, level = alert(client, "Demo Firm Charlie")
    assert sim["exact_breach_interval"]["high"] < 0.05
    assert level == "ok"


def test_no_loan_means_no_exact_range(client):
    r = client.post(
        "/firms",
        json={"name": "Exact Test Firm", "state": "IL", "commitment_amount": "1000000"},
    )
    assert r.status_code == 201, r.text
    body = client.get(f"/firms/{r.json()['id']}/simulation").json()
    assert body["exact_breach_probability"] == 0.0
    assert body["exact_breach_interval"] is None
