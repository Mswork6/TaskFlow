from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.api.dependencies import ApiActor, DbSession, WebActor, require_json
from app.core.errors import api_errors
from app.schemas.placements import AddPlacement, MovePlacement
from app.schemas.tasks import PlacementResponse
from app.services import placements

router = APIRouter(tags=["Placements"], responses=api_errors(401, 403, 404, 409, 422, 500))


@router.post(
    "/tasks/{id}/placements", status_code=201, dependencies=[Depends(require_json)],
    responses=api_errors(400),
)
async def add_placement(
    id: UUID, data: AddPlacement, actor: WebActor, session: DbSession,
) -> PlacementResponse:
    placement = await placements.add_placement(
        session, id, actor.id, board_id=data["board_id"], column_id=data["column_id"],
        position=data.get("position"),
    )
    return PlacementResponse.model_validate(placement)


@router.patch("/placements/{id}", dependencies=[Depends(require_json)], responses=api_errors(400))
async def move_placement(
    id: UUID, data: MovePlacement, actor: ApiActor, session: DbSession,
) -> PlacementResponse:
    placement = await placements.move_placement(
        session, id, actor.id, column_id=data["column_id"], position=data["position"],
    )
    return PlacementResponse.model_validate(placement)


@router.delete("/placements/{id}", status_code=204, responses=api_errors(400))
async def delete_placement(
    id: UUID, actor: WebActor, session: DbSession,
    confirm: Annotated[Literal["true", "false"] | None, Query()] = None,
) -> Response:
    await placements.delete_placement(session, id, actor.id, confirmed=confirm == "true")
    return Response(status_code=204)
