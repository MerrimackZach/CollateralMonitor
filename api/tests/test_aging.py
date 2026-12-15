"""Tests for the aging endpoint."""
from bisect import bisect_right
from datetime import date
from decimal import Decimal

AS_OF = date(2026, 11, 30)
EDGES = [1, 2, 3, 5]  # years: the upper edges of the first four buckets


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def alpha_cases(client):
    fid = firm_id_named(client, "Demo Firm Alpha")
    cases = client.get(f"/firms/{fid}/cases", params={"limit": 500}).json()
    assert len(cases) == 73
    return fid, cases


def age_years(case, as_of):
    days = max((as_of - date.fromisoformat(case["filed_date"])).days, 0)
    return days / 365.25


def aging(client, fid, as_of=AS_OF):
    r = client.get(f"/firms/{fid}/aging", params={"as_of": as_of.isoformat()})
    assert r.status_code == 200
    return r.json()


def test_buckets_match_an_independent_count(client):
    fid, cases = alpha_cases(client)
    expected = [0] * 5
    for c in cases:
        expected[bisect_right(EDGES, age_years(c, AS_OF))] += 1
    body = aging(client, fid)
    assert [b["case_count"] for b in body["buckets"]] == expected
    assert body["case_count"] == 73
    assert body["as_of"] == AS_OF.isoformat()


def test_every_case_and_dollar_is_counted_once(client):
    fid, _ = alpha_cases(client)
    body = aging(client, fid)
    total = Decimal(client.get(f"/firms/{fid}/valuation").json()["total_present_value"])
    assert sum(Decimal(b["present_value"]) for b in body["buckets"]) == total
    for bucket in body["buckets"]:
        assert sum(bucket["by_stage"].values()) == bucket["case_count"]
        assert set(bucket["by_stage"]) == {"filed", "discovery", "settlement_talks"}


def test_oldest_cases_are_ranked_oldest_first(client):
    fid, cases = alpha_cases(client)
    body = aging(client, fid)
    oldest = body["oldest_cases"]
    assert [c["rank"] for c in oldest] == [1, 2, 3, 4, 5]
    ages = [c["age_years"] for c in oldest]
    assert ages == sorted(ages, reverse=True)
    assert ages[0] == round(max(age_years(c, AS_OF) for c in cases), 2)
    by_date = {(c["filed_date"], Decimal(c["projected_fee"])) for c in cases}
    assert all((c["filed_date"], Decimal(c["projected_fee"])) in by_date for c in oldest)  # Compare button


def test_a_far_future_date_puts_every_case_in_the_last_bucket(client):
    fid, _ = alpha_cases(client)
    body = aging(client, fid, date(2100, 1, 1))
    counts = [b["case_count"] for b in body["buckets"]]
    assert counts == [0, 0, 0, 0, 73]


def test_a_date_before_every_filing_puts_every_case_in_the_first_bucket(client):
    fid, _ = alpha_cases(client)
    body = aging(client, fid, date(1900, 1, 1))
    counts = [b["case_count"] for b in body["buckets"]]
    assert counts == [73, 0, 0, 0, 0]
    assert all(c["age_years"] == 0 for c in body["oldest_cases"])


def test_empty_firm_has_empty_buckets(client):
    firm = {
        "name": "Pytest Firm",
        "state": "IL",
        "commitment_amount": "2000000",
        "outstanding_balance": "0",
    }
    fid = client.post("/firms", json=firm).json()["id"]
    body = aging(client, fid)
    assert [b["case_count"] for b in body["buckets"]] == [0, 0, 0, 0, 0]
    assert body["oldest_cases"] == []


def test_bad_date_is_rejected(client):
    fid = firm_id_named(client, "Demo Firm Alpha")
    r = client.get(f"/firms/{fid}/aging", params={"as_of": "not-a-date"})
    assert r.status_code == 422


def test_missing_firm_is_404(client):
    assert client.get("/firms/999999/aging").status_code == 404