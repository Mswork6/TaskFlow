from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.schemas.auth import NormalizedEmail, UserResponse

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


class BoardColumn(BaseModel):
    id: UUID
    board_id: UUID
    name: str
    position: int
    cards: list[BoardCard]


class BoardDetail(BoardSummary):
    columns: list[BoardColumn]


class BoardMembers(BaseModel):
    owner: UserResponse
    members: list[UserResponse]
