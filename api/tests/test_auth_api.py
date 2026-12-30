"""Sign-in and per-firm isolation through the API (app/auth.py, docs/security_plan.md step 2)."""
import os
import re
from pathlib import Path

import pytest
from sqlalchemy import select

from app import security
from app.main import app
from app.models import Case, Firm
from app.users import create_user

OPEN = {"/health", "/auth/login"}
PASSWORD = "a-good-long-password"
CASE = {"case_type": "pi", "stage": "filed", "filed_date": "2025-01-01", "projected_fee": "50000", "jurisdiction": "NY"}


def bearer(user):
    """A genuine token for this user, as POST /auth/login would give."""
    token, _ = security.make_token(user.id, user.password_hash, os.environ["AUTH_SECRET"])
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def alice(session):
    return create_user(session, "alice@firm-a.test", PASSWORD)


@pytest.fixture
def bob(session):
    return create_user(session, "bob@firm-b.test", PASSWORD)


def demo_id(session, name="Demo Firm Alpha"):
    return session.scalar(select(Firm.id).where(Firm.name == name))


def new_firm(anonymous, user, name):
    r = anonymous.post("/firms", headers=bearer(user), json={"name": name, "state": "NY", "commitment_amount": "1000000",
                                                              "outstanding_balance": "100000"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_every_endpoint_needs_a_sign_in(anonymous):
    """Walk every endpoint the API publishes (its OpenAPI schema, the list /docs shows): all but the open ones
    answer 401 without a token. The schema lists routers' endpoints however FastAPI stores them internally."""
    checked = 0
    for route_path, operations in app.openapi()["paths"].items():
        if route_path in OPEN:
            continue
        path = re.sub(r"\{[^}]+\}", "1", route_path)
        for method in operations:
            r = anonymous.request(method.upper(), path, json={})
            assert r.status_code == 401, f"{method.upper()} {route_path} answered {r.status_code}"
            checked += 1
    # The walk must cover every endpoint written in the code: count the @router.get / @app.post ... decorators
    written = sum(len(re.findall(r"^@(?:router|app)\.(?:get|post|patch|put|delete)\(", f.read_text(), re.M))
                  for f in (Path(__file__).resolve().parents[1] / "app").glob("*.py"))
    assert checked == written - len(OPEN), f"walked {checked} of {written - len(OPEN)} protected endpoints"
    assert anonymous.get("/health").status_code == 200
    assert anonymous.get("/docs").status_code == 200  # the API's description is public; the data isn't


def test_sign_in(anonymous, alice):
    r = anonymous.post("/auth/login", json={"email": " Alice@Firm-A.test ", "password": PASSWORD})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"] == {"id": alice.id, "email": "alice@firm-a.test", "role": "analyst"}
    me = anonymous.get("/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.json()["email"] == "alice@firm-a.test"


def test_wrong_password_and_unknown_email_look_the_same(anonymous, alice):
    wrong = anonymous.post("/auth/login", json={"email": alice.email, "password": "not-the-password"})
    unknown = anonymous.post("/auth/login", json={"email": "nobody@x.test", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Wrong email or password"}


def test_too_many_failures_wait(anonymous, alice):
    for _ in range(5):
        anonymous.post("/auth/login", json={"email": alice.email, "password": "wrong-password"})
    r = anonymous.post("/auth/login", json={"email": alice.email, "password": PASSWORD})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0  # even the right password waits


def test_disabled_and_changed_passwords_end_sign_ins(session, anonymous, alice):
    headers = bearer(alice)
    assert anonymous.get("/firms", headers=headers).status_code == 200
    alice.password_hash = security.hash_password("a-brand-new-password")
    session.flush()
    assert anonymous.get("/firms", headers=headers).status_code == 401  # the old token is cancelled
    alice.active = False
    session.flush()
    assert anonymous.get("/firms", headers=bearer(alice)).status_code == 401
    r = anonymous.post("/auth/login", json={"email": alice.email, "password": "a-brand-new-password"})
    assert r.status_code == 401


def test_expired_and_forged_tokens(anonymous, alice):
    old, _ = security.make_token(alice.id, alice.password_hash, os.environ["AUTH_SECRET"], hours=-1)  # the real key
    forged, _ = security.make_token(alice.id, alice.password_hash, "someone-elses-key")
    for token in (old, forged, "garbage"):
        assert anonymous.get("/firms", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_each_user_sees_their_own_firms_and_the_demos(session, anonymous, alice, bob, admin):
    a = new_firm(anonymous, alice, "Alice Test Firm")
    names = lambda user: {f["name"] for f in anonymous.get("/firms", headers=bearer(user)).json()}  # noqa: E731
    demos = set(session.scalars(select(Firm.name).where(Firm.owner_id.is_(None))))
    assert names(alice) == demos | {"Alice Test Firm"}
    assert names(bob) == demos  # Alice's firm is invisible to Bob
    assert "Alice Test Firm" in names(admin)
    flags = {f["name"]: f["demo"] for f in anonymous.get("/firms", headers=bearer(alice)).json()}
    assert flags["Alice Test Firm"] is False and flags["Demo Firm Alpha"] is True
    assert session.get(Firm, a).owner_id == alice.id


def test_another_users_firm_is_not_found(session, anonymous, alice, bob):
    a = new_firm(anonymous, alice, "Alice Private Firm")
    for path in (f"/firms/{a}", f"/firms/{a}/valuation", f"/firms/{a}/cases", f"/firms/{a}/concentration",
                 f"/public/mdl-tracker?firm_id={a}"):
        assert anonymous.get(path, headers=bearer(bob)).status_code == 404, path
        assert anonymous.get(path, headers=bearer(alice)).status_code == 200, path
    r = anonymous.patch(f"/firms/{a}/facility", headers=bearer(bob), json={"outstanding_balance": "1"})
    assert r.status_code == 404  # the same answer as a firm that doesn't exist
    assert anonymous.get("/firms/99999999", headers=bearer(bob)).json() == {"detail": "Firm 99999999 not found"}


def test_demo_firms_are_read_only_for_analysts(session, anonymous, alice, admin):
    alpha = demo_id(session)
    assert anonymous.get(f"/firms/{alpha}/valuation", headers=bearer(alice)).status_code == 200
    r = anonymous.patch(f"/firms/{alpha}/facility", headers=bearer(alice), json={"outstanding_balance": "1"})
    assert r.status_code == 403 and "read-only" in r.json()["detail"]
    case = session.scalar(select(Case.id).where(Case.firm_id == alpha))
    assert anonymous.delete(f"/firms/{alpha}/cases/{case}", headers=bearer(alice)).status_code == 403
    assert anonymous.delete(f"/firms/{alpha}", headers=bearer(alice)).status_code == 403
    screen = {"case_type": "pi", "stage": "filed", "filed_date": "2025-01-01", "projected_fee": "100000",
              "jurisdiction": "NY"}
    assert anonymous.post(f"/firms/{alpha}/screen", headers=bearer(alice), json=screen).status_code == 200  # saves nothing
    ok = anonymous.patch(f"/firms/{alpha}/facility", headers=bearer(admin), json={"outstanding_balance": "1074000"})
    assert ok.status_code == 200  # an admin may change a demo firm


def test_analysts_can_change_their_own_firm(anonymous, alice):
    a = new_firm(anonymous, alice, "Alice Editable Firm")
    created = anonymous.post(f"/firms/{a}/cases", headers=bearer(alice), json=CASE)
    assert created.status_code == 201, created.text
    assert anonymous.delete(f"/firms/{a}/cases/{created.json()['id']}", headers=bearer(alice)).status_code == 204
    assert anonymous.delete(f"/firms/{a}", headers=bearer(alice)).status_code == 204


def test_admin_only_actions(anonymous, alice):
    for path in ("/assumptions/1/approve", "/assumptions/1/reject"):
        r = anonymous.post(path, headers=bearer(alice), json={"decided_by": "Alice", "reason": "x"})
        assert r.status_code == 403, path
    assert anonymous.post("/public/pipeline/refresh", headers=bearer(alice)).status_code == 403


def test_cross_firm_pages_leave_other_users_out(session, anonymous, alice, bob):
    from app.auth import visible_firm_names
    from app.public_data_pdf import gather_firms

    firm = new_firm(anonymous, alice, "Alice Hidden Firm")
    assert anonymous.post(f"/firms/{firm}/cases", headers=bearer(alice), json=CASE).status_code == 201
    page = anonymous.get("/public-data", headers=bearer(bob))
    assert page.status_code == 200 and "Alice Hidden Firm" not in page.text
    assert anonymous.get("/public-data", headers=bearer(alice)).status_code == 200
    assert "Alice Hidden Firm" not in {f.name for f in gather_firms(session, visible_firm_names(session, bob))}
    assert "Alice Hidden Firm" in {f.name for f in gather_firms(session, visible_firm_names(session, alice))}
    demos = len(session.scalars(select(Firm.id).where(Firm.owner_id.is_(None))).all())

    def firm_count(user):
        sources = anonymous.get("/public/pipeline", headers=bearer(user)).json()["sources"]
        return next(s["detail"] for s in sources if s["id"] == "demo")

    assert firm_count(bob) == f"{demos} firms"  # Alice's firm isn't counted for Bob
    assert firm_count(alice) == f"{demos + 1} firms"


def test_the_admin_fixture_is_an_admin(admin):
    assert admin.email == "admin@tests.local" and admin.role == "admin"


def test_review_and_model_study_cover_only_visible_firms(session, anonymous, alice):
    """The assumption review and the model study list firms; an analyst's list stops at what they may see."""
    from test_proposal_review import shifted

    from app import assumptions
    from app.auth import visible_firm_names
    from app.model_study_pdf import gather_demo_ranges
    from app.models import AssumptionVersion

    firm = new_firm(anonymous, alice, "Alice Review Firm")
    assert anonymous.post(f"/firms/{firm}/cases", headers=bearer(alice), json=CASE).status_code == 201
    for v in session.scalars(select(AssumptionVersion).where(AssumptionVersion.status == "proposed")):
        v.status = "rejected"  # set aside any proposal already there (rolled back)
    version = assumptions.propose(session, shifted("-0.05"))
    for user, expected in ((alice, True), (create_user(session, "carol@firm-c.test", PASSWORD), False)):
        review = anonymous.get(f"/assumptions/{version.id}/review", headers=bearer(user))
        assert review.status_code == 200, review.text
        assert ("Alice Review Firm" in {f["name"] for f in review.json()["firms"]}) is expected
    demo, _ = gather_demo_ranges(session, names=["Demo Firm Alpha"])
    assert [d.name for d in demo] == ["Demo Firm Alpha"]
    assert "Alice Review Firm" not in visible_firm_names(session, create_user(session, "dan@x.test", PASSWORD))
