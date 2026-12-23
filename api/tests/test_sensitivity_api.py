"""GET /firms/{id}/sensitivity (database)."""
from decimal import Decimal

from sqlalchemy import select

from app import assumptions
from app.models import Facility, Firm


def test_today_matches_the_dashboard(session, client):
    firm = session.scalars(select(Firm).join(Facility, Facility.firm_id == Firm.id).order_by(Firm.id)).first()
    body = client.get(f"/firms/{firm.id}/sensitivity").json()
    status = client.get(f"/firms/{firm.id}/covenant-status").json()
    assert body["version"] == assumptions.in_force(session).id
    assert Decimal(body["today"]["borrowing_base"]) == Decimal(status["borrowing_base"])
    assert body["today"]["breach_probability"] == status["simulation"]["exact_breach_probability"]
    keys = [s["key"] for s in body["swings"]]
    assert sorted(keys) == ["advance_rates", "correlation", "discount_rate", "win_chances"]
    swings = [Decimal(s["borrowing_base_swing"]) for s in body["swings"]]
    assert swings == sorted(swings, reverse=True)


def test_unknown_firm(client):
    assert client.get("/firms/1000000/sensitivity").status_code == 404
