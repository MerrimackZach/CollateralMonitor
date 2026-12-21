"""Recalibration step 5c: each firm's lending range and the review's safe figure (database)."""
import json
from decimal import Decimal

import pytest
from recalibration_proposal import PROPOSAL
from sqlalchemy import select

from app import assumptions
from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
from app.models import AssumptionVersion, Facility, Firm
from app.proposal_review import review_version
from app.services import load_case_inputs, load_facility_terms
from engine import review as rv
from engine.assumptions import cells_from_json


def firms_with_loans(session):
    return session.scalars(select(Firm).join(Facility, Facility.firm_id == Firm.id).order_by(Firm.id).distinct()).all()


@pytest.fixture
def no_waiting(session):
    for version in session.scalars(select(AssumptionVersion).where(AssumptionVersion.status == "proposed")):
        version.status = "rejected"
    session.flush()


def test_middle_is_the_version_in_force(session, client):
    version = assumptions.in_force(session)
    for firm in firms_with_loans(session):
        body = client.get(f"/firms/{firm.id}/lending-range").json()
        assert body["version"] == version.id
        figures = rv.firm_figures(load_case_inputs(session, firm.name), cells_from_json(version.cells),
                                  load_facility_terms(session, firm.name), correlations=ALERT_CORRELATIONS,
                                  n_scenarios=ALERT_SCENARIOS, seed=ALERT_SEED)
        assert Decimal(body["middle"]["borrowing_base"]) == figures.borrowing_base
        assert body["middle"]["covenant_level"] == figures.covenant_level


def test_middle_matches_the_dashboard_while_version_1_is_in_force(session, client):
    if assumptions.in_force(session).id != 1:
        pytest.skip("the dashboard switches to the version in force in step 6")
    for firm in firms_with_loans(session):
        body = client.get(f"/firms/{firm.id}/lending-range").json()
        today = client.get(f"/firms/{firm.id}/covenant-status").json()
        assert body["middle"]["borrowing_base"] == today["borrowing_base"]
        assert body["middle"]["breach_probability"] == today["simulation"]["exact_breach_probability"]


def test_range_shape_and_watch_notice(session, client):
    for firm in firms_with_loans(session):
        body = client.get(f"/firms/{firm.id}/lending-range").json()
        safe, middle, aggressive = (Decimal(body[k]["borrowing_base"]) for k in ("safe", "middle", "aggressive"))
        assert body["in_order"] == (safe <= middle <= aggressive)
        assert body["watch"] == (Decimal(body["outstanding"]) > safe)
        positions = body["positions"]
        assert [p["position"] for p in positions] == list(range(0, 101, 5))
        assert [p["official"] for p in positions].count(True) == 1 and positions[10]["official"]
        assert Decimal(positions[0]["borrowing_base"]) == safe
        assert Decimal(positions[10]["borrowing_base"]) == middle
        assert Decimal(positions[20]["borrowing_base"]) == aggressive
        assert len(body["cells"]) == 9 and all(c["public_data"] for c in body["cells"])
        assert "never sets a limit" in body["aggressive_note"] and "What-if only" in body["slider_note"]


def test_unknown_firm(client):
    assert client.get("/firms/1000000/lending-range").status_code == 404


def test_review_shows_the_safe_figure(session, no_waiting):
    version = assumptions.propose(session, json.loads(PROPOSAL.read_text()))
    review = review_version(session, version, assumptions.in_force(session).id)
    for firm in review.firms:
        assert firm.watch == (firm.outstanding > firm.safe_borrowing_base)
        assert firm.safe_borrowing_base <= firm.after.borrowing_base
