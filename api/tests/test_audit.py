"""Security step 3 (docs/security_plan.md): the audit log, the firm purge and the lockout message.

Audit entries are written on their own connection and committed at once, so they outlive each test's rollback;
every test uses its own email addresses to find just its entries.
"""
import os
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app import audit, firm_purge, security
from app.database import SessionLocal
from app.models import AdvanceRate, Case, ConcentrationLimit, Facility, Firm
from app.users import create_user

PASSWORD = "a-good-long-password"
CASE = {"case_type": "pi", "stage": "filed", "filed_date": "2025-01-01", "projected_fee": "50000", "jurisdiction": "NY"}


def unique(name: str) -> str:
    return f"{name}-{uuid.uuid4().hex[:8]}@audit.test"


def bearer(user):
    return {"Authorization": f"Bearer {security.make_token(user.id, user.password_hash, os.environ['AUTH_SECRET'])[0]}"}


def log_for(email):
    with SessionLocal() as db:
        return [(e.action, e.outcome, e.firm_id, e.detail) for e in reversed(audit.entries(db, email=email))]


def demo(session):
    return session.scalar(select(Firm.id).where(Firm.name == "Demo Firm Alpha"))


def test_reads_and_changes_are_logged(session, anonymous):
    user = create_user(session, unique("reader"), PASSWORD)
    alpha = demo(session)
    anonymous.get(f"/firms/{alpha}/valuation", headers=bearer(user))
    anonymous.patch(f"/firms/{alpha}/facility", headers=bearer(user), json={"outstanding_balance": "1"})
    assert log_for(user.email) == [
        ("read", "allowed", alpha, f"GET /firms/{alpha}/valuation"),
        ("change", "denied", alpha, f"PATCH /firms/{alpha}/facility"),  # demo firms are read-only
    ]


def test_looking_at_someone_elses_firm_is_logged(session, anonymous):
    owner, snoop = create_user(session, unique("owner"), PASSWORD), create_user(session, unique("snoop"), PASSWORD)
    r = anonymous.post("/firms", headers=bearer(owner), json={"name": f"Firm {uuid.uuid4().hex[:6]}", "state": "NY",
                                                              "commitment_amount": "100000"})
    firm = r.json()["id"]
    assert anonymous.get(f"/firms/{firm}", headers=bearer(snoop)).status_code == 404
    assert log_for(snoop.email) == [("read", "denied", firm, f"GET /firms/{firm}")]


def test_sign_ins_are_logged_without_passwords(session, anonymous):
    user = create_user(session, unique("signer"), PASSWORD)
    anonymous.post("/auth/login", json={"email": user.email, "password": "wrong-password-here"})
    anonymous.post("/auth/login", json={"email": user.email, "password": PASSWORD})
    entries = log_for(user.email)
    assert [(a, o) for a, o, _, _ in entries] == [("sign-in", "failed"), ("sign-in", "allowed")]
    assert not any(PASSWORD in d or "wrong-password" in d for *_, d in entries)


def test_lockout_says_what_it_is(session, anonymous):
    user = create_user(session, unique("locked"), PASSWORD)
    for _ in range(5):
        anonymous.post("/auth/login", json={"email": user.email, "password": "wrong-password-here"})
    r = anonymous.post("/auth/login", json={"email": user.email, "password": PASSWORD})
    assert r.status_code == 429
    assert r.json()["detail"] == ("Sign-in is paused for this email for about 15 minutes after 5 failed attempts. "
                                  "Until then even the right password is refused.")
    assert log_for(user.email)[-1][:2] == ("sign-in", "paused")


def test_audit_endpoint_is_admin_only(session, anonymous, client):
    analyst = create_user(session, unique("analyst"), PASSWORD)
    anonymous.get(f"/firms/{demo(session)}", headers=bearer(analyst))
    assert anonymous.get("/audit", headers=bearer(analyst)).status_code == 403
    rows = client.get("/audit", params={"user": analyst.email}).json()
    assert [(r["action"], r["outcome"]) for r in rows] == [("read", "allowed")]
    assert client.get("/audit", params={"limit": 0}).status_code == 422


def test_purge_removes_everything_for_the_firm(session, anonymous):
    user = create_user(session, unique("purged"), PASSWORD)
    firm = anonymous.post("/firms", headers=bearer(user), json={"name": f"Purge {uuid.uuid4().hex[:6]}", "state": "NY",
                                                                "commitment_amount": "100000"}).json()["id"]
    for _ in range(2):
        assert anonymous.post(f"/firms/{firm}/cases", headers=bearer(user), json=CASE).status_code == 201
    facility = session.scalar(select(Facility.id).where(Facility.firm_id == firm))
    found = firm_purge.purge_firm(session, firm)
    assert (found.cases, found.facilities) == (2, 1)
    assert session.get(Firm, firm) is None
    assert session.scalars(select(Case).where(Case.firm_id == firm)).all() == []
    assert session.scalars(select(AdvanceRate).where(AdvanceRate.facility_id == facility)).all() == []
    assert session.scalars(select(ConcentrationLimit).where(ConcentrationLimit.facility_id == facility)).all() == []


def test_purge_refuses_demo_and_missing_firms(session):
    with pytest.raises(firm_purge.PurgeError, match="demo firm"):
        firm_purge.purge_firm(session, demo(session))
    with pytest.raises(firm_purge.PurgeError, match="No firm"):
        firm_purge.purge_firm(session, 99_999_999)


def test_purge_command(capsys):
    """Through main(), on a firm committed for this test (the purge removes it again)."""
    with SessionLocal() as db:
        owner = create_user(db, unique("cli-owner"), PASSWORD)
        firm = Firm(name=f"CLI Purge {uuid.uuid4().hex[:6]}", state="NY", owner_id=owner.id)
        db.add(firm)
        db.flush()
        db.add(Case(firm_id=firm.id, case_type="pi", stage="filed", filed_date=date(2025, 1, 1),
                    projected_fee=Decimal("1000"), jurisdiction="NY"))
        db.commit()
        firm_id = firm.id
    assert firm_purge.main([str(firm_id)]) == 0  # a dry run first
    assert "Would delete" in capsys.readouterr().out
    with SessionLocal() as db:
        assert db.get(Firm, firm_id) is not None
    assert firm_purge.main([str(firm_id), "--yes"]) == 0
    assert "Deleted" in capsys.readouterr().out
    with SessionLocal() as db:
        assert db.get(Firm, firm_id) is None
        assert [(e.action, e.outcome) for e in audit.entries(db, firm_id=firm_id)][0] == ("purge", "done")
    with SessionLocal() as db:
        alpha = db.scalar(select(Firm.id).where(Firm.name == "Demo Firm Alpha"))
    assert firm_purge.main([str(alpha), "--yes"]) == 1  # refused, even with --yes
    assert "demo firm" in capsys.readouterr().err
