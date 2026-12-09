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


def test_alpha_warns_only_once_the_caps_are_applied(client):
    # docs/exact_covenant.md, moderate setting: 2.15% before caps, 6.75% after.
    sim, level = alert(client, "Demo Firm Alpha")
    assert sim["breach_probability"] < 0.05 <= sim["exact_breach_probability"]
    assert level == "watch"


def test_bravo_warns_because_its_range_reaches_the_threshold(client):
    # docs/exact_covenant.md, moderate setting: 4.89%, range 4.48% to 5.33%.
    # The figure is under 5%, but its range reaches 5%, so the alert warns.
    sim, level = alert(client, "Demo Firm Bravo")
    assert sim["exact_breach_probability"] < 0.05
    assert sim["exact_breach_interval"]["high"] >= 0.05
    assert level == "watch"


def test_charlie_stays_clear(client):
    # docs/exact_covenant.md, moderate setting: 0.59%, range 0.46% to 0.76%.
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
