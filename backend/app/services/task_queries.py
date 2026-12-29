from uuid import UUID

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import ApiError
from app.models import Board, Task, TaskPlacement, User
from app.schemas.auth import UserResponse
from app.schemas.tasks import PlacementResponse, SearchResult, TaskResponse, WebTaskResponse
from app.services.board_access import board_access_filter, require_board_access


def task_not_found() -> ApiError:
    return ApiError(404, "task_not_found", "Task not found.")


def _own_inbox(user_id: UUID):
    return and_(Task.is_inbox.is_(True), Task.created_by == user_id)


def _visible_placement(user_id: UUID, board_id: UUID | None = None):
    query = (
        select(1).select_from(TaskPlacement).join(Board, Board.id == TaskPlacement.board_id)
        .where(TaskPlacement.task_id == Task.id, board_access_filter(user_id))
        .correlate(Task)
    )
    if board_id is not None:
        query = query.where(Board.id == board_id)
    return and_(Task.is_inbox.is_(False), query.exists())


async def _read_tasks(
    session: AsyncSession, user_id: UUID, task_ids: Select[tuple[UUID]], *, include_authorship: bool = False,
) -> list[TaskResponse]:
    # Keep pagination and hydration in one SQL statement under READ COMMITTED.
    visible = (
        select(TaskPlacement, Board.type.label("board_type"))
        .join(Board, Board.id == TaskPlacement.board_id)
        .where(board_access_filter(user_id))
        .subquery()
    )
    placement = aliased(TaskPlacement, visible)
    rows = await session.execute(
        select(Task, placement, visible.c.board_type, User.id, User.email)
        .outerjoin(visible, and_(visible.c.task_id == Task.id, Task.is_inbox.is_(False)))
        .outerjoin(User, and_(User.id == Task.assignee_id, visible.c.board_type == "shared"))
        .where(
            Task.id.in_(task_ids),
            or_(_own_inbox(user_id), visible.c.id.is_not(None)),
        )
        .order_by(Task.updated_at.desc(), Task.id, visible.c.board_id)
        .execution_options(populate_existing=True)
    )
    results: dict[UUID, TaskResponse] = {}
    for task, card, board_type, assignee_id, assignee_email in rows:
        if task.id not in results:
            result = TaskResponse.model_validate(task, from_attributes=True)
            if include_authorship:
                result = WebTaskResponse(**result.model_dump(), is_author=task.created_by == user_id)
            result.assignee_id = None
            if not task.is_inbox:
                result.created_by = None
            results[task.id] = result
        result = results[task.id]
        if card is not None:
            result.placements.append(PlacementResponse.model_validate(card))
        if board_type == "shared":
            result.assignee_id = task.assignee_id
            result.created_by = task.created_by
            if assignee_id is not None:
                result.assignee = UserResponse(id=assignee_id, email=assignee_email)
    return list(results.values())


async def get_task(
    session: AsyncSession, task_id: UUID, user_id: UUID, *, include_authorship: bool = False,
) -> TaskResponse:
    task_ids = select(Task.id).where(
        Task.id == task_id, or_(_own_inbox(user_id), _visible_placement(user_id))
    )
    results = await _read_tasks(session, user_id, task_ids, include_authorship=include_authorship)
    if not results:
        raise task_not_found()
    return results[0]


async def list_inbox(session: AsyncSession, user_id: UUID) -> list[TaskResponse]:
    return await _read_tasks(session, user_id, select(Task.id).where(_own_inbox(user_id)))


async def search_tasks(
    session: AsyncSession, user_id: UUID, *,
    query: str | None, board_id: UUID | None, limit: int, offset: int,
) -> SearchResult:
    visible = _visible_placement(user_id, board_id)
    if board_id is not None:
        await require_board_access(session, board_id, user_id)
    else:
        visible = or_(_own_inbox(user_id), visible)
    task_ids = select(Task.id).where(visible)
    if query:
        task_ids = task_ids.where(or_(
            Task.title.icontains(query, autoescape=True),
            Task.description.icontains(query, autoescape=True),
        ))
    page = task_ids.order_by(Task.updated_at.desc(), Task.id).limit(limit + 1).offset(offset)
    results = await _read_tasks(session, user_id, page)
    return SearchResult(items=results[:limit], limit=limit, offset=offset, has_more=len(results) > limit)
