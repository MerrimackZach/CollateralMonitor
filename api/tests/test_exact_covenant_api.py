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
    # With net fees and maturity, at high correlation: 4.48% before caps, 22.24% after (docs/borrowing_base.md).
    # The caps can only lower the collateral that counts, so applying them can only add breaches.
    fid = firm_id_named(client, "Demo Firm Alpha")
    high = {"mass_tort_correlation": 0.6, "class_action_correlation": 0.4}
    sim = client.get(f"/firms/{fid}/simulation", params=high).json()
    assert sim["covenant_breach_probability"] < 0.05 <= sim["exact_breach_probability"]


def test_bravo_fails_every_check(client):
    # With net fees and its 2028-12-31 maturity, about half of Bravo's value arrives after the loan
    # is due: coverage 1.44x (minimum 1.5x), $900,694 over its borrowing base, and 83% of
    # simulated futures end below the covenant line (docs/borrowing_base.md).
    fid = firm_id_named(client, "Demo Firm Bravo")
    body = client.get(f"/firms/{fid}/covenant-status").json()
    sim, level = alert(client, "Demo Firm Bravo")
    assert sim["exact_breach_probability"] > 0.5
    assert level == "watch"  # the simulated check can only warn; the others breach
    checks = {c["key"]: c["level"] for c in body["checks"]}
    assert checks["coverage"] == checks["borrowing_base"] == "breach"
    assert body["level"] == "breach"


def test_charlie_stays_clear(client):
    # With net fees and maturity, moderate setting: 0.72%, range under 0.91%.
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
