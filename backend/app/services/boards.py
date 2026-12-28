from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import ApiError
from app.models import Board, Column, Task, TaskPlacement, User
from app.realtime.events import Changes, board_audiences, commit_changes
from app.services.board_access import board_access_filter, board_not_found, lock_boards, require_board_owner
from app.services.placement_integrity import lock_board_task_graph, remove_placements


async def list_boards(session: AsyncSession, user_id: UUID):
    return (await session.scalars(
        select(Board).where(board_access_filter(user_id)).order_by(Board.created_at, Board.id)
    )).all()


async def create_board(session: AsyncSession, owner_id: UUID, name: str, board_type: str) -> Board:
    board = Board(owner_id=owner_id, name=name, type=board_type)
    session.add(board)
    await commit_changes(session, Changes(board_lists={owner_id}))
    return board


async def get_board_detail(session: AsyncSession, board_id: UUID, user_id: UUID):
    assignee = aliased(User)
    rows = (await session.execute(
        select(Board, Column, TaskPlacement, Task, assignee)
        .select_from(Board)
        .outerjoin(Column, Column.board_id == Board.id)
        .outerjoin(
            TaskPlacement, (TaskPlacement.board_id == Board.id) & (TaskPlacement.column_id == Column.id)
        )
        .outerjoin(Task, Task.id == TaskPlacement.task_id)
        .outerjoin(assignee, (Board.type == "shared") & (assignee.id == Task.assignee_id))
        .where(Board.id == board_id, board_access_filter(user_id))
        .order_by(Column.position, Column.id, TaskPlacement.position, TaskPlacement.id)
    )).all()
    if not rows:
        raise board_not_found()
    return rows


async def rename_board(session: AsyncSession, board_id: UUID, user_id: UUID, name: str) -> Board:
    await require_board_owner(session, board_id, user_id)
    await lock_boards(session, {board_id})
    board = await require_board_owner(session, board_id, user_id)
    board.name = name
    await commit_changes(session, Changes(boards={board_id}, renamed_boards={board_id}))
    return board


async def delete_board(
    session: AsyncSession, board_id: UUID, user_id: UUID, *, confirmed: bool
) -> None:
    await require_board_owner(session, board_id, user_id)
    if not confirmed:
        raise ApiError(400, "confirmation_required", "Set confirm=true to delete this board.")
    await lock_board_task_graph(session, board_id)
    board = await require_board_owner(session, board_id, user_id)
    audience = (await board_audiences(session, {board_id})).get(board_id, set())
    _, changed = await remove_placements(session, TaskPlacement.board_id == board_id)
    await session.delete(board)
    await commit_changes(session, Changes(boards=changed, board_lists=audience))
