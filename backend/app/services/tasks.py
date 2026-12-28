from itertools import groupby
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import Board, Column, Task, TaskPlacement
from app.schemas.tasks import CreateTask, TaskChanges, TaskResponse
from app.services.board_access import board_access_filter, lock_boards, require_board_access
from app.services.placement_integrity import lock_task_graph, remove_placements
from app.services.task_queries import get_task


async def _validate_assignee(session: AsyncSession, board_id: UUID, assignee_id: UUID | None) -> None:
    if assignee_id is None:
        return
    candidate = await session.scalar(
        select(Board.id).where(Board.id == board_id, board_access_filter(assignee_id))
    )
    if candidate is None:
        raise ApiError(422, "invalid_assignee", "The assignee must have access to the shared board.")


def _invalid_context() -> ApiError:
    return ApiError(422, "invalid_assignee_context", "Use an accessible shared board for assignment.")


async def create_task(session: AsyncSession, user_id: UUID, data: CreateTask) -> TaskResponse:
    board_id, column_id = data.get("board_id"), data.get("column_id")
    assignee_id = data.get("assignee_id")
    if (board_id is None) != (column_id is None):
        raise ApiError(422, "placement_required", "Supply both board_id and column_id.")
    if board_id is None and assignee_id is not None:
        raise _invalid_context()
    if board_id is not None:
        await require_board_access(session, board_id, user_id)
        await lock_boards(session, {board_id})
        board = await require_board_access(session, board_id, user_id)
        column = await session.scalar(
            select(Column.id).where(Column.id == column_id, Column.board_id == board_id)
        )
        if column is None:
            raise ApiError(404, "column_not_found", "Column not found.")
        if assignee_id is not None and board.type != "shared":
            raise _invalid_context()
        await _validate_assignee(session, board_id, assignee_id)

    task = Task(
        title=data["title"], description=data.get("description"), priority=data.get("priority"),
        due_date=data.get("due_date"), assignee_id=assignee_id, created_by=user_id,
        is_inbox=board_id is None,
    )
    session.add(task)
    if board_id is not None:
        await session.flush()
        position = await session.scalar(
            select(func.coalesce(func.max(TaskPlacement.position) + 1, 0))
            .where(TaskPlacement.column_id == column_id)
        )
        session.add(TaskPlacement(
            task_id=task.id, board_id=board_id, column_id=column_id, position=position,
        ))
    await session.flush()
    result = await get_task(session, task.id, user_id)
    await session.commit()
    return result


async def _lock_accessible_task(
    session: AsyncSession, task_id: UUID, user_id: UUID,
) -> tuple[Task, TaskResponse]:
    initial = await get_task(session, task_id, user_id)
    if initial.is_inbox:
        await session.execute(select(Task.id).where(Task.id == task_id).with_for_update())
    else:
        await lock_task_graph(session, select(Task.id).where(Task.id == task_id))
    current = await get_task(session, task_id, user_id)
    if initial.is_inbox != current.is_inbox:
        raise ApiError(409, "task_context_changed", "Task context changed. Retry the operation.")
    task = await session.get(Task, task_id)
    assert task is not None
    return task, current


async def update_task(
    session: AsyncSession, task_id: UUID, user_id: UUID, changes: TaskChanges,
) -> TaskResponse:
    task, current = await _lock_accessible_task(session, task_id, user_id)
    if "assignee_id" in changes:
        context = changes["board_id"]
        if not any(card.board_id == context for card in current.placements):
            raise _invalid_context()
        board = await require_board_access(session, context, user_id)
        if board.type != "shared":
            raise _invalid_context()
        await _validate_assignee(session, context, changes["assignee_id"])
    for field in ("title", "description", "priority", "due_date", "assignee_id"):
        if field in changes:
            setattr(task, field, changes[field])
    await session.flush()
    result = await get_task(session, task_id, user_id)
    await session.commit()
    return result


async def delete_task(
    session: AsyncSession, task_id: UUID, user_id: UUID, *, confirmed: bool,
) -> None:
    task, current = await _lock_accessible_task(session, task_id, user_id)
    placement_count = await session.scalar(
        select(func.count()).select_from(TaskPlacement).where(TaskPlacement.task_id == task_id)
    )
    if task.created_by != user_id or placement_count != len(current.placements):
        raise ApiError(403, "task_delete_forbidden", "You cannot delete this task.")
    if not confirmed:
        raise ApiError(400, "confirmation_required", "Set confirm=true to delete this task.")
    if task.is_inbox:
        await session.delete(task)
    else:
        column_ids = {placement.column_id for placement in current.placements}
        await remove_placements(session, TaskPlacement.task_id == task_id)
        remaining = await session.scalars(
            select(TaskPlacement).where(TaskPlacement.column_id.in_(column_ids))
            .order_by(TaskPlacement.column_id, TaskPlacement.position, TaskPlacement.id)
        )
        for _, cards in groupby(remaining, key=lambda card: card.column_id):
            for position, card in enumerate(cards):
                if card.position != position:
                    card.position = position
    await session.commit()
