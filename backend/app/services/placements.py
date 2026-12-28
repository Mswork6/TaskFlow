from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import Board, Task, TaskPlacement
from app.realtime.events import Changes, commit_changes
from app.services.board_access import board_access_filter, require_board_access
from app.services.columns import require_column_on_board
from app.services.placement_integrity import (
    compact_placement_columns,
    lock_task_graph,
    ordered_placements,
    remove_placements,
    renumber_placements,
    task_board_ids,
)
from app.services.tasks import lock_accessible_task


async def _require_placement_access(
    session: AsyncSession, placement_id: UUID, user_id: UUID,
) -> TaskPlacement:
    placement = await session.scalar(
        select(TaskPlacement)
        .join(Board, Board.id == TaskPlacement.board_id)
        .where(TaskPlacement.id == placement_id, board_access_filter(user_id))
        .execution_options(populate_existing=True)
    )
    if placement is None:
        raise ApiError(404, "placement_not_found", "Placement not found.")
    return placement


async def _lock_accessible_placement(
    session: AsyncSession, placement_id: UUID, user_id: UUID,
) -> TaskPlacement:
    placement = await _require_placement_access(session, placement_id, user_id)
    await lock_task_graph(
        session, select(Task.id).where(Task.id == placement.task_id),
        required_boards={placement.board_id},
    )
    return await _require_placement_access(session, placement_id, user_id)


def _insert(cards: list[TaskPlacement], card: TaskPlacement, position: int) -> None:
    if not 0 <= position <= len(cards):
        raise ApiError(409, "placement_position_out_of_range", "Position is outside the current card order.")
    cards.insert(position, card)
    renumber_placements(cards)


async def add_placement(
    session: AsyncSession, task_id: UUID, user_id: UUID, *,
    board_id: UUID, column_id: UUID, position: int | None,
) -> TaskPlacement:
    task, _ = await lock_accessible_task(session, task_id, user_id, target_board_id=board_id)
    if task.created_by != user_id:
        raise ApiError(403, "placement_author_required", "Only the task author can add a placement.")
    await require_board_access(session, board_id, user_id)
    await require_column_on_board(session, column_id, board_id)
    existing = await session.scalar(select(TaskPlacement.id).where(
        TaskPlacement.task_id == task_id, TaskPlacement.board_id == board_id
    ))
    if existing is not None:
        raise ApiError(409, "placement_already_exists", "This task is already placed on that board.")

    cards = await ordered_placements(session, {column_id})
    placement = TaskPlacement(task_id=task_id, board_id=board_id, column_id=column_id)
    _insert(cards, placement, len(cards) if position is None else position)
    session.add(placement)
    if task.is_inbox:
        task.is_inbox = False
        changes = Changes(boards={board_id}, inboxes={user_id})
    else:
        changes = Changes(
            boards={board_id}, placement_board=board_id,
            other_boards=(await task_board_ids(session, {task_id})) - {board_id},
        )
    await commit_changes(session, changes)
    return placement


async def move_placement(
    session: AsyncSession, placement_id: UUID, user_id: UUID, *, column_id: UUID, position: int,
) -> TaskPlacement:
    placement = await _lock_accessible_placement(session, placement_id, user_id)
    await require_column_on_board(session, column_id, placement.board_id)
    source_id = placement.column_id
    source = await ordered_placements(session, {source_id})
    source.remove(placement)
    if source_id == column_id:
        _insert(source, placement, position)
    else:
        target = await ordered_placements(session, {column_id})
        _insert(target, placement, position)
        placement.column_id = column_id
        renumber_placements(source)
    await commit_changes(session, Changes(boards={placement.board_id}))
    return placement


async def delete_placement(
    session: AsyncSession, placement_id: UUID, user_id: UUID, *, confirmed: bool,
) -> None:
    placement = await _lock_accessible_placement(session, placement_id, user_id)
    if not confirmed:
        raise ApiError(400, "confirmation_required", "Set confirm=true to delete this placement.")
    column_id = placement.column_id
    board_id = placement.board_id
    remaining, changed = await remove_placements(session, TaskPlacement.id == placement_id)
    await compact_placement_columns(session, {column_id})
    await commit_changes(session, Changes(
        boards={board_id} | changed, placement_board=board_id, other_boards=remaining - {board_id},
    ))
