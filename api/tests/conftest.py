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

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database import engine  # noqa: E402
from app.deps import get_session  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402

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
    yield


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
def client(session):
    def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
