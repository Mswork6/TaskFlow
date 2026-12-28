from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import NamedTuple
from uuid import UUID, uuid4

import jwt
from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError

from app.core.config import Settings

SESSION_COOKIE = "taskflow_session"
SESSION_LIFETIME = 2 * 60 * 60
JWT_ALGORITHM = "HS256"

password_hasher = PasswordHasher(type=Type.ID)
password_workers = CapacityLimiter(4)
dummy_password_hash = password_hasher.hash(token_urlsafe(32))


async def hash_password(password: str) -> str:
    return await to_thread.run_sync(password_hasher.hash, password, limiter=password_workers)


async def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        await to_thread.run_sync(
            password_hasher.verify, password_hash or dummy_password_hash, password,
            limiter=password_workers,
        )
    except VerifyMismatchError:
        return False
    return password_hash is not None


def issue_session_token(user_id: UUID, settings: Settings) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + timedelta(seconds=SESSION_LIFETIME),
            "jti": str(uuid4()),
        },
        settings.jwt_secret.get_secret_value(),
        algorithm=JWT_ALGORITHM,
    )


class WebSession(NamedTuple):
    user_id: UUID
    session_id: str
    expires_at: int


def read_web_session(token: str, settings: Settings) -> WebSession | None:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "iat", "exp", "jti"]},
        )
        return WebSession(UUID(claims["sub"]), claims["jti"], int(claims["exp"]))
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        return None


def read_session_token(token: str, settings: Settings) -> UUID | None:
    session = read_web_session(token, settings)
    return session.user_id if session else None


def hash_api_token(token: str) -> str:
    return sha256(token.encode("ascii")).hexdigest()


def parse_bearer_token(authorization: list[str]) -> str | None:
    if len(authorization) != 1:
        return None
    scheme, _, token = authorization[0].partition(" ")
    return token if scheme.lower() == "bearer" and token else None
