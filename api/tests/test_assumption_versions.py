"""Recalibration step 5: assumption versions in the database (app/assumptions.py)."""
import json
from datetime import date
from decimal import Decimal

import pytest
from recalibration_proposal import PROPOSAL
from sqlalchemy import select

from app import assumptions
from app.models import AssumptionVersion, Firm
from app.services import load_case_inputs
from engine.inputs import CaseInput
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio


@pytest.fixture
def no_waiting(session):
    """Set aside any proposal already in the database (undone after the test)."""
    for version in session.scalars(select(AssumptionVersion).where(AssumptionVersion.status == "proposed")):
        version.status = "rejected"
    session.flush()


def test_version_1_is_approved_and_in_force(session):
    version_1 = session.get(AssumptionVersion, 1)
    assert version_1.status == "approved" and version_1.based_on is None
    assert assumptions.in_force(session).id == 1


def test_version_1_values_every_firm_as_today(session):
    model = assumptions.model_for(session.get(AssumptionVersion, 1))
    names = session.scalars(select(Firm.name)).all()
    assert names
    for name in names:
        cases = load_case_inputs(session, name)
        assert value_portfolio(cases, model) == value_portfolio(cases, LookupTransitionModel())


def test_propose_stores_a_waiting_version(session, no_waiting):
    proposal = json.loads(PROPOSAL.read_text())
    version = assumptions.propose(session, proposal)
    assert version.id > 1 and version.status == "proposed" and version.based_on == 1
    assert version.k_timing == "0" and version.data_end.isoformat() == "2026-09-30"
    assert assumptions.in_force(session).id == 1  # a proposal changes nothing until approved

    stored = session.get(AssumptionVersion, version.id)
    session.expire(stored)  # read it back from the database, not from memory
    model = assumptions.model_for(stored)
    curve = next(c for c in stored.cells if (c["case_type"], c["stage"]) == ("pi", "filed"))["curve"]
    outlook = model.outlook(CaseInput("pi", "filed", date(2025, 1, 1), Decimal(1), "NY"))
    assert list(outlook.curve.share_open) == curve  # every digit survives the database


def test_only_one_proposal_waits_at_a_time(session, no_waiting):
    proposal = json.loads(PROPOSAL.read_text())
    first = assumptions.propose(session, proposal)
    with pytest.raises(ValueError, match=f"Version {first.id} is still waiting"):
        assumptions.propose(session, proposal)


def test_a_malformed_proposal_is_refused(session, no_waiting):
    proposal = json.loads(PROPOSAL.read_text())
    proposal["cells"][0]["curve"] = [0.5] * 361  # does not start at 1
    with pytest.raises(ValueError):
        assumptions.propose(session, proposal)
    assert assumptions.pending(session) is None
