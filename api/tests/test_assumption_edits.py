"""Editable assumptions (docs/editable_assumptions.md): propose a change by typing values into cells.

Maker-checker: anyone signed in may propose, only an admin may approve, and nothing changes until then.
"""
import json
import os
from decimal import Decimal

import pytest
from recalibration_proposal import PROPOSAL
from sqlalchemy import select

from app import assumptions, security
from app.models import AssumptionVersion, Firm
from app.services import load_case_inputs
from app.users import create_user
from engine.valuation import value_portfolio

PASSWORD = "a-good-long-password"


def bearer(user):
    return {"Authorization": f"Bearer {security.make_token(user.id, user.password_hash, os.environ['AUTH_SECRET'])[0]}"}


@pytest.fixture
def no_waiting(session):
    """Set aside any proposal already in the database (undone after the test)."""
    for version in session.scalars(select(AssumptionVersion).where(AssumptionVersion.status == "proposed")):
        version.status = "rejected"
    session.flush()


@pytest.fixture
def analyst(session):
    return create_user(session, "maker@firm.test", PASSWORD)


def cell(version, case_type, stage):
    return next(c for c in version.cells if (c["case_type"], c["stage"]) == (case_type, stage))


PI_FILED_UP = [{"case_type": "pi", "stage": "filed", "probability": "0.70"}]


# ---------- the rules ----------

def test_an_edit_changes_only_the_named_cell(session, no_waiting):
    base = assumptions.in_force(session)
    version = assumptions.propose_edit(session, PI_FILED_UP, "Recent PI verdicts", "maker@firm.test")
    assert version.status == "proposed" and version.based_on == base.id
    assert version.proposed_by == "maker@firm.test" and version.description == "Recent PI verdicts"
    assert cell(version, "pi", "filed")["probability"] == "0.70"
    assert cell(version, "pi", "filed")["edit"] == {"probability": {"from": "0.65", "to": "0.70"}}
    for before, after in zip(base.cells, version.cells):
        if (before["case_type"], before["stage"]) != ("pi", "filed"):
            assert {k: v for k, v in after.items() if k != "edit"} == before and "edit" not in after
    assert assumptions.in_force(session).id == base.id  # nothing changes until approved


def test_years_can_change_where_timing_is_typed(session, no_waiting):
    version = assumptions.propose_edit(
        session, [{"case_type": "mass_tort", "stage": "filed", "years": "6.5"}], "Slower MDLs", "maker@firm.test")
    assert cell(version, "mass_tort", "filed")["edit"] == {"years": {"from": "5.0", "to": "6.5"}}


def test_an_approved_edit_changes_the_valuation(session, no_waiting):
    version = assumptions.propose_edit(session, PI_FILED_UP, "Recent PI verdicts", "maker@firm.test")
    before, after = assumptions.model_for(assumptions.in_force(session)), assumptions.model_for(version)
    changed = 0
    for name in session.scalars(select(Firm.name)):
        cases = load_case_inputs(session, name)
        if any(c.case_type == "pi" and c.stage == "filed" for c in cases):
            assert value_portfolio(cases, after).total_present_value > value_portfolio(cases, before).total_present_value
            changed += 1
        else:
            assert value_portfolio(cases, after).total_present_value == value_portfolio(cases, before).total_present_value
    assert changed  # the demo firms hold filed PI cases


@pytest.mark.parametrize("changes, message", [
    ([{"case_type": "pi", "stage": "trial", "probability": "0.5"}], "no pi / trial cell"),
    ([{"case_type": "pi", "stage": "filed", "probability": "65"}], "between 0.01 and 0.99"),
    ([{"case_type": "pi", "stage": "filed", "probability": "0"}], "between 0.01 and 0.99"),
    ([{"case_type": "pi", "stage": "filed", "years": "40"}], "between 0.1 and 15"),
    ([{"case_type": "pi", "stage": "filed", "probability": "abc"}], "must be a number"),
    ([{"case_type": "pi", "stage": "filed", "probability": "0.123456"}], "at most 4 decimal places"),
    ([{"case_type": "pi", "stage": "filed", "probability": "0.65"}], "Nothing changed"),
    ([], "Nothing changed"),
    (PI_FILED_UP + PI_FILED_UP, "listed twice"),
])
def test_bad_edits_are_refused(session, no_waiting, changes, message):
    with pytest.raises(assumptions.InvalidEdit, match=message):
        assumptions.propose_edit(session, changes, "Why", "maker@firm.test")
    assert assumptions.pending(session) is None  # nothing stored


def test_a_reason_is_required(session, no_waiting):
    with pytest.raises(assumptions.ReasonRequired):
        assumptions.propose_edit(session, PI_FILED_UP, "   ", "maker@firm.test")


def test_one_proposal_waits_at_a_time(session, no_waiting):
    first = assumptions.propose_edit(session, PI_FILED_UP, "Why", "maker@firm.test")
    with pytest.raises(assumptions.VersionConflict, match=f"Version {first.id} is still waiting"):
        assumptions.propose_edit(session, PI_FILED_UP, "Why", "maker@firm.test")


def test_measured_timing_keeps_its_years(session, no_waiting):
    """Once court-data curves are in force, a curved cell's years can't be typed over; its recovery chance can."""
    recalibrated = assumptions.propose(session, json.loads(PROPOSAL.read_text()))
    assumptions.approve(session, recalibrated.id, "Tester", "Court-data recalibration")
    curved = next(c for c in recalibrated.cells if c.get("curve") is not None)
    key = {"case_type": curved["case_type"], "stage": curved["stage"]}
    with pytest.raises(assumptions.InvalidEdit, match="measured from court data"):
        assumptions.propose_edit(session, [{**key, "years": "9"}], "Why", "maker@firm.test")
    new_chance = "0.5" if Decimal(curved["probability"]) != Decimal("0.5") else "0.6"
    version = assumptions.propose_edit(session, [{**key, "probability": new_chance}], "Why", "maker@firm.test")
    assert cell(version, key["case_type"], key["stage"])["curve"] == curved["curve"]  # the curve is kept


# ---------- the API ----------

def test_analyst_proposes_admin_approves(session, anonymous, client, analyst, no_waiting):
    body = {"description": "Recent PI verdicts", "changes": PI_FILED_UP}
    made = anonymous.post("/assumptions/edits", headers=bearer(analyst), json=body)
    assert made.status_code == 201, made.text
    version = made.json()
    assert version["status"] == "proposed" and version["proposed_by"] == "maker@firm.test"

    cells = anonymous.get(f"/assumptions/{version['id']}/cells", headers=bearer(analyst)).json()
    assert len(cells) == 9
    edited = next(c for c in cells if (c["case_type"], c["stage"]) == ("pi", "filed"))
    assert edited["probability"] == "0.70" and edited["edit"]["probability"]["from"] == "0.65"

    decision = {"decided_by": "Reviewer", "reason": "Checked against recent verdicts"}
    assert anonymous.post(f"/assumptions/{version['id']}/approve", headers=bearer(analyst), json=decision).status_code == 403
    approved = client.post(f"/assumptions/{version['id']}/approve", json=decision)
    assert approved.status_code == 200, approved.text
    assert approved.json()["in_force"]


def test_api_refuses_bad_edits_with_422(client, no_waiting):
    bad = {"description": "Why", "changes": [{"case_type": "pi", "stage": "filed", "probability": "65"}]}
    response = client.post("/assumptions/edits", json=bad)
    assert response.status_code == 422 and "between 0.01 and 0.99" in response.json()["detail"]
    assert client.post("/assumptions/edits", json={"description": "Why", "changes": PI_FILED_UP}).status_code == 201
    assert client.post("/assumptions/edits", json={"description": "Why", "changes": PI_FILED_UP}).status_code == 409


def test_withdraw_by_proposer_or_admin_only(session, anonymous, client, analyst, no_waiting):
    other = create_user(session, "someone-else@firm.test", PASSWORD)
    body = {"description": "Why", "changes": PI_FILED_UP}
    first = anonymous.post("/assumptions/edits", headers=bearer(analyst), json=body).json()["id"]
    assert anonymous.delete(f"/assumptions/{first}", headers=bearer(other)).status_code == 403
    assert anonymous.delete(f"/assumptions/{first}", headers=bearer(analyst)).status_code == 204
    assert session.get(AssumptionVersion, first) is None

    second = anonymous.post("/assumptions/edits", headers=bearer(analyst), json=body).json()["id"]
    assert client.delete(f"/assumptions/{second}").status_code == 204  # the admin may too
    assert client.delete("/assumptions/1").status_code == 409  # a decided version never goes
