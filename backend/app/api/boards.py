from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from app.api.dependencies import ApiActor, DbSession, WebActor, require_json
from app.core.errors import api_errors
from app.models import Board
from app.schemas.auth import UserResponse
from app.schemas.boards import (
    BoardCard,
    BoardColumn,
    BoardDetail,
    BoardMembers,
    BoardSummary,
    CardTask,
    CreateBoard,
    InviteMember,
    RenameBoard,
)
from app.services import board_members, boards

router = APIRouter(prefix="/boards", tags=["Boards"], responses=api_errors(401, 422, 500))


def board_summary(board: Board, actor_id: UUID) -> BoardSummary:
    return BoardSummary(
        id=board.id, name=board.name, type=board.type, owner_id=board.owner_id,
        role="owner" if board.owner_id == actor_id else "member",
        created_at=board.created_at,
    )


@router.get("")
async def list_boards(actor: ApiActor, session: DbSession) -> list[BoardSummary]:
    return [board_summary(board, actor.id) for board in await boards.list_boards(session, actor.id)]


@router.post("", status_code=201, dependencies=[Depends(require_json)], responses=api_errors(400, 403))
async def create_board(data: CreateBoard, actor: WebActor, session: DbSession) -> BoardSummary:
    return board_summary(await boards.create_board(session, actor.id, data.name, data.type), actor.id)


@router.get("/{id}", responses=api_errors(404))
async def get_board(id: UUID, actor: ApiActor, session: DbSession) -> BoardDetail:
    rows = await boards.get_board_detail(session, id, actor.id)
    summary = board_summary(rows[0][0], actor.id)
    columns: dict[UUID, BoardColumn] = {}
    for _, column, placement, task, assignee in rows:
        if column is None:
            continue
        if column.id not in columns:
            columns[column.id] = BoardColumn(
                id=column.id, board_id=column.board_id, name=column.name,
                position=column.position, cards=[],
            )
        if placement is not None:
            card_task = CardTask.model_validate(task)
            if summary.type == "personal":
                card_task.created_by = None
                card_task.assignee_id = None
            elif assignee is not None:
                card_task.assignee = UserResponse.model_validate(assignee)
            columns[column.id].cards.append(BoardCard(
                id=placement.id, task_id=placement.task_id, board_id=placement.board_id,
                column_id=placement.column_id, position=placement.position, task=card_task,
            ))
    return BoardDetail(**summary.model_dump(), columns=list(columns.values()))


@router.patch("/{id}", dependencies=[Depends(require_json)], responses=api_errors(400, 403, 404))
async def rename_board(id: UUID, data: RenameBoard, actor: WebActor, session: DbSession) -> BoardSummary:
    return board_summary(await boards.rename_board(session, id, actor.id, data.name), actor.id)


@router.delete("/{id}", status_code=204, responses=api_errors(400, 403, 404, 409))
async def delete_board(
    id: UUID, actor: WebActor, session: DbSession,
    confirm: Annotated[Literal["true", "false"] | None, Query()] = None,
) -> Response:
    await boards.delete_board(session, id, actor.id, confirmed=confirm == "true")
    return Response(status_code=204)


@router.get("/{id}/members", responses=api_errors(403, 404))
async def list_members(id: UUID, actor: WebActor, session: DbSession) -> BoardMembers:
    owner, members = await board_members.list_board_members(session, id, actor.id)
    return BoardMembers(
        owner=UserResponse.model_validate(owner),
        members=[UserResponse.model_validate(member) for member in members],
    )


@router.post(
    "/{id}/members", status_code=201, dependencies=[Depends(require_json)],
    responses=api_errors(400, 403, 404, 409),
)
async def invite_member(id: UUID, data: InviteMember, actor: WebActor, session: DbSession) -> UserResponse:
    member = await board_members.invite_member(
        session, id, actor.id, data.email, confirm_make_shared=data.confirm_make_shared
    )
    return UserResponse.model_validate(member)


@router.delete("/{id}/members/{user_id}", status_code=204, responses=api_errors(403, 404, 409))
async def remove_member(id: UUID, user_id: UUID, actor: WebActor, session: DbSession) -> Response:
    await board_members.remove_member(session, id, actor.id, user_id)
    return Response(status_code=204)
