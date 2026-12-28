from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import Board, Column, TaskPlacement
from app.realtime.events import Changes, commit_changes
from app.services.board_access import board_access_filter, board_not_found, lock_boards, require_board_access
from app.services.placement_integrity import lock_board_task_graph, remove_placements


async def require_column_access(session: AsyncSession, column_id: UUID, user_id: UUID) -> Column:
    column = await session.scalar(
        select(Column)
        .join(Board, Column.board_id == Board.id)
        .where(Column.id == column_id, board_access_filter(user_id))
        .execution_options(populate_existing=True)
    )
    if column is None:
        raise ApiError(404, "column_not_found", "Column not found.")
    return column


async def require_column_on_board(session: AsyncSession, column_id: UUID, board_id: UUID) -> None:
    found = await session.scalar(select(Column.id).where(
        Column.id == column_id, Column.board_id == board_id
    ))
    if found is None:
        raise ApiError(404, "column_not_found", "Column not found.")


async def list_columns(session: AsyncSession, board_id: UUID, user_id: UUID) -> list[Column]:
    columns = (await session.scalars(
        select(Column).select_from(Board).outerjoin(Column, Column.board_id == Board.id)
        .where(Board.id == board_id, board_access_filter(user_id))
        .order_by(Column.position, Column.id)
    )).all()
    if not columns:
        raise board_not_found()
    return [column for column in columns if column is not None]


async def _ordered_columns(session: AsyncSession, board_id: UUID) -> list[Column]:
    return list(await session.scalars(
        select(Column).where(Column.board_id == board_id).order_by(Column.position, Column.id)
    ))


def _insert_column(columns: list[Column], column: Column, position: int) -> None:
    if not 0 <= position <= len(columns):
        raise ApiError(409, "column_position_out_of_range", "Position is outside the current column order.")
    columns.insert(position, column)
    _set_positions(columns)


def _set_positions(columns: list[Column]) -> None:
    for position, column in enumerate(columns):
        if column.position != position:
            column.position = position


async def create_column(
    session: AsyncSession, board_id: UUID, user_id: UUID, name: str, position: int | None,
) -> Column:
    await require_board_access(session, board_id, user_id)
    await lock_boards(session, {board_id})
    await require_board_access(session, board_id, user_id)
    columns = await _ordered_columns(session, board_id)
    column = Column(board_id=board_id, name=name)
    _insert_column(columns, column, len(columns) if position is None else position)
    session.add(column)
    await commit_changes(session, Changes(boards={board_id}))
    return column


async def update_column(
    session: AsyncSession, column_id: UUID, user_id: UUID, *,
    name: str | None, position: int | None,
) -> Column:
    board_id = (await require_column_access(session, column_id, user_id)).board_id
    await lock_boards(session, {board_id})
    column = await require_column_access(session, column_id, user_id)
    if position is not None:
        columns = await _ordered_columns(session, board_id)
        columns.remove(column)
        _insert_column(columns, column, position)
    if name is not None:
        column.name = name
    await commit_changes(session, Changes(boards={board_id}))
    return column


async def delete_column(
    session: AsyncSession, column_id: UUID, user_id: UUID, *, confirmed: bool
) -> None:
    board_id = (await require_column_access(session, column_id, user_id)).board_id
    if not confirmed:
        raise ApiError(400, "confirmation_required", "Set confirm=true to delete this column.")
    await lock_board_task_graph(session, board_id, column_id=column_id)
    column = await require_column_access(session, column_id, user_id)
    remaining, changed = await remove_placements(session, TaskPlacement.column_id == column_id)
    await session.delete(column)
    _set_positions(await _ordered_columns(session, board_id))
    await commit_changes(session, Changes(
        boards={board_id} | changed, placement_board=board_id, other_boards=remaining - {board_id},
    ))
