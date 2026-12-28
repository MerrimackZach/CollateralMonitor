"""POST /firms/{id}/screen (database): a prospective case, valued without being saved."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from test_api import new_firm

from app import assumptions
from app.analytics import ALERT_CORRELATIONS, ALERT_SCENARIOS, ALERT_SEED
from app.models import Case, Firm
from app.services import (
    COMMON_BENEFIT_DEFAULT,
    load_case_inputs,
    load_facility_terms,
    prospective_case,
)
from engine.screening import screen_case

PI = {"case_type": "pi", "stage": "settlement_talks", "filed_date": "2025-03-01",
      "projected_fee": "150000.00", "jurisdiction": "NY"}


def firm_id(session, name):
    return session.scalar(select(Firm.id).where(Firm.name == name))


def test_alpha_pinned(session, client):
    """Worked out with the engine outside the database (version 1, as of 2026-12-27)."""
    r = client.post(f"/firms/{firm_id(session, 'Demo Firm Alpha')}/screen", json={**PI, "advance": "50000"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["case"]["present_value"] == "124171.98"
    assert body["before"]["borrowing_base"] == "1004482.65" and body["after"]["borrowing_base"] == "1076042.47"
    assert body["after"]["outstanding"] == "1124000.00"
    assert body["before"]["breach_probability"] == 0.1972 and body["after"]["breach_probability"] == 0.1811
    assert body["before"]["breach_probability_ranges"] == 0.2167  # with assumption ranges
    assert body["after"]["breach_probability_ranges"] == 0.2014
    assert body["added_counted_value"] == "167632.17"
    assert body["flags"] == [
        "It adds $167,632 of counted value, more than its own $124,172: a bigger total loosens the caps on "
        "cases already there.",
        "The loan stays over the borrowing base: $47,958 over, against $69,517 today.",
    ]
    assert "not legal advice" in body["note"] and body["n_scenarios"] == ALERT_SCENARIOS


def test_matches_the_engine_under_the_version_in_force(session, client):
    name = "Demo Firm Charlie"
    body = {**PI, "case_type": "mass_tort", "stage": "discovery", "jurisdiction": "TX",
            "mdl_docket": "2738", "projected_fee": "400000.00", "fee_share": "0.5", "advance": "100000"}
    got = client.post(f"/firms/{firm_id(session, name)}/screen", json=body).json()
    fields = {k: v for k, v in body.items() if k != "advance"}
    new = prospective_case(session, name, **{**fields, "projected_fee": Decimal("400000"),
                                             "fee_share": Decimal("0.5"),
                                             "filed_date": date(2025, 3, 1)})
    r = screen_case(load_case_inputs(session, name), new, assumptions.current_model(session),
                    load_facility_terms(session, name), advance=Decimal("100000"),
                    correlations=ALERT_CORRELATIONS, n_scenarios=ALERT_SCENARIOS, seed=ALERT_SEED)
    assert got["version"] == assumptions.in_force(session).id
    assert Decimal(got["after"]["borrowing_base"]) == r.after.borrowing_base
    assert got["after"]["breach_probability"] == r.after.breach_probability
    assert got["flags"] == r.flags
    assert [s["key"] for s in got["shares"]] == ["single_case", "case_type", "jurisdiction", "mdl"]


def test_the_case_gets_the_firms_terms(session):
    """Same common-benefit share and maturity as the firm's own cases."""
    name = "Demo Firm Bravo"
    new = prospective_case(session, name, case_type="mass_tort", stage="filed", filed_date=date(2025, 1, 1),
                           projected_fee=Decimal("100000"), jurisdiction="TX", mdl_docket="9999")
    held = load_case_inputs(session, name)[0]
    assert new.common_benefit_share == COMMON_BENEFIT_DEFAULT  # no assessment on file for 9999
    assert new.net_fee == Decimal("80000")
    assert new.months_to_maturity == held.months_to_maturity
    plain = prospective_case(session, name, case_type="pi", stage="filed", filed_date=date(2025, 1, 1),
                             projected_fee=Decimal("100000"), jurisdiction="TX")
    assert plain.common_benefit_share == 0


def test_nothing_is_saved(session, client):
    before = session.scalar(select(func.count(Case.id)))
    assert client.post(f"/firms/{firm_id(session, 'Demo Firm Alpha')}/screen", json=PI).status_code == 200
    assert session.scalar(select(func.count(Case.id))) == before


def test_new_firm_without_cases(client):
    firm = new_firm(client)
    body = client.post(f"/firms/{firm}/screen", json=PI).json()
    assert Decimal(body["before"]["present_value"]) == 0
    assert Decimal(body["after"]["present_value"]) == Decimal(body["case"]["present_value"])


def test_bad_requests(session, client):
    alpha = firm_id(session, "Demo Firm Alpha")
    assert client.post("/firms/1000000/screen", json=PI).status_code == 404
    for bad in ({"advance": "-1"}, {"mdl_docket": "2738"}, {"projected_fee": "0"}, {"stage": "trial"},
                {"jurisdiction": "New York"}, {"fee_share": "1.5"}, {"filed_date": "2999-01-01"}):
        r = client.post(f"/firms/{alpha}/screen", json={**PI, **bad})
        assert r.status_code == 422, bad
