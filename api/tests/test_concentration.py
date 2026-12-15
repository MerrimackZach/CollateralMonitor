"""Tests for the concentration endpoint."""
from decimal import Decimal

import pytest


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def concentration(client, name="Demo Firm Alpha"):
    fid = firm_id_named(client, name)
    r = client.get(f"/firms/{fid}/concentration")
    assert r.status_code == 200
    return fid, r.json()


def test_every_dollar_and_case_is_counted_once(client):
    _, body = concentration(client)
    total = Decimal(body["total_present_value"])
    for groups in (body["by_jurisdiction"], body["by_case_type"]):
        assert sum(Decimal(g["present_value"]) for g in groups) == total
        assert sum(g["share"] for g in groups) == pytest.approx(1.0)
        assert sum(g["case_count"] for g in groups) == 73


def test_case_type_values_match_the_valuation_endpoint(client):
    fid, body = concentration(client)
    valuation = client.get(f"/firms/{fid}/valuation").json()
    expected = {
        t["case_type"]: Decimal(t["present_value"]) for t in valuation["by_type"]
    }
    got = {g["name"]: Decimal(g["present_value"]) for g in body["by_case_type"]}
    assert got == expected


def test_top_cases_are_ranked_largest_first(client):
    _, body = concentration(client)
    top = body["top_cases"]
    assert [c["rank"] for c in top] == [1, 2, 3, 4, 5]
    values = [Decimal(c["present_value"]) for c in top]
    assert values == sorted(values, reverse=True)
    assert top[0]["case_type"] == "class_action"  # Alpha's class actions dominate
    assert top[0]["share"] > 0.10  # above the single-case cap
    fid, _ = concentration(client)
    cases = client.get(f"/firms/{fid}/cases", params={"limit": 500}).json()
    known = {(c["filed_date"], Decimal(c["projected_fee"])) for c in cases}
    assert all((c["filed_date"], Decimal(c["projected_fee"])) in known for c in top)  # Compare button


def test_groups_are_sorted_largest_first(client):
    _, body = concentration(client)
    for groups in (body["by_jurisdiction"], body["by_case_type"]):
        values = [Decimal(g["present_value"]) for g in groups]
        assert values == sorted(values, reverse=True)


def test_empty_firm_has_no_concentration(client):
    firm = {
        "name": "Pytest Firm",
        "state": "IL",
        "commitment_amount": "2000000",
        "outstanding_balance": "0",
    }
    fid = client.post("/firms", json=firm).json()["id"]
    body = client.get(f"/firms/{fid}/concentration").json()
    assert Decimal(body["total_present_value"]) == 0
    assert body["by_jurisdiction"] == []
    assert body["by_case_type"] == []
    assert body["top_cases"] == []


def test_missing_firm_is_404(client):
    assert client.get("/firms/999999/concentration").status_code == 404