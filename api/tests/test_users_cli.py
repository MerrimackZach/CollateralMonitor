"""Managing accounts (app/users.py)."""
import pytest
from sqlalchemy import select

from app import security, users
from app.models import User

PASSWORD = "a-good-long-password"


def test_create_and_rules(session):
    u = users.create_user(session, "  New.Person@Example.com ", PASSWORD)
    assert (u.email, u.role, u.active) == ("new.person@example.com", "analyst", True)
    assert security.verify_password(PASSWORD, u.password_hash) and PASSWORD not in u.password_hash
    for email, password, role, message in (("new.person@example.com", PASSWORD, "analyst", "already has"),
                                           ("not-an-email", PASSWORD, "analyst", "email"),
                                           ("x@y.test", "short", "analyst", "at least 12"),
                                           ("x@y.test", PASSWORD, "owner", "Role must be")):
        with pytest.raises(users.UserError, match=message):
            users.create_user(session, email, password, role)


def test_disable_enable_and_new_password(session):
    u = users.create_user(session, "p@q.test", PASSWORD)
    old = u.password_hash
    assert users.set_active(session, "P@Q.test", False).active is False
    assert users.set_active(session, "p@q.test", True).active is True
    assert users.set_password(session, "p@q.test", "another-long-password").password_hash != old
    with pytest.raises(users.UserError, match="No account"):
        users.set_active(session, "ghost@q.test", False)
    with pytest.raises(users.UserError, match="at least 12"):
        users.set_password(session, "p@q.test", "short")


def test_listing_shows_no_passwords(session):
    users.create_user(session, "list@q.test", PASSWORD, "admin")
    rows = users.listing(session)
    line = next(r for r in rows if r.startswith("list@q.test"))
    assert "admin" in line and "active" in line and "0 firm(s)" in line
    assert not any("scrypt" in r for r in rows)


def test_password_is_asked_twice():
    answers = iter([PASSWORD, PASSWORD])
    assert users.ask_password(lambda _: next(answers)) == PASSWORD
    answers = iter([PASSWORD, "something-else-entirely"])
    with pytest.raises(users.UserError, match="don't match"):
        users.ask_password(lambda _: next(answers))


def test_command_line(capsys):
    """Through main(), as python -m app.users runs it (this commits a user to the test database)."""
    answers = iter([PASSWORD, PASSWORD])
    assert users.main(["create", "cli@q.test"], prompt=lambda _: next(answers)) == 0
    assert "Created cli@q.test (analyst)" in capsys.readouterr().out
    assert users.main(["list"]) == 0
    assert "cli@q.test" in capsys.readouterr().out
    asked = []
    assert users.main(["create", "cli@q.test"], prompt=asked.append) == 1  # already there
    assert "already has an account" in capsys.readouterr().err and asked == []  # refused before any password
    assert users.main(["create", "YOUR-EMAIL"], prompt=asked.append) == 1
    assert "doesn't look like an email" in capsys.readouterr().err and asked == []
    assert users.main(["disable", "cli@q.test"]) == 0
    from app.database import SessionLocal
    with SessionLocal() as db:
        assert db.scalar(select(User.active).where(User.email == "cli@q.test")) is False
