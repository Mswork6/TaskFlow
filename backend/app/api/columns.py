from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response

from app.api.dependencies import DbSession, WebActor, require_json
from app.core.errors import api_errors
from app.schemas.columns import ColumnResponse, CreateColumn, UpdateColumn
from app.services import columns

router = APIRouter(tags=["Columns"], responses=api_errors(401, 403, 404, 422, 500))


@router.post(
    "/boards/{id}/columns", status_code=201, dependencies=[Depends(require_json)],
    responses=api_errors(400, 409),
)
async def create_column(
    id: UUID, data: CreateColumn, actor: WebActor, session: DbSession
) -> ColumnResponse:
    column = await columns.create_column(session, id, actor.id, data["name"], data.get("position"))
    return ColumnResponse.model_validate(column)


@router.patch("/columns/{id}", dependencies=[Depends(require_json)], responses=api_errors(400, 409))
async def update_column(
    id: UUID, data: Annotated[UpdateColumn, Body()], actor: WebActor, session: DbSession
) -> ColumnResponse:
    column = await columns.update_column(
        session, id, actor.id, name=data.get("name"), position=data.get("position")
    )
    return ColumnResponse.model_validate(column)


@router.delete("/columns/{id}", status_code=204, responses=api_errors(400, 409))
async def delete_column(
    id: UUID, actor: WebActor, session: DbSession,
    confirm: Annotated[Literal["true", "false"] | None, Query()] = None,
) -> Response:
    await columns.delete_column(session, id, actor.id, confirmed=confirm == "true")
    return Response(status_code=204)
