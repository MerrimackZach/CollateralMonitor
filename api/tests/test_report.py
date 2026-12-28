"""Tests for gathering the report's numbers. Every write is rolled back."""
from datetime import date

import pytest
from fastapi import HTTPException

from app.models import Firm
from app.report import gather_report

REPORT_DATE = date(2026, 12, 3)
MODERATE = {"mass_tort_correlation": 0.3, "class_action_correlation": 0.2}


def firm_id_named(client, name):
    firms = client.get("/firms").json()
    return next(f["id"] for f in firms if f["name"] == name)


def test_report_matches_the_api(client, session):
    fid = firm_id_named(client, "Demo Firm Bravo")
    report = gather_report(session, fid, as_of=REPORT_DATE)

    assert report.firm_name == "Demo Firm Bravo"
    assert report.as_of == REPORT_DATE
    # Each part must be exactly what the matching endpoint returns.
    parts = {
        "covenant-status": report.covenant,
        "borrowing-base": report.borrowing,
        "valuation": report.valuation,
        "concentration": report.concentration,
    }
    for path, part in parts.items():
        reply = client.get(f"/firms/{fid}/{path}").json()
        assert part.model_dump(mode="json") == reply, path


def test_moderate_row_matches_the_simulation_endpoint(client, session):
    fid = firm_id_named(client, "Demo Firm Bravo")
    report = gather_report(session, fid)

    assert [row.setting for row in report.simulations] == [
        "Independent",
        "Moderate",
        "High",
    ]
    moderate = report.simulations[1].run.model_dump(mode="json")
    assert moderate == client.get(f"/firms/{fid}/simulation", params=MODERATE).json()


def test_higher_correlation_widens_the_range(client, session):
    # Bravo with net fees and maturity: P10 $2.28M, $2.22M, $2.15M and
    # P90 $5.15M, $5.20M, $5.25M from independent to high.
    report = gather_report(session, firm_id_named(client, "Demo Firm Bravo"))
    p10 = [row.run.p10 for row in report.simulations]
    p90 = [row.run.p90 for row in report.simulations]
    assert p10[0] > p10[1] > p10[2]
    assert p90[0] < p90[1] < p90[2]


def test_report_date_defaults_to_today(client, session):
    report = gather_report(session, firm_id_named(client, "Demo Firm Alpha"))
    assert report.as_of == date.today()


def test_firm_without_a_facility_is_409(session):
    firm = Firm(name="No Facility Firm", state="NY")
    session.add(firm)
    session.flush()
    with pytest.raises(HTTPException) as caught:
        gather_report(session, firm.id)
    assert caught.value.status_code == 409


def test_missing_firm_is_404(session):
    with pytest.raises(HTTPException) as caught:
        gather_report(session, 999_999)
    assert caught.value.status_code == 404
