from dataclasses import dataclass, field
from logging import getLogger
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import SessionLocal
from app.models import Board, BoardMember
from app.realtime import connections

logger = getLogger(__name__)


async def board_audiences(
    session: AsyncSession, board_ids: set[UUID],
) -> dict[UUID, set[UUID]]:
    audience = select(Board.id, Board.owner_id).where(Board.id.in_(board_ids)).union(
        select(BoardMember.board_id, BoardMember.user_id)
        .join(Board, Board.id == BoardMember.board_id)
        .where(BoardMember.board_id.in_(board_ids), Board.type == "shared")
    )
    result: dict[UUID, set[UUID]] = {}
    for board_id, user_id in await session.execute(audience):
        result.setdefault(board_id, set()).add(user_id)
    return result


@dataclass
class Changes:
    boards: set[UUID] = field(default_factory=set)
    board_lists: set[UUID] = field(default_factory=set)
    inboxes: set[UUID] = field(default_factory=set)
    renamed_boards: set[UUID] = field(default_factory=set)
    # Notify these other boards only for users who can also see the changed placement's board.
    placement_board: UUID | None = None
    other_boards: set[UUID] = field(default_factory=set)


async def commit_changes(session: AsyncSession, changes: Changes) -> None:
    await session.commit()
    if not connections.connections:
        return
    try:
        board_ids = changes.boards | changes.renamed_boards | changes.other_boards
        if changes.placement_board is not None:
            board_ids.add(changes.placement_board)
        users = set(changes.board_lists)
        if board_ids:
            async with SessionLocal() as reader:
                # Keep membership and deletion stable from the fresh access check through delivery.
                locked = set(await reader.scalars(
                    select(Board.id).where(Board.id.in_(board_ids)).order_by(Board.id)
                    .with_for_update(read=True)
                ))
                audiences = await board_audiences(reader, locked)
                placement_audience = audiences.get(changes.placement_board, set())
                for board_id in sorted(changes.boards | changes.other_boards):
                    recipients = audiences.get(board_id, set())
                    if board_id not in changes.boards:
                        recipients = recipients & placement_audience
                    await connections.send(recipients, {"type": "board.changed", "board_id": str(board_id)})
                for board_id in changes.renamed_boards:
                    users.update(audiences.get(board_id, set()))
        await connections.send(users, {"type": "boards.changed"})
        await connections.send(changes.inboxes, {"type": "inbox.changed"})
    except Exception as error:
        logger.warning("Post-commit notification failed (%s)", type(error).__name__)
