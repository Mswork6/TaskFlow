from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import ApiError
from app.models import Board, BoardMember, User
from app.realtime.events import Changes, commit_changes
from app.services.board_access import (
    board_access_filter,
    board_not_found,
    lock_boards,
    require_board_access,
    require_board_owner,
)
from app.services.placement_integrity import clear_inaccessible_assignees, lock_board_task_graph


async def list_board_members(
    session: AsyncSession, board_id: UUID, user_id: UUID
) -> tuple[User, list[User]]:
    member = aliased(User)
    rows = (await session.execute(
        select(User, member)
        .select_from(Board)
        .join(User, User.id == Board.owner_id)
        .outerjoin(BoardMember, (BoardMember.board_id == Board.id) & (Board.type == "shared"))
        .outerjoin(member, member.id == BoardMember.user_id)
        .where(Board.id == board_id, board_access_filter(user_id))
        .order_by(member.email, member.id)
    )).all()
    if not rows:
        raise board_not_found()
    return rows[0][0], [participant for _, participant in rows if participant is not None]


async def invite_member(
    session: AsyncSession, board_id: UUID, actor_id: UUID, email: str,
    *, confirm_make_shared: bool,
) -> User:
    await require_board_owner(session, board_id, actor_id)
    await lock_boards(session, {board_id})
    board = await require_board_owner(session, board_id, actor_id)
    invitee = await session.scalar(select(User).where(User.email == email))
    if invitee is None:
        raise ApiError(404, "user_not_found", "No registered user has that email.")
    if invitee.id == board.owner_id:
        raise ApiError(409, "owner_cannot_be_member", "The board owner already has access.")
    if await session.get(BoardMember, (board_id, invitee.id)) is not None:
        raise ApiError(409, "member_already_exists", "This user is already a board member.")
    if board.type == "personal":
        if not confirm_make_shared:
            raise ApiError(409, "make_shared_confirmation_required", "Confirm making this board shared.")
        board.type = "shared"
    session.add(BoardMember(board_id=board_id, user_id=invitee.id))
    await commit_changes(session, Changes(boards={board_id}, board_lists={invitee.id}))
    return invitee


async def require_member_removal_access(
    session: AsyncSession, board_id: UUID, actor_id: UUID, member_id: UUID
) -> None:
    board = await require_board_access(session, board_id, actor_id)
    if actor_id != board.owner_id and actor_id != member_id:
        raise ApiError(403, "board_owner_required", "This operation requires the board owner.")
    if member_id == board.owner_id:
        raise ApiError(409, "owner_cannot_be_removed", "The board owner cannot be removed.")
    if board.type != "shared":
        raise ApiError(404, "member_not_found", "Board member not found.")


async def remove_member(session: AsyncSession, board_id: UUID, actor_id: UUID, member_id: UUID) -> None:
    await require_member_removal_access(session, board_id, actor_id, member_id)
    task_ids = await lock_board_task_graph(session, board_id)
    await require_member_removal_access(session, board_id, actor_id, member_id)
    removed_member_id = await session.scalar(
        delete(BoardMember)
        .where(BoardMember.board_id == board_id, BoardMember.user_id == member_id)
        .returning(BoardMember.user_id)
    )
    if removed_member_id is None:
        raise ApiError(404, "member_not_found", "Board member not found.")
    changed = await clear_inaccessible_assignees(session, task_ids, assignee_id=member_id)
    await commit_changes(session, Changes(boards={board_id} | changed, board_lists={member_id}))
