from fastapi import APIRouter, Depends, Request, Response

from app.api.dependencies import AppSettings, DbSession, WebActor, require_csrf, require_json
from app.core.errors import ApiError, api_errors
from app.core.security import SESSION_COOKIE, SESSION_LIFETIME, issue_session_token, read_web_session
from app.realtime.connections import close_session
from app.schemas.auth import Credentials, UserResponse
from app.services.auth import authenticate_password, register_user

router = APIRouter(prefix="/auth", tags=["Authentication"], responses=api_errors(422, 500))


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=201,
    dependencies=[Depends(require_csrf), Depends(require_json)],
    responses=api_errors(400, 403, 409),
)
async def register(credentials: Credentials, session: DbSession) -> UserResponse:
    user = await register_user(session, credentials.email, credentials.password.get_secret_value())
    if user is None:
        raise ApiError(409, "email_already_registered", "An account with this email already exists.")
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=UserResponse,
    dependencies=[Depends(require_csrf), Depends(require_json)],
    responses=api_errors(400, 401, 403),
)
async def login(
    credentials: Credentials, response: Response, session: DbSession, settings: AppSettings
) -> UserResponse:
    user = await authenticate_password(
        session, credentials.email, credentials.password.get_secret_value()
    )
    if user is None:
        raise ApiError(401, "invalid_credentials", "Invalid email or password.")
    response.set_cookie(
        SESSION_COOKIE,
        issue_session_token(user.id, settings),
        max_age=SESSION_LIFETIME,
        path="/",
        httponly=True,
        secure=settings.secure_cookie,
        samesite="lax",
    )
    return UserResponse.model_validate(user)


@router.get("/me", response_model=UserResponse, responses=api_errors(401, 403))
async def current_user(actor: WebActor) -> UserResponse:
    return UserResponse(id=actor.id, email=actor.email)


@router.post("/logout", status_code=204, responses=api_errors(401, 403))
async def logout(request: Request, _actor: WebActor, settings: AppSettings) -> Response:
    session = read_web_session(request.cookies.get(SESSION_COOKIE, ""), settings)
    if session is not None:
        await close_session(session)
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, secure=settings.secure_cookie, samesite="lax"
    )
    return response
