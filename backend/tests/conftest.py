from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app


@pytest.fixture
def client():
    settings = get_settings()
    if settings.postgres_db != "taskflow_test":
        pytest.fail("Integration tests require a dedicated PostgreSQL database named taskflow_test.")
    with TestClient(app, base_url=settings.app_origin) as client:
        yield client


@pytest.fixture
def csrf(client):
    return {"Origin": str(client.base_url).rstrip("/"), "X-Requested-With": "XMLHttpRequest"}


@pytest.fixture
def credentials():
    return {"email": f"user-{uuid4()}@example.com", "password": "stage-two-test-password"}


@pytest.fixture
def signed_in(client, csrf, credentials):
    registration = client.post("/api/v1/auth/register", json=credentials, headers=csrf)
    assert registration.status_code == 201
    login = client.post("/api/v1/auth/login", json=credentials, headers=csrf)
    assert login.status_code == 200
    return login.json()
