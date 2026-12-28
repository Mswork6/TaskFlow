from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import Board
from app.schemas.auth import NormalizedEmail, UserResponse
from app.schemas.columns import ColumnResponse

BoardType = Literal["personal", "shared"]
BoardName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class RenameBoard(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: BoardName


class CreateBoard(RenameBoard):
    type: BoardType


class InviteMember(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    email: NormalizedEmail
    confirm_make_shared: bool = False


class BoardSummary(BaseModel):
    id: UUID
    name: str
    type: BoardType
    owner_id: UUID
    role: Literal["owner", "member"]
    created_at: datetime

    @classmethod
    def from_board(cls, board: Board, actor_id: UUID) -> "BoardSummary":
        return cls(
            id=board.id, name=board.name, type=board.type, owner_id=board.owner_id,
            role="owner" if board.owner_id == actor_id else "member",
            created_at=board.created_at,
        )


class CardTask(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str | None
    priority: Literal["low", "medium", "high"] | None
    due_date: date | None
    assignee_id: UUID | None
    is_inbox: bool
    created_at: datetime
    updated_at: datetime
    created_by: UUID | None
    assignee: UserResponse | None = None


class BoardCard(BaseModel):
    id: UUID
    task_id: UUID
    board_id: UUID
    column_id: UUID
    position: int
    task: CardTask


class BoardColumn(ColumnResponse):
    cards: list[BoardCard]


class BoardDetail(BoardSummary):
    columns: list[BoardColumn]


class BoardMembers(BaseModel):
    owner: UserResponse
    members: list[UserResponse]
