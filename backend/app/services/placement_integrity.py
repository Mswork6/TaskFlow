from collections.abc import Collection, Iterable
from itertools import groupby
from uuid import UUID

from sqlalchemy import ColumnElement, Select, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import Board, Task, TaskPlacement
from app.services.board_access import board_access_filter, lock_boards


async def lock_board_task_graph(
    session: AsyncSession, board_id: UUID, *, column_id: UUID | None = None
) -> set[UUID]:
    tasks_on_board = select(TaskPlacement.task_id).where(TaskPlacement.board_id == board_id)
    if column_id is not None:
        tasks_on_board = tasks_on_board.where(TaskPlacement.column_id == column_id)
    return await lock_task_graph(session, tasks_on_board, required_boards={board_id})


async def lock_task_graph(
    session: AsyncSession, affected_tasks: Select[tuple[UUID]], *,
    required_boards: Collection[UUID] = (),
) -> set[UUID]:
    related_boards = select(TaskPlacement.board_id).where(TaskPlacement.task_id.in_(affected_tasks))

    for _ in range(3):
        board_ids = set(await session.scalars(related_boards)).union(required_boards)
        savepoint = await session.begin_nested()
        locked_boards = await lock_boards(session, board_ids)
        task_ids = set(await session.scalars(
            select(Task.id).where(Task.id.in_(affected_tasks)).order_by(Task.id).with_for_update()
        ))
        if set(await session.scalars(related_boards)) <= locked_boards:
            await savepoint.commit()
            return task_ids

        # Release these locks before retrying with an expanded board set in UUID order.
        await savepoint.rollback()

    raise ApiError(409, "placements_changed", "Task placements changed concurrently. Retry the operation.")


async def clear_inaccessible_assignees(
    session: AsyncSession, task_ids: Collection[UUID], *, assignee_id: UUID | None = None
) -> set[UUID]:
    """Clear assignments using all placements. The caller holds the board and task locks."""
    if not task_ids:
        return set()
    accessible_placement = (
        select(1)
        .select_from(TaskPlacement)
        .join(Board, Board.id == TaskPlacement.board_id)
        .where(TaskPlacement.task_id == Task.id, board_access_filter(Task.assignee_id))
        .correlate(Task)
        .exists()
    )
    statement = update(Task).where(
        Task.id.in_(task_ids), Task.assignee_id.is_not(None), ~accessible_placement
    )
    if assignee_id is not None:
        statement = statement.where(Task.assignee_id == assignee_id)
    changed = set(await session.scalars(statement.values(assignee_id=None).returning(Task.id)))
    return await task_board_ids(session, changed)


async def task_board_ids(session: AsyncSession, task_ids: Collection[UUID]) -> set[UUID]:
    if not task_ids:
        return set()
    return set(await session.scalars(
        select(TaskPlacement.board_id).where(TaskPlacement.task_id.in_(task_ids)).distinct()
    ))


async def remove_placements(
    session: AsyncSession, placement_filter: ColumnElement[bool],
) -> tuple[set[UUID], set[UUID]]:
    """Remove selected cards and reconcile their tasks under the caller's board and task locks."""
    task_ids = set(await session.scalars(
        delete(TaskPlacement).where(placement_filter).returning(TaskPlacement.task_id)
    ))
    if not task_ids:
        return set(), set()
    remaining_placement = select(1).where(TaskPlacement.task_id == Task.id).exists()
    await session.execute(
        delete(Task).where(Task.id.in_(task_ids), Task.is_inbox.is_(False), ~remaining_placement)
    )
    changed_boards = await clear_inaccessible_assignees(session, task_ids)
    return await task_board_ids(session, task_ids), changed_boards


async def ordered_placements(
    session: AsyncSession, column_ids: Collection[UUID],
) -> list[TaskPlacement]:
    return list(await session.scalars(
        select(TaskPlacement).where(TaskPlacement.column_id.in_(column_ids))
        .order_by(TaskPlacement.column_id, TaskPlacement.position, TaskPlacement.id)
    ))


def renumber_placements(cards: Iterable[TaskPlacement]) -> None:
    for position, card in enumerate(cards):
        if card.position != position:
            card.position = position


async def compact_placement_columns(session: AsyncSession, column_ids: Collection[UUID]) -> None:
    for _, cards in groupby(await ordered_placements(session, column_ids), key=lambda card: card.column_id):
        renumber_placements(cards)
