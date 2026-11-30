"""Shared test setup: each API test runs inside a transaction that is rolled back."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database import engine
from app.deps import get_session
from app.main import app


@pytest.fixture
def client():
    connection = engine.connect()
    outer = connection.begin()  # everything below happens inside this transaction
    session = Session(bind=connection, join_transaction_mode="create_savepoint")

    def override_get_session():
        yield session

    app.dependency_overrides[get_session] = override_get_session
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        session.close()
        outer.rollback()  # undo every change the test made
        connection.close()