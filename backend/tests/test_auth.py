from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from argon2 import PasswordHasher
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.security import SESSION_COOKIE
from app.database import SessionLocal
from app.main import app
from app.models import User

AUTH = "/api/v1/auth"
ACCOUNT = "/api/v1/account/api-token"


def test_registration_normalizes_email_and_stores_only_argon2id(client, csrf, credentials):
    email = credentials["email"]
    response = client.post(
        f"{AUTH}/register", headers=csrf, json=credentials | {"email": f"  {email.upper()}  "}
    )
    assert response.status_code == 201
    user = response.json()
    assert user == {"id": user["id"], "email": email}
    assert "set-cookie" not in response.headers
    assert response.headers["cache-control"] == "no-store"

    async def saved_user():
        async with SessionLocal() as session:
            return await session.get(User, UUID(user["id"]))

    stored = client.portal.call(saved_user)
    assert stored.email == email
    assert stored.password_hash.startswith("$argon2id$")
    assert PasswordHasher().verify(stored.password_hash, credentials["password"])
    assert "password" not in response.text

    duplicate = client.post(f"{AUTH}/register", headers=csrf, json=credentials)
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "email_already_registered"


@pytest.mark.parametrize(
    "changes",
    [
        {"email": "invalid"},
        {"password": ""},
        {"password": "  "},
        {"password": 12345},
        {"password": "x" * 1025},
        {"password_hash": "forbidden-extra-value"},
    ],
)
def test_validation_does_not_echo_inputs(client, csrf, credentials, changes):
    response = client.post(f"{AUTH}/register", headers=csrf, json=credentials | changes)
    assert response.status_code == 422
    assert response.json() == {"code": "validation_error", "message": "Request fields are invalid."}


def test_only_json_credentials_are_accepted(client, csrf, credentials):
    response = client.post(f"{AUTH}/register", headers=csrf, data=credentials)
    assert response.status_code == 400
    assert response.json()["code"] == "expected_json"
    malformed = client.post(
        f"{AUTH}/login",
        headers=csrf | {"Content-Type": "application/json"},
        content='{"password":"should-never-appear",',
    )
    assert malformed.status_code == 422
    assert "should-never-appear" not in malformed.text


def test_login_me_and_logout(client, csrf, credentials):
    registration = client.post(f"{AUTH}/register", headers=csrf, json=credentials)
    assert registration.status_code == 201
    wrong = client.post(f"{AUTH}/login", headers=csrf, json=credentials | {"password": "wrong"})
    missing = client.post(
        f"{AUTH}/login", headers=csrf, json=credentials | {"email": "missing@example.com"}
    )
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json()
    assert "set-cookie" not in wrong.headers

    login = client.post(
        f"{AUTH}/login",
        headers=csrf,
        json=credentials | {"email": f"  {credentials['email'].upper()}  "},
    )
    assert login.status_code == 200
    assert login.json() == registration.json()
    cookie = login.headers["set-cookie"].lower()
    for attribute in ("httponly", "path=/", "samesite=lax", "max-age=7200"):
        assert attribute in cookie
    assert "domain=" not in cookie
    assert "; secure" not in cookie
    token = client.cookies[SESSION_COOKIE]
    claims = jwt.decode(
        token, get_settings().jwt_secret.get_secret_value(), algorithms=["HS256"]
    )
    assert claims["sub"] == login.json()["id"]
    assert claims["exp"] - claims["iat"] == 7200
    assert token not in login.text
    assert client.get(f"{AUTH}/me").json() == login.json()

    logout = client.post(f"{AUTH}/logout", headers=csrf)
    assert logout.status_code == 204 and not logout.content
    assert "max-age=0" in logout.headers["set-cookie"].lower()
    assert SESSION_COOKIE not in client.cookies
    assert client.get(f"{AUTH}/me").status_code == 401


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", f"{AUTH}/me"), ("POST", f"{AUTH}/logout"),
        ("GET", ACCOUNT), ("POST", ACCOUNT),
        ("POST", f"{ACCOUNT}/rotate"), ("DELETE", ACCOUNT),
    ],
)
def test_protected_routes_require_authentication(client, csrf, method, path):
    assert client.request(method, path, headers=csrf).status_code == 401


def test_invalid_expired_and_missing_user_session(client, signed_in):
    valid = client.cookies.pop(SESSION_COOKIE)
    signing_input, signature = valid.rsplit(".", 1)
    altered = ("A" if signature[0] != "A" else "B") + signature[1:]
    now = datetime.now(UTC)
    cases = [
        "not-a-jwt",
        f"{signing_input}.{altered}",
        jwt.encode(
            {"sub": signed_in["id"], "iat": now - timedelta(hours=3),
             "exp": now - timedelta(seconds=1), "jti": str(uuid4())},
            get_settings().jwt_secret.get_secret_value(),
            algorithm="HS256",
        ),
        jwt.encode(
            {"sub": str(uuid4()), "iat": now, "exp": now + timedelta(hours=2), "jti": str(uuid4())},
            get_settings().jwt_secret.get_secret_value(),
            algorithm="HS256",
        ),
    ]
    for value in cases:
        response = client.get(f"{AUTH}/me", headers={"Cookie": f"{SESSION_COOKIE}={value}"})
        assert response.status_code == 401
        assert value not in response.text
    assert client.get(f"{AUTH}/me", headers={"Authorization": f"Bearer {valid}"}).status_code == 401


@pytest.mark.parametrize(
    "omitted_or_wrong",
    [
        {"Origin": None},
        {"Origin": "null"},
        {"Origin": "https://wrong.example"},
        {"X-Requested-With": None},
        {"X-Requested-With": "wrong"},
    ],
)
def test_csrf_applies_to_every_browser_mutation(client, csrf, credentials, signed_in, omitted_or_wrong):
    headers = {key: value for key, value in (csrf | omitted_or_wrong).items() if value is not None}
    for path in (f"{AUTH}/register", f"{AUTH}/login"):
        response = client.post(path, headers=headers, json=credentials)
        assert response.status_code == 403 and response.json()["code"] == "csrf_failed"
    for method, path in (
        ("POST", f"{AUTH}/logout"), ("POST", ACCOUNT),
        ("POST", f"{ACCOUNT}/rotate"), ("DELETE", ACCOUNT),
    ):
        response = client.request(method, path, headers=headers)
        assert response.status_code == 403 and response.json()["code"] == "csrf_failed"
    assert client.get(f"{AUTH}/me").json() == signed_in
    assert client.get(ACCOUNT).json() == {"active": False, "created_at": None}


def test_production_requires_https_and_explicit_strong_secret(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError):
        Settings(app_environment="production", app_origin="https://taskflow.example")
    with pytest.raises(ValidationError):
        Settings(app_environment="production", app_origin="http://taskflow.example", jwt_secret="x" * 48)
    with pytest.raises(ValidationError):
        Settings(app_environment="development", app_origin="http://taskflow.example")
    with pytest.raises(ValidationError):
        Settings(app_environment="production", app_origin="https://taskflow.example", jwt_secret="short")


def test_production_sets_and_clears_secure_cookie(client, csrf, credentials):
    assert client.post(f"{AUTH}/register", headers=csrf, json=credentials).status_code == 201
    settings = Settings(app_environment="production", app_origin="https://taskflow.example", jwt_secret="x" * 48)
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        headers = csrf | {"Origin": settings.app_origin}
        login = client.post(f"{settings.app_origin}{AUTH}/login", headers=headers, json=credentials)
        assert login.status_code == 200
        logout = client.post(f"{settings.app_origin}{AUTH}/logout", headers=headers)
        assert logout.status_code == 204
        for response in (login, logout):
            cookie = response.headers["set-cookie"].lower()
            assert all(item in cookie for item in ("secure", "httponly", "samesite=lax", "path=/"))
            assert "domain=" not in cookie
    finally:
        del app.dependency_overrides[get_settings]
