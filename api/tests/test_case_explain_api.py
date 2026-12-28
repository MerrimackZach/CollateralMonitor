"""GET /firms/{id}/cases/{case_id}/explain (database), and the case ids on the case tables."""
from decimal import Decimal

from sqlalchemy import select
from test_api import new_case, new_firm

from app.models import Case, Firm


def firm(session, name):
    return session.scalar(select(Firm.id).where(Firm.name == name))


def test_case_tables_carry_their_ids(session, client):
    alpha = firm(session, "Demo Firm Alpha")
    ids = set(session.scalars(select(Case.id).where(Case.firm_id == alpha)))
    top = client.get(f"/firms/{alpha}/concentration").json()["top_cases"]
    oldest = client.get(f"/firms/{alpha}/aging").json()["oldest_cases"]
    assert {c["case_id"] for c in top} <= ids and {c["case_id"] for c in oldest} <= ids
    for row in top[:3]:  # the id really is that case: same fee
        case = session.get(Case, row["case_id"])
        assert case.projected_fee == Decimal(row["projected_fee"]) and case.case_type == row["case_type"]


def test_alpha_largest_case_pinned(session, client):
    """Worked out with the engine outside the database (version 1, as of 2026-12-27)."""
    alpha = firm(session, "Demo Firm Alpha")
    top = client.get(f"/firms/{alpha}/concentration").json()["top_cases"][0]
    body = client.get(f"/firms/{alpha}/cases/{top['case_id']}/explain").json()
    assert body["rank"] == 1 and body["present_value"] == "519196.02" == top["present_value"]
    assert [s["key"] for s in body["steps"]] == ["projected_fee", "fee_share", "recovery", "timing", "maturity"]
    assert body["with_case"]["borrowing_base"] == "1004482.65"
    assert body["without_case"]["borrowing_base"] == "949886.28"
    assert body["with_case"]["breach_probability"] == 0.1972
    assert body["without_case"]["breach_probability"] == 0.282
    assert round(body["breach_rise_if_lost"], 4) == 0.0848


def test_case_of_another_firm_is_404(session, client):
    alpha, bravo = firm(session, "Demo Firm Alpha"), firm(session, "Demo Firm Bravo")
    bravo_case = session.scalar(select(Case.id).where(Case.firm_id == bravo))
    assert client.get(f"/firms/{alpha}/cases/{bravo_case}/explain").status_code == 404
    assert client.get(f"/firms/{alpha}/cases/100000000/explain").status_code == 404


def test_a_new_firm_with_one_case(client):
    """One case is the whole firm: rank 1, 100% of its value, and losing it leaves the loan with nothing."""
    fid = new_firm(client)
    cid = new_case(client, fid)
    body = client.get(f"/firms/{fid}/cases/{cid}/explain").json()
    assert body["rank"] == 1 and body["share_of_firm"] == 1.0
    assert Decimal(body["without_case"]["present_value"]) == 0
    assert body["without_case"]["breach_probability"] == 1.0  # $500,000 lent against nothing
