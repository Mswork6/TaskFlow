from collections.abc import Collection
from uuid import UUID

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import Board, BoardMember


def board_access_filter(user_id: UUID | ColumnElement[UUID]) -> ColumnElement[bool]:
    member = (
        select(1)
        .where(BoardMember.board_id == Board.id, BoardMember.user_id == user_id)
        .correlate_except(BoardMember)
        .exists()
    )
    return or_(Board.owner_id == user_id, and_(Board.type == "shared", member))


def board_not_found() -> ApiError:
    return ApiError(404, "board_not_found", "Board not found.")


async def require_board_access(session: AsyncSession, board_id: UUID, user_id: UUID) -> Board:
    board = await session.scalar(
        select(Board)
        .where(Board.id == board_id, board_access_filter(user_id))
        .execution_options(populate_existing=True)
    )
    if board is None:
        raise board_not_found()
    return board


async def require_board_owner(session: AsyncSession, board_id: UUID, user_id: UUID) -> Board:
    board = await require_board_access(session, board_id, user_id)
    if board.owner_id != user_id:
        raise ApiError(403, "board_owner_required", "This operation requires the board owner.")
    return board


async def lock_boards(session: AsyncSession, board_ids: Collection[UUID]) -> set[UUID]:
    locked = await session.scalars(
        select(Board.id).where(Board.id.in_(board_ids)).order_by(Board.id).with_for_update()
    )
    return set(locked)
