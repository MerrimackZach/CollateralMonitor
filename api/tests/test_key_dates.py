"""Key dates per case (app/key_dates.py, docs/key_dates.md). The tests' as-of date is 2026-12-27 (conftest)."""
import os
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app import key_dates, security
from app.firm_purge import purge_firm
from app.models import Case, CaseDate, Firm
from app.users import create_user

PASSWORD = "a-good-long-password"
TODAY = date(2026, 12, 27)
CASE = {"case_type": "pi", "stage": "filed", "filed_date": "2025-01-01", "projected_fee": "50000", "jurisdiction": "NY"}


def bearer(user):
    return {"Authorization": f"Bearer {security.make_token(user.id, user.password_hash, os.environ['AUTH_SECRET'])[0]}"}


@pytest.fixture
def alice(session):
    return create_user(session, "alice@firm-a.test", PASSWORD)


def own_firm(anonymous, user, name="Alice Dates Firm", cases=1):
    """A firm the user owns, with `cases` identical cases. Returns (firm id, [case ids])."""
    made = anonymous.post("/firms", headers=bearer(user), json={
        "name": name, "state": "NY", "commitment_amount": "1000000", "outstanding_balance": "100000"})
    assert made.status_code == 201, made.text
    firm = made.json()["id"]
    ids = []
    for _ in range(cases):
        r = anonymous.post(f"/firms/{firm}/cases", headers=bearer(user), json=CASE)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return firm, ids


def demo(session, name="Demo Firm Alpha"):
    return session.scalar(select(Firm).where(Firm.name == name))


# ---------- the rules ----------

@pytest.mark.parametrize("days, status", [(-1, "past"), (0, "soon"), (30, "soon"), (31, "later")])
def test_status(days, status):
    assert key_dates.status_of(TODAY + timedelta(days=days), TODAY) == status


@pytest.mark.parametrize("kind, days, note, message", [
    ("verdict", 5, "", "Kind must be one of"),
    ("trial", 11 * 365, "", "within 2 years before and 10 years after"),
    ("trial", -3 * 365, "", "within 2 years before and 10 years after"),
    ("trial", 5, "call jane@example.com", "an email address"),
    ("trial", 5, "see 1:23-cv-04567", "docket number"),
])
def test_bad_dates_are_refused(kind, days, note, message):
    with pytest.raises(key_dates.KeyDateError, match=message):
        key_dates.check_date(kind, TODAY + timedelta(days=days), note, TODAY)


def test_note_is_trimmed():
    assert key_dates.check_date("trial", TODAY, "  Jury trial  ", TODAY) == "Jury trial"
    assert key_dates.check_date("trial", TODAY, "   ", TODAY) is None


def test_demo_dates(session):
    for firm in session.scalars(select(Firm)):  # start from no dates (undone after the test)
        for case in firm.cases:
            session.query(CaseDate).filter(CaseDate.case_id == case.id).delete()
    added = key_dates.seed_demo(session, TODAY)
    assert added and all(n == len(key_dates.DEMO_PLAN) for n in added.values())

    report = key_dates.firm_dates(session, demo(session), TODAY)
    assert (report.past, report.soon, report.later) == (1, 2, 3)
    assert [d.event_date for d in report.dates] == sorted(d.event_date for d in report.dates)
    trial = next(d for d in report.dates if d.kind == "trial")
    assert trial.status == "soon" and trial.share_of_value == max(d.share_of_value for d in report.dates)
    assert trial.high_impact == (trial.share_of_value >= key_dates.HIGH_IMPACT_SHARE)
    assert key_dates.seed_demo(session, TODAY) == {name: 0 for name in added}  # never twice


# ---------- the API ----------

def test_add_list_and_delete(session, anonymous, alice):
    firm, (case,) = own_firm(anonymous, alice)
    body = {"kind": "trial", "event_date": str(TODAY + timedelta(days=10)), "note": "Jury trial"}
    made = anonymous.post(f"/firms/{firm}/cases/{case}/key-dates", headers=bearer(alice), json=body)
    assert made.status_code == 201, made.text
    entry = made.json()
    assert entry["status"] == "soon" and entry["days_away"] == 10 and entry["kind_label"] == "Trial"
    assert entry["share_of_value"] == 1.0 and entry["high_impact"]  # the firm's only case

    report = anonymous.get(f"/firms/{firm}/key-dates", headers=bearer(alice)).json()
    assert report["soon"] == 1 and report["high_impact_soon"] == 1 and report["as_of"] == str(TODAY)
    assert [d["id"] for d in report["dates"]] == [entry["id"]]

    assert anonymous.delete(f"/firms/{firm}/key-dates/{entry['id']}", headers=bearer(alice)).status_code == 204
    assert anonymous.get(f"/firms/{firm}/key-dates", headers=bearer(alice)).json()["dates"] == []


def test_shares_split_across_cases(anonymous, alice):
    firm, cases = own_firm(anonymous, alice, cases=4)  # four identical cases: a quarter each
    for case in cases:
        body = {"kind": "deadline", "event_date": str(TODAY + timedelta(days=60))}
        assert anonymous.post(f"/firms/{firm}/cases/{case}/key-dates", headers=bearer(alice), json=body).status_code == 201
    report = anonymous.get(f"/firms/{firm}/key-dates", headers=bearer(alice)).json()
    assert [round(d["share_of_value"], 6) for d in report["dates"]] == [0.25] * 4
    assert report["later"] == 4 and report["high_impact_soon"] == 0


def test_bad_input_and_wrong_case(anonymous, alice):
    firm, (case,) = own_firm(anonymous, alice)
    other, (other_case,) = own_firm(anonymous, alice, name="Alice Second Firm")
    url = f"/firms/{firm}/cases/{case}/key-dates"
    assert anonymous.post(url, headers=bearer(alice), json={"kind": "verdict", "event_date": str(TODAY)}).status_code == 422
    leaky = {"kind": "trial", "event_date": str(TODAY), "note": "ssn 123-45-6789"}
    refused = anonymous.post(url, headers=bearer(alice), json=leaky)
    assert refused.status_code == 422 and "123-45-6789" not in refused.text  # never echoed
    wrong = anonymous.post(f"/firms/{firm}/cases/{other_case}/key-dates", headers=bearer(alice),
                           json={"kind": "trial", "event_date": str(TODAY)})
    assert wrong.status_code == 404  # the case belongs to another firm


def test_demo_firms_read_only_and_firms_private(session, anonymous, alice):
    alpha = demo(session)
    case = session.scalar(select(Case.id).where(Case.firm_id == alpha.id))
    body = {"kind": "trial", "event_date": str(TODAY)}
    assert anonymous.get(f"/firms/{alpha.id}/key-dates", headers=bearer(alice)).status_code == 200
    assert anonymous.post(f"/firms/{alpha.id}/cases/{case}/key-dates", headers=bearer(alice), json=body).status_code == 403

    firm, _ = own_firm(anonymous, alice)
    bob = create_user(session, "bob@firm-b.test", PASSWORD)
    assert anonymous.get(f"/firms/{firm}/key-dates", headers=bearer(bob)).status_code == 404


def test_purge_removes_dates(session, anonymous, alice):
    firm, (case,) = own_firm(anonymous, alice)
    body = {"kind": "mediation", "event_date": str(TODAY + timedelta(days=5))}
    assert anonymous.post(f"/firms/{firm}/cases/{case}/key-dates", headers=bearer(alice), json=body).status_code == 201
    purge_firm(session, firm)
    assert session.scalar(select(CaseDate).where(CaseDate.case_id == case)) is None
