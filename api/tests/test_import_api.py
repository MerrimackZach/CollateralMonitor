"""POST /firms/{id}/import and GET /import/template.csv (database, docs/case_import.md)."""
import os
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app import audit, security
from app.case_import import TEMPLATE
from app.database import SessionLocal
from app.models import Case, Firm
from app.users import create_user

PASSWORD = "a-good-long-password"
HEAD = "case_type,stage,filed_date,projected_fee,jurisdiction,reference"


def bearer(user):
    return {"Authorization": f"Bearer {security.make_token(user.id, user.password_hash, os.environ['AUTH_SECRET'])[0]}"}


def own_firm(client, name="Import Test Firm"):
    r = client.post("/firms", json={"name": name, "state": "NY", "commitment_amount": "1000000",
                                    "outstanding_balance": "100000"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def cases_of(session, firm):
    return session.scalars(select(Case).where(Case.firm_id == firm).order_by(Case.id)).all()


def test_template_download(client):
    r = client.get("/import/template.csv")
    assert r.status_code == 200 and r.text == TEMPLATE
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="case-import-template.csv"'


def test_checking_saves_nothing(session, client):
    firm = own_firm(client)
    body = client.post(f"/firms/{firm}/import", json={"csv": TEMPLATE}).json()
    assert body["ok"] and not body["saved"] and body["cases"] == 3 and body["imported"] == 0
    assert body["preview"][0]["reference"] == "C-0001" and body["preview"][0]["projected_fee"] == "150000.00"
    assert body["columns"]["case_type"] == "case_type"
    assert cases_of(session, firm) == []


def test_saving_the_template(session, client, admin):
    firm = own_firm(client)
    body = client.post(f"/firms/{firm}/import", json={"csv": TEMPLATE, "save": True}).json()
    assert body["saved"] and body["imported"] == 3
    saved = cases_of(session, firm)
    assert [(c.reference, c.case_type, c.stage) for c in saved] == [
        ("C-0001", "pi", "discovery"), ("C-0002", "mass_tort", "filed"), ("C-0003", "class_action", "settlement_talks")]
    assert saved[0].stage_date == date(2025, 1, 10) and saved[1].mdl_docket == "2738"
    assert saved[1].fee_share == Decimal("0.6667") and saved[2].fee_share == Decimal("0.4000")
    listed = client.get(f"/firms/{firm}/cases").json()
    assert listed[0]["reference"] == "C-0001" and listed[0]["stage_date"] == "2025-01-10"
    assert Decimal(client.get(f"/firms/{firm}/valuation").json()["total_present_value"]) > 0  # they count at once
    with SessionLocal() as db:
        entry = next(e for e in audit.entries(db, firm_id=firm, email=admin.email) if e.action == "import")
    assert (entry.action, entry.outcome, entry.detail) == ("import", "done", "3 cases, 0 warnings")


def test_errors_mean_nothing_is_saved(session, client):
    firm = own_firm(client)
    text = f"{HEAD}\npi,filed,2024-01-01,1000,NY,OK-1\npi,filed,2024-01-01,abc,NY,OK-2\n"
    body = client.post(f"/firms/{firm}/import", json={"csv": text, "save": True}).json()
    assert not body["ok"] and not body["saved"] and body["imported"] == 0
    assert body["errors"] == [{"line": 3, "column": "projected_fee", "message": "Use a number like 150000 or $150,000"}]
    assert cases_of(session, firm) == []  # the good row isn't saved either: every row or none


def test_identifying_columns_never_get_in(session, client):
    firm = own_firm(client)
    text = f"{HEAD},Client Name\npi,filed,2024-01-01,1000,NY,X-1,Jane Roe\n"
    body = client.post(f"/firms/{firm}/import", json={"csv": text, "save": True}).json()
    assert not body["saved"] and "client names" in body["errors"][0]["message"]
    assert "Jane Roe" not in str(body)
    assert cases_of(session, firm) == []


def test_references_already_in_the_firm(session, client):
    firm = own_firm(client)
    client.post(f"/firms/{firm}/import", json={"csv": TEMPLATE, "save": True})
    again = client.post(f"/firms/{firm}/import", json={"csv": TEMPLATE, "save": True}).json()
    assert not again["saved"] and len(again["errors"]) == 3
    assert again["errors"][0]["message"] == "The firm already has a case C-0001"
    other = own_firm(client, "Another Import Firm")
    assert client.post(f"/firms/{other}/import", json={"csv": TEMPLATE, "save": True}).json()["saved"]  # per firm


def test_the_firms_own_stage_names(session, client):
    firm = own_firm(client)
    text = f"{HEAD}\npi,Phase 2,2024-01-01,1000,NY,P-1\n"
    body = client.post(f"/firms/{firm}/import", json={"csv": text, "save": True,
                                                       "stage_names": {"Phase 2": "discovery"}}).json()
    assert body["saved"] and cases_of(session, firm)[0].stage == "discovery"


def test_who_may_import_where(session, anonymous):
    alice, bob = create_user(session, "alice@import.test", PASSWORD), create_user(session, "bob@import.test", PASSWORD)
    mine = anonymous.post("/firms", headers=bearer(alice), json={"name": "Alice Import Firm", "state": "NY",
                                                                 "commitment_amount": "100000"}).json()["id"]
    alpha = session.scalar(select(Firm.id).where(Firm.name == "Demo Firm Alpha"))
    assert anonymous.post(f"/firms/{alpha}/import", headers=bearer(alice), json={"csv": TEMPLATE}).status_code == 403
    assert anonymous.post(f"/firms/{mine}/import", headers=bearer(bob), json={"csv": TEMPLATE}).status_code == 404
    r = anonymous.post(f"/firms/{mine}/import", headers=bearer(alice), json={"csv": TEMPLATE, "save": True})
    assert r.status_code == 200 and r.json()["imported"] == 3


def test_too_large(client):
    firm = own_firm(client)
    assert client.post(f"/firms/{firm}/import", json={"csv": "x" * 2_000_002}).status_code == 422
