"""GET /firms/{id}/simulation?ranges=true (database): assumption ranges on the Risk tab."""
from sqlalchemy import select

from app.models import Firm

MODERATE = "mass_tort_correlation=0.3&class_action_correlation=0.2"


def alpha(session):
    return session.scalar(select(Firm.id).where(Firm.name == "Demo Firm Alpha"))


def test_off_by_default(session, client):
    body = client.get(f"/firms/{alpha(session)}/simulation?{MODERATE}").json()
    assert body["ranges"] is None
    assert body["exact_breach_probability"] == 0.1972  # unchanged: the point estimate


def test_alpha_with_ranges(session, client):
    """Worked out with the engine outside the database (version 1, as of 2026-12-27)."""
    body = client.get(f"/firms/{alpha(session)}/simulation?{MODERATE}&ranges=true").json()
    assert body["ranges"] == {"win_concentration": 10.0, "duration_sigma": 0.5, "shared": True}
    assert body["exact_breach_probability"] == 0.2167
    assert round(body["p10"]) == 1_823_084 and round(body["p90"]) == 5_308_405
    bands = body["outcome_bands"]
    assert abs(bands["above_line"] + bands["between"] + bands["below_loan"] - 1) < 1e-9


def test_ranges_must_be_true_or_false(session, client):
    assert client.get(f"/firms/{alpha(session)}/simulation?ranges=maybe").status_code == 422
