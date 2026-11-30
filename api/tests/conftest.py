"""Shared test setup: each test runs inside a transaction that is rolled back."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database import engine
from app.deps import get_session
from app.main import app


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