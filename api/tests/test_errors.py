"""Tests for error handling, ordering and CORS."""
from datetime import date
from decimal import Decimal

from app.models import Case, Firm
from app.services import load_case_inputs

FIRM = {
    "name": "Pytest Firm",
    "state": "IL",
    "commitment_amount": "2000000",
    "outstanding_balance": "500000",
}


def test_duplicate_name_is_a_clean_409_and_leaves_one_firm(client):
    assert client.post("/firms", json=FIRM).status_code == 201
    r = client.post("/firms", json=FIRM)
    assert r.status_code == 409
    assert "already exists" in r.json()["detail"]
    names = [f["name"] for f in client.get("/firms").json()]
    assert names.count("Pytest Firm") == 1


def test_a_failed_create_does_not_break_the_next_request(client):
    client.post("/firms", json=FIRM)
    client.post("/firms", json=FIRM)  # rejected
    other = {**FIRM, "name": "Second Pytest Firm"}
    assert client.post("/firms", json=other).status_code == 201


def test_cases_load_in_id_order(session):
    firm = Firm(name="Order Firm", state="NY")
    session.add(firm)
    session.flush()
    for fee in ("3", "1", "2"):
        session.add(
            Case(
                firm_id=firm.id,
                case_type="pi",
                stage="filed",
                filed_date=date(2024, 1, 1),
                projected_fee=Decimal(fee),
                jurisdiction="NY",
            )
        )
    session.flush()
    session.expire_all()
    fees = [c.projected_fee for c in load_case_inputs(session, "Order Firm")]
    assert fees == [Decimal("3"), Decimal("1"), Decimal("2")]  # the order added


def test_cors_allows_the_dashboard_origin(client):
    r = client.options(
        "/firms",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_refuses_other_origins(client):
    r = client.options(
        "/firms",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in r.headers