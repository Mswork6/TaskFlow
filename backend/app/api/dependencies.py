from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, Header, Request, Security
from fastapi.security import APIKeyCookie
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.security import SESSION_COOKIE, read_session_token
from app.database import get_db_session
from app.models import User
from app.services.api_tokens import authenticate_api_token

DbSession = Annotated[AsyncSession, Depends(get_db_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]
CsrfHeader = Annotated[
    str | None,
    Header(alias="X-Requested-With", description="Use XMLHttpRequest for browser mutations."),
]
SessionCookie = Annotated[
    str | None, Security(APIKeyCookie(name=SESSION_COOKIE, scheme_name="WebSession", auto_error=False))
]
READ_ONLY_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass(frozen=True)
class Actor:
    id: UUID
    email: str
    method: Literal["cookie", "bearer"]


def require_csrf(request: Request, settings: AppSettings, requested_with: CsrfHeader = None) -> None:
    if (
        request.headers.getlist("origin") != [settings.app_origin]
        or request.headers.getlist("x-requested-with") != ["XMLHttpRequest"]
        or requested_with != "XMLHttpRequest"
    ):
        raise ApiError(403, "csrf_failed", "Request failed the CSRF check.")


def require_json(request: Request) -> None:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "application/json":
        raise ApiError(400, "expected_json", "Content-Type must be application/json.")


async def get_actor(
    request: Request,
    session: DbSession,
    settings: AppSettings,
    cookie: SessionCookie,
    requested_with: CsrfHeader = None,
) -> Actor:
    authorization = request.headers.getlist("authorization")
    if authorization:
        scheme, _, token = authorization[0].partition(" ")
        if len(authorization) == 1 and scheme.lower() == "bearer":
            user = await authenticate_api_token(
                session, token, for_mutation=request.method not in READ_ONLY_METHODS
            )
            if user is not None:
                return Actor(user.id, user.email, "bearer")
        raise ApiError(
            401, "invalid_bearer_token", "Invalid API token.", {"WWW-Authenticate": "Bearer"}
        )

    user_id = read_session_token(cookie, settings) if cookie else None
    user = await session.get(User, user_id) if user_id is not None else None
    if user is None:
        raise ApiError(401, "authentication_required", "A valid web session is required.")
    if request.method not in READ_ONLY_METHODS:
        require_csrf(request, settings, requested_with)
    return Actor(user.id, user.email, "cookie")


def require_web_actor(actor: Annotated[Actor, Depends(get_actor)]) -> Actor:
    if actor.method != "cookie":
        raise ApiError(403, "web_session_required", "This operation requires a web session.")
    return actor


WebActor = Annotated[Actor, Depends(require_web_actor)]
