from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response

from app.api.dependencies import ApiActor, DbSession, WebActor, require_json
from app.core.errors import api_errors
from app.schemas.tasks import CreateTask, SearchResult, TaskResponse, UpdateTask, WebTaskResponse
from app.services import task_queries, tasks

router = APIRouter(tags=["Tasks"], responses=api_errors(401, 422, 500))


@router.get("/tasks", responses=api_errors(404))
async def search_tasks(
    actor: ApiActor, session: DbSession,
    q: str | None = None, board_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SearchResult:
    return await task_queries.search_tasks(
        session, actor.id, query=q, board_id=board_id, limit=limit, offset=offset,
    )


@router.post(
    "/tasks", status_code=201, dependencies=[Depends(require_json)],
    responses=api_errors(400, 403, 404),
)
async def create_task(data: CreateTask, actor: ApiActor, session: DbSession) -> TaskResponse:
    return await tasks.create_task(session, actor.id, data)


@router.get("/tasks/{id}", response_model=WebTaskResponse | TaskResponse, responses=api_errors(404))
async def get_task(id: UUID, actor: ApiActor, session: DbSession) -> TaskResponse:
    return await task_queries.get_task(session, id, actor.id, include_authorship=actor.method == "cookie")


@router.patch(
    "/tasks/{id}", dependencies=[Depends(require_json)], responses=api_errors(400, 403, 404, 409)
)
async def update_task(
    id: UUID, data: Annotated[UpdateTask, Body()], actor: ApiActor, session: DbSession,
) -> TaskResponse:
    return await tasks.update_task(session, id, actor.id, data)


@router.delete("/tasks/{id}", status_code=204, responses=api_errors(400, 403, 404, 409))
async def delete_task(
    id: UUID, actor: WebActor, session: DbSession,
    confirm: Annotated[Literal["true", "false"] | None, Query()] = None,
) -> Response:
    await tasks.delete_task(session, id, actor.id, confirmed=confirm == "true")
    return Response(status_code=204)


@router.get("/inbox", responses=api_errors(403))
async def list_inbox(actor: WebActor, session: DbSession) -> list[TaskResponse]:
    return await task_queries.list_inbox(session, actor.id)
