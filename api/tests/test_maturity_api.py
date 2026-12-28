"""Maturity in the database and API (docs/borrowing_base_plan.md, rule 2)."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from test_api import new_firm

from app.models import Facility, Firm
from app.services import as_of, load_case_inputs, months_until
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio

DEMO = {"Demo Firm Alpha": date(2029, 6, 30), "Demo Firm Bravo": date(2028, 12, 31),
        "Demo Firm Charlie": date(2029, 12, 31)}


def facility_of(session, name):
    return session.scalar(select(Facility).join(Firm, Firm.id == Facility.firm_id).where(Firm.name == name))


def test_the_tests_use_a_fixed_date():
    assert as_of() == date(2026, 12, 27)  # tests/conftest.py, so figures don't change day to day
    assert months_until(date(2027, 12, 27), date(2026, 12, 27)) == 365 / (365.25 / 12)
    assert months_until(date(2026, 1, 1), date(2026, 12, 27)) == 0  # already past: nothing counts
    assert months_until(None, date(2026, 12, 27)) is None


def test_demo_maturities_reach_every_case(session):
    for name, maturity in DEMO.items():
        assert facility_of(session, name).maturity_date == maturity
        expected = months_until(maturity, as_of())
        assert {c.months_to_maturity for c in load_case_inputs(session, name)} == {expected}


def test_a_later_maturity_counts_more(session):
    model = LookupTransitionModel()
    facility = facility_of(session, "Demo Firm Bravo")
    now = value_portfolio(load_case_inputs(session, "Demo Firm Bravo"), model).total_present_value
    facility.maturity_date = date(2035, 12, 31)
    session.flush()
    later = value_portfolio(load_case_inputs(session, "Demo Firm Bravo"), model).total_present_value
    facility.maturity_date = date(2026, 1, 1)  # already passed
    session.flush()
    past = value_portfolio(load_case_inputs(session, "Demo Firm Bravo"), model).total_present_value
    assert past == 0 < now < later


def test_api_sets_and_returns_the_maturity(client):
    firm = new_firm(client)
    assert client.get(f"/firms/{firm}").json()["facility"]["maturity_date"] is None
    r = client.patch(f"/firms/{firm}/facility", json={"maturity_date": "2029-06-30"})
    assert r.status_code == 200, r.text
    assert client.get(f"/firms/{firm}").json()["facility"]["maturity_date"] == "2029-06-30"
    base = client.get(f"/firms/{firm}/borrowing-base")
    assert base.status_code == 200 and Decimal(base.json()["total_present_value"]) == 0  # no cases yet
