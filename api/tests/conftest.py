"""Shared test setup.

The tests use their own database, never the one the app and dashboard use. The test database is
named after the app's with "_test" added (monitor -> monitor_test), on the same Postgres server.
Each test run drops it, recreates it, runs every migration and seeds the demo firms, so the tests
always start from a known state with version 1 of the assumptions in force, whatever has been
approved or added in the app's own database. Set TEST_DATABASE_URL to use a different one.
The password comes from the repo's .env file (docs/security_plan.md).

Each test then runs inside a transaction that is rolled back.
"""
import os
from pathlib import Path

from sqlalchemy.engine import make_url

from app.settings import database_url, load_env_file

# This must run before anything imports app.database, which connects as soon as it is imported.
load_env_file()  # the repo's .env (docs/security_plan.md); CI sets DATABASE_URL instead
_APP_URL = make_url(database_url())
_TEST_URL = make_url(os.getenv("TEST_DATABASE_URL") or _APP_URL.set(database=f"{_APP_URL.database}_test"))
if _TEST_URL.database == _APP_URL.database:
    raise RuntimeError("The test database must not be the app's database: the tests drop and rebuild it.")
os.environ["DATABASE_URL"] = _TEST_URL.render_as_string(hide_password=False)
# Maturity makes value depend on the date, so the tests fix it (app/services.py, as_of).
os.environ.setdefault("MONITOR_AS_OF", "2026-12-27")
# Sign-in tokens need a signing key; this one is for tests only (the app's own lives in .env).
os.environ.setdefault("AUTH_SECRET", "test-only-signing-key-never-used-for-real")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import security  # noqa: E402
from app.auth import limiter  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.deps import get_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.seed import seed  # noqa: E402
from app.users import create_user  # noqa: E402

ADMIN_EMAIL = "admin@tests.local"  # every test client signs in as this admin unless it says otherwise

API = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """Drop and rebuild the test database once per run: migrations, then the demo firms."""
    server = create_engine(_TEST_URL.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as conn:  # CREATE DATABASE can't run inside a transaction
        conn.execute(text(f'DROP DATABASE IF EXISTS "{_TEST_URL.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{_TEST_URL.database}"'))
    server.dispose()
    migrations = Config()  # no settings file, so alembic leaves the tests' logging alone
    migrations.set_main_option("script_location", str(API / "migrations"))
    command.upgrade(migrations, "head")
    seed()
    with SessionLocal() as db:
        create_user(db, ADMIN_EMAIL, "admin-password-for-tests", role="admin")
        db.commit()
    yield


def token_for(user: User) -> str:
    """A genuine signed token for this user, as POST /auth/login would give."""
    return security.make_token(user.id, user.password_hash, os.environ["AUTH_SECRET"])[0]


@pytest.fixture
def admin(session) -> User:
    return session.query(User).filter_by(email=ADMIN_EMAIL).one()


@pytest.fixture
def session():
    connection = engine.connect()
    outer = connection.begin()  # everything a test does happens inside this
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield db
    finally:
        db.close()
        outer.rollback()  # undo every change the test made
        connection.close()


@pytest.fixture
def use_test_session(session):
    """Point the app at the test's rolled-back session for as long as the test runs."""
    def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    limiter.failures.clear()  # each test starts with no failed sign-ins on record
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def anonymous(use_test_session):
    """A client that hasn't signed in."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client(use_test_session, admin):
    """Signed in as the tests' admin, with a real token: every request goes through the sign-in check."""
    with TestClient(app, headers={"Authorization": f"Bearer {token_for(admin)}"}) as test_client:
        yield test_client
