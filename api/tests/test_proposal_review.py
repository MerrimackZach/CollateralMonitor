"""Recalibration step 5b: reviewing, approving, rejecting and withdrawing versions (database).

Every test runs inside a transaction that is rolled back, so nothing here is kept.
"""
import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from recalibration_proposal import PROPOSAL
from sqlalchemy import func, select

from app import assumptions
from app.models import AssumptionVersion, Firm
from app.proposal_review import review_version
from engine.assumptions import baseline_cells, cells_to_json


@pytest.fixture
def no_waiting(session):
    """Set aside any proposal already in the database (undone after the test)."""
    for version in session.scalars(select(AssumptionVersion).where(AssumptionVersion.status == "proposed")):
        version.status = "rejected"
    session.flush()


def shifted(change: str) -> dict:
    """Version 1 with every recovery chance moved by `change`: + raises borrowing bases, - lowers them."""
    cells = [replace(c, probability=c.probability + Decimal(change)) for c in baseline_cells()]
    return {"description": f"Test: recovery {change}", "cells": cells_to_json(cells)}


def real() -> dict:
    return json.loads(PROPOSAL.read_text())


def test_versions_are_numbered_without_gaps(session, no_waiting):
    highest = session.scalar(select(func.max(AssumptionVersion.id)))
    version = assumptions.propose(session, shifted("-0.05"))
    assert version.id == highest + 1
    assumptions.withdraw(session, version.id)
    assert session.get(AssumptionVersion, version.id) is None
    assert assumptions.propose(session, shifted("-0.05")).id == highest + 1  # the number is free again


def test_review_before_figures_are_todays(session, client, no_waiting):
    """'Before' is version 1, so it must match what the dashboard shows now."""
    version = assumptions.propose(session, real())
    review = review_version(session, version, 1)
    assert review.firms and {f.name for f in review.firms} <= set(session.scalars(select(Firm.name)))
    for firm in review.firms:
        today = client.get(f"/firms/{firm.firm_id}/covenant-status").json()
        assert firm.before.borrowing_base == Decimal(today["borrowing_base"])
        assert firm.before.available_credit == Decimal(today["available_credit"])
        assert firm.before.covenant_level == today["level"]
        assert firm.before.breach_probability == today["simulation"]["exact_breach_probability"]


def test_review_of_the_real_proposal(session, no_waiting):
    version = assumptions.propose(session, real())
    review = review_version(session, version, 1)
    assert not review.out_of_date
    tails = {w.message.split(":")[0] for w in review.warnings if w.kind == "tail"}
    assert tails == {"class_action settlement_talks", "pi settlement_talks"}
    for firm in review.firms:
        assert [s.step for s in firm.steps] == ["discounting", "timing", "recovery"]
        assert sum(s.borrowing_base for s in firm.steps) == firm.after.borrowing_base - firm.before.borrowing_base
        assert sum(s.present_value for s in firm.steps) == firm.after.present_value - firm.before.present_value
        assert firm.borrowing_base_rises == (firm.after.borrowing_base > firm.before.borrowing_base)
    assert review.reason_required == any(f.borrowing_base_rises for f in review.firms)
    rises = {w.message.split(":")[0] for w in review.warnings if w.kind == "borrowing_base_rises"}
    assert rises == {f.name for f in review.firms if f.borrowing_base_rises}


def test_a_rise_needs_a_written_reason(session, no_waiting):
    version = assumptions.propose(session, shifted("+0.05"))
    with pytest.raises(assumptions.ReasonRequired, match="written reason"):
        assumptions.approve(session, version.id, "Zachary")
    assert version.status == "proposed" and assumptions.in_force(session).id == 1

    approved, review = assumptions.approve(session, version.id, " Zachary ", "Checked against the funded book")
    assert review.reason_required
    assert (approved.status, approved.decided_by, approved.reason) == ("approved", "Zachary", "Checked against the funded book")
    assert assumptions.in_force(session).id == version.id


def test_a_fall_needs_no_reason(session, no_waiting):
    version = assumptions.propose(session, shifted("-0.05"))
    approved, review = assumptions.approve(session, version.id, "Zachary")
    assert not review.reason_required and approved.reason is None
    assert assumptions.in_force(session).id == version.id


def test_a_name_is_required(session, no_waiting):
    version = assumptions.propose(session, shifted("-0.05"))
    for name in ("", "   ", "x" * 101):
        with pytest.raises(assumptions.ReasonRequired):
            assumptions.approve(session, version.id, name)
        with pytest.raises(assumptions.ReasonRequired):
            assumptions.reject(session, version.id, name)


def test_a_decided_version_never_changes(session, no_waiting):
    version = assumptions.propose(session, shifted("-0.05"))
    assumptions.reject(session, version.id, "Zachary", "Not yet")
    assert assumptions.in_force(session).id == 1
    for action in (lambda: assumptions.approve(session, version.id, "Zachary"),
                   lambda: assumptions.reject(session, version.id, "Zachary"),
                   lambda: assumptions.withdraw(session, version.id)):
        with pytest.raises(assumptions.VersionConflict, match="already rejected"):
            action()
    with pytest.raises(assumptions.VersionConflict):
        assumptions.withdraw(session, 1)


def test_an_out_of_date_proposal_cannot_be_approved(session, no_waiting):
    version = assumptions.propose(session, shifted("-0.05"))
    # Something else was approved after this proposal was made
    session.add(AssumptionVersion(
        id=assumptions.next_number(session), status="approved", description="Test", created_at=datetime.now(UTC),
        based_on=1, cells=cells_to_json(baseline_cells()), decided_by="Test", decided_at=datetime.now(UTC),
    ))
    session.flush()
    assert review_version(session, version, assumptions.in_force(session).id).out_of_date
    with pytest.raises(assumptions.VersionConflict, match="now in force"):
        assumptions.approve(session, version.id, "Zachary", "reason")


def test_missing_version(session):
    with pytest.raises(assumptions.VersionNotFound):
        assumptions.approve(session, 10_000, "Zachary")


# ---------- the API ----------

def test_api_list_and_review(session, client, no_waiting):
    version = assumptions.propose(session, real())
    versions = client.get("/assumptions").json()
    assert [v["id"] for v in versions if v["in_force"]] == [1]
    assert versions[-1]["id"] == version.id and versions[-1]["status"] == "proposed"

    review = client.get(f"/assumptions/{version.id}/review").json()
    assert review["based_on"] == 1 and len(review["cells"]) == 9 and review["firms"]
    assert "not verified" in review["names_note"]
    assert client.get("/assumptions/1/review").status_code == 409  # nothing to compare version 1 with
    assert client.get("/assumptions/10000/review").status_code == 404


def test_api_approve_and_reject(session, client, no_waiting):
    version = assumptions.propose(session, shifted("+0.05"))
    url = f"/assumptions/{version.id}"
    assert client.post(f"{url}/approve", json={"decided_by": "Zachary"}).status_code == 422
    assert client.post(f"{url}/approve", json={"decided_by": "", "reason": "x"}).status_code == 422
    response = client.post(f"{url}/approve", json={"decided_by": "Zachary", "reason": "Reviewed"})
    assert response.status_code == 200
    assert response.json()["in_force"] and response.json()["reason"] == "Reviewed"
    assert client.post(f"{url}/reject", json={"decided_by": "Zachary"}).status_code == 409
