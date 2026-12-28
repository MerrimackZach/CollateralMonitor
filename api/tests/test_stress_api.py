"""GET /firms/{id}/stress-tests (database)."""
from decimal import Decimal

from sqlalchemy import select

from app import assumptions
from app.models import Facility, Firm
from app.services import load_case_inputs, load_facility_terms
from engine.stress import run_stress_tests
from engine.valuation import value_portfolio


def firms_with_loans(session):
    return session.scalars(select(Firm).join(Facility, Facility.firm_id == Firm.id).order_by(Firm.id).distinct()).all()


def test_today_is_the_dashboards_borrowing_base(session, client):
    version = assumptions.in_force(session).id
    for firm in firms_with_loans(session):
        body = client.get(f"/firms/{firm.id}/stress-tests").json()
        assert body["version"] == version
        assert body["today"]["borrowing_base"] == client.get(f"/firms/{firm.id}/borrowing-base").json()["borrowing_base"]
        assert body["scenarios"] and "deficiency" in body["note"]


def test_matches_the_engine_under_the_version_in_force(session, client):
    model = assumptions.current_model(session)
    for firm in firms_with_loans(session):
        cases = load_case_inputs(session, firm.name)
        _, expected = run_stress_tests(cases, value_portfolio(cases, model).case_valuations,
                                       load_facility_terms(session, firm.name), model)
        got = client.get(f"/firms/{firm.id}/stress-tests").json()["scenarios"]
        assert [s["key"] for s in got] == [r.key for r in expected]
        assert [Decimal(s["borrowing_base"]) for s in got] == [r.borrowing_base for r in expected]
        assert [s["covenant_level"] for s in got] == [r.covenant_level for r in expected]


def test_unknown_firm(client):
    assert client.get("/firms/1000000/stress-tests").status_code == 404
