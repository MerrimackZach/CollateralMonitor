"""Step 6a: every firm page, the firm PDF and the Compare form use the assumption version in force.

Each test approves its own version inside a transaction that is rolled back, so nothing is kept.
"""
import json
from dataclasses import replace
from decimal import Decimal

import numpy as np
import pytest
from recalibration_proposal import PROPOSAL
from sqlalchemy import select
from test_compare_api import (
    public,  # noqa: F401  (a fixture: a small invented public-case file)
)
from test_report_pdf import text_of

from app import assumptions
from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
from app.models import AssumptionVersion, Facility, Firm
from app.report import gather_report
from app.report_pdf import render_pdf
from app.services import load_case_inputs, load_facility_terms
from engine import review as rv
from engine.assumptions import (
    baseline_cells,
    cells_from_json,
    cells_to_json,
    model_from_cells,
)
from engine.transition import LookupTransitionModel
from engine.valuation import value_portfolio

SIM = {"correlations": ALERT_CORRELATIONS, "n_scenarios": ALERT_SCENARIOS, "seed": ALERT_SEED}  # the dashboard's


@pytest.fixture
def no_waiting(session):
    for version in session.scalars(select(AssumptionVersion).where(AssumptionVersion.status == "proposed")):
        version.status = "rejected"
    session.flush()


def approve(session, proposal: dict, reason: str = "") -> AssumptionVersion:
    version = assumptions.propose(session, proposal)
    assumptions.approve(session, version.id, "Test", reason)
    assert assumptions.in_force(session).id == version.id
    return version


def lower() -> dict:
    """Version 1 with every recovery chance 5 points lower: borrowing bases fall, so no reason is needed."""
    cells = [replace(c, probability=c.probability - Decimal("0.05")) for c in baseline_cells()]
    return {"description": "Test: recovery 5 points lower", "cells": cells_to_json(cells)}


def firms(session):
    return session.scalars(select(Firm).join(Facility, Facility.firm_id == Firm.id).order_by(Firm.id).distinct()).all()


def test_version_1_gives_todays_figures(session):
    if assumptions.in_force(session).id != 1:
        pytest.skip("another version has been approved in this database")
    for firm in session.scalars(select(Firm)):
        cases = load_case_inputs(session, firm.name)
        now = value_portfolio(cases, assumptions.current_model(session))
        before = value_portfolio(cases, LookupTransitionModel())
        assert now.total_present_value == before.total_present_value
        assert now.case_valuations == before.case_valuations


def test_firm_pages_follow_an_approved_version(session, client, no_waiting):
    old = {f.id: client.get(f"/firms/{f.id}/borrowing-base").json()["borrowing_base"] for f in firms(session)}
    version = approve(session, lower())
    cells = cells_from_json(version.cells)
    for firm in firms(session):
        cases, terms = load_case_inputs(session, firm.name), load_facility_terms(session, firm.name)
        expected = rv.firm_figures(cases, cells, terms, **SIM)
        total = value_portfolio(cases, model_from_cells(cells)).total_present_value
        base = client.get(f"/firms/{firm.id}/borrowing-base").json()
        status = client.get(f"/firms/{firm.id}/covenant-status").json()
        assert Decimal(base["borrowing_base"]) == expected.borrowing_base < Decimal(old[firm.id])
        assert Decimal(status["borrowing_base"]) == expected.borrowing_base
        assert status["simulation"]["exact_breach_probability"] == expected.breach_probability
        assert status["level"] == expected.covenant_level
        for page in ("valuation", "concentration"):
            assert Decimal(client.get(f"/firms/{firm.id}/{page}").json()["total_present_value"]) == total
        sim = client.get(f"/firms/{firm.id}/simulation").json()
        assert Decimal(str(sim["phase2_present_value"])) == total
        # The lending range's middle is the dashboard's figure, whatever version is in force
        middle = client.get(f"/firms/{firm.id}/lending-range").json()["middle"]
        assert Decimal(middle["borrowing_base"]) == expected.borrowing_base


def test_the_pdf_names_the_version(session, client, no_waiting):
    firm = firms(session)[0]
    assert "Assumptions: version 1" in text_of(render_pdf(gather_report(session, firm.id)))
    version = approve(session, lower())
    report = gather_report(session, firm.id)
    assert report.assumptions.startswith(f"Assumptions: version {version.id}, approved ")
    assert report.assumptions.endswith(" by Test.")
    assert f"version {version.id}" in text_of(render_pdf(report))


def test_compare_uses_the_version(session, client, public, no_waiting):  # noqa: F811
    request = {"case_type": "pi", "filed_date": "2025-12-14", "as_of": "2026-12-14", "stage": "discovery",
               "projected_fee": "100000", "nos": 360, "district": "17"}
    before = client.post("/public/compare", json=request).json()
    approve(session, lower())
    after = client.post("/public/compare", json=request).json()
    assert after["model"]["probability"] == pytest.approx(before["model"]["probability"] - 0.05)


def test_compare_draws_a_versions_own_curve(session, client, public, no_waiting):  # noqa: F811
    proposal = json.loads(PROPOSAL.read_text())
    version = approve(session, proposal, reason="Test")  # the real proposal raises a borrowing base
    curve = next(c for c in cells_from_json(version.cells) if (c.case_type, c.stage) == ("pi", "filed")).curve
    request = {"case_type": "pi", "filed_date": "2025-12-14", "as_of": "2026-12-14", "stage": "filed",
               "projected_fee": "100000", "nos": 360, "district": "17"}
    body = client.post("/public/compare", json=request).json()
    expected = np.interp(body["curve_months"], np.arange(len(curve.share_open)), curve.share_open)
    assert body["model_curve"] == pytest.approx(list(expected), abs=1e-12)
