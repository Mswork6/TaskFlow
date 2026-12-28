from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.models import Board, Task, TaskPlacement, User
from app.realtime.events import Changes, commit_changes
from app.schemas.tasks import CreateTask, CreateTaskData, TaskChanges, TaskResponse, UpdateTaskData
from app.services.board_access import board_access_filter, lock_boards, require_board_access
from app.services.columns import require_column_on_board
from app.services.placement_integrity import compact_placement_columns, lock_task_graph, remove_placements, task_board_ids
from app.services.task_queries import get_task


def _assignee_input(data: CreateTaskData | UpdateTaskData) -> tuple[UUID | None, str | None]:
    if "assignee_id" in data and "assignee_email" in data:
        raise ApiError(422, "ambiguous_assignee", "Supply assignee_email or assignee_id, never both.")
    return data.get("assignee_id"), data.get("assignee_email")


async def _resolve_assignee(
    session: AsyncSession, board_id: UUID, assignee_id: UUID | None, assignee_email: str | None,
) -> UUID | None:
    if assignee_id is None and assignee_email is None:
        return None
    candidate = await session.scalar(
        select(User.id).select_from(Board).join(User, board_access_filter(User.id)).where(
            Board.id == board_id,
            User.email == assignee_email if assignee_email is not None else User.id == assignee_id,
        )
    )
    if candidate is None:
        raise ApiError(422, "invalid_assignee", "The assignee must have access to the shared board.")
    return candidate


def _invalid_context() -> ApiError:
    return ApiError(422, "invalid_assignee_context", "Use an accessible shared board for assignment.")


async def create_task(session: AsyncSession, user_id: UUID, data: CreateTask | CreateTaskData) -> TaskResponse:
    board_id, column_id = data.get("board_id"), data.get("column_id")
    assignee_id, assignee_email = _assignee_input(data)
    assigns_user = assignee_id is not None or assignee_email is not None
    if (board_id is None) != (column_id is None):
        raise ApiError(422, "placement_required", "Supply both board_id and column_id.")
    if board_id is None and assigns_user:
        raise _invalid_context()
    if board_id is not None and column_id is not None:
        await require_board_access(session, board_id, user_id)
        await lock_boards(session, {board_id})
        board = await require_board_access(session, board_id, user_id)
        await require_column_on_board(session, column_id, board_id)
        if assigns_user and board.type != "shared":
            raise _invalid_context()
        assignee_id = await _resolve_assignee(session, board_id, assignee_id, assignee_email)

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
    changes = Changes(inboxes={user_id}) if board_id is None else Changes(boards={board_id})
    await commit_changes(session, changes)
    return result


async def lock_accessible_task(
    session: AsyncSession, task_id: UUID, user_id: UUID, *, target_board_id: UUID | None = None,
) -> tuple[Task, TaskResponse]:
    initial = await get_task(session, task_id, user_id)
    if target_board_id is not None:
        await require_board_access(session, target_board_id, user_id)
        await lock_task_graph(
            session, select(Task.id).where(Task.id == task_id), required_boards={target_board_id},
        )
    elif initial.is_inbox:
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
    session: AsyncSession, task_id: UUID, user_id: UUID, changes: TaskChanges | UpdateTaskData,
) -> TaskResponse:
    assignee_id, assignee_email = _assignee_input(changes)
    changes_assignee = "assignee_id" in changes or "assignee_email" in changes
    if not changes or changes_assignee != ("board_id" in changes):
        raise ApiError(422, "invalid_task_changes", "Supply task fields and a board context for assignment.")
    task, current = await lock_accessible_task(session, task_id, user_id)
    if changes_assignee:
        context = changes["board_id"]
        if not any(card.board_id == context for card in current.placements):
            raise _invalid_context()
        board = await require_board_access(session, context, user_id)
        if board.type != "shared":
            raise _invalid_context()
        task.assignee_id = await _resolve_assignee(session, context, assignee_id, assignee_email)
    for field in ("title", "description", "priority", "due_date"):
        if field in changes:
            setattr(task, field, changes[field])
    await session.flush()
    result = await get_task(session, task_id, user_id)
    notifications = Changes(inboxes={user_id}) if task.is_inbox else Changes(
        boards=await task_board_ids(session, {task_id})
    )
    await commit_changes(session, notifications)
    return result


async def delete_task(
    session: AsyncSession, task_id: UUID, user_id: UUID, *, confirmed: bool,
) -> None:
    task, current = await lock_accessible_task(session, task_id, user_id)
    placement_count = await session.scalar(
        select(func.count()).select_from(TaskPlacement).where(TaskPlacement.task_id == task_id)
    )
    if task.created_by != user_id or placement_count != len(current.placements):
        raise ApiError(403, "task_delete_forbidden", "You cannot delete this task.")
    if not confirmed:
        raise ApiError(400, "confirmation_required", "Set confirm=true to delete this task.")
    if task.is_inbox:
        await session.delete(task)
        changes = Changes(inboxes={user_id})
    else:
        column_ids = {placement.column_id for placement in current.placements}
        await remove_placements(session, TaskPlacement.task_id == task_id)
        await compact_placement_columns(session, column_ids)
        changes = Changes(boards={placement.board_id for placement in current.placements})
    await commit_changes(session, changes)
