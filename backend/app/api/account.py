from fastapi import APIRouter, Response

from app.api.dependencies import DbSession, WebActor
from app.core.errors import ApiError, api_errors
from app.schemas.account import IssuedToken, TokenState
from app.services.api_tokens import get_active_token, issue_api_token, revoke_api_token

router = APIRouter(prefix="/account/api-token", tags=["API token"], responses=api_errors(422, 500))


@router.get("", responses=api_errors(401, 403))
async def token_state(actor: WebActor, session: DbSession) -> TokenState:
    active = await get_active_token(session, actor.id)
    return TokenState(active=active is not None, created_at=active.created_at if active else None)


@router.post("", status_code=201, responses=api_errors(401, 403, 409))
async def create_token(actor: WebActor, session: DbSession) -> IssuedToken:
    issued = await issue_api_token(session, actor.id)
    if issued is None:
        raise ApiError(409, "token_already_active", "An API token is already active.")
    return IssuedToken(active=True, created_at=issued.created_at, token=issued.value)


@router.post("/rotate", responses=api_errors(401, 403, 409))
async def rotate_token(actor: WebActor, session: DbSession) -> IssuedToken:
    issued = await issue_api_token(session, actor.id, rotate=True)
    if issued is None:
        raise ApiError(409, "no_active_token", "There is no active API token to rotate.")
    return IssuedToken(active=True, created_at=issued.created_at, token=issued.value)


@router.delete("", status_code=204, responses=api_errors(401, 403))
async def revoke_token(actor: WebActor, session: DbSession) -> Response:
    await revoke_api_token(session, actor.id)
    return Response(status_code=204)
