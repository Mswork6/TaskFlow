from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints
from typing_extensions import NotRequired, TypedDict

from app.schemas.auth import NormalizedEmail
from app.schemas.boards import CardTask

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Priority = Literal["low", "medium", "high"]
InputId = Annotated[UUID, Field(strict=False)]


def parse_due_date(value: object) -> date:
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    raise ValueError("Use a calendar date in YYYY-MM-DD format.")


DueDate = Annotated[date, BeforeValidator(parse_due_date)]


class CreateTask(TypedDict):
    __pydantic_config__ = ConfigDict(extra="forbid", strict=True)

    title: Title
    description: NotRequired[str | None]
    priority: NotRequired[Priority | None]
    due_date: NotRequired[DueDate | None]
    assignee_id: NotRequired[InputId | None]
    board_id: NotRequired[InputId]
    column_id: NotRequired[InputId]


class TaskChanges(TypedDict, total=False):
    __pydantic_config__ = ConfigDict(
        extra="forbid", strict=True, json_schema_extra={"minProperties": 1}
    )

    title: Title
    description: str | None
    priority: Priority | None
    due_date: DueDate | None
    assignee_id: InputId | None
    board_id: InputId


def validate_task_changes(changes: TaskChanges) -> TaskChanges:
    if not changes or ("assignee_id" in changes) != ("board_id" in changes):
        raise ValueError("Supply task fields and use board_id together with assignee_id.")
    return changes


UpdateTask = Annotated[TaskChanges, AfterValidator(validate_task_changes)]


class CreateTaskData(CreateTask, total=False):
    assignee_email: NormalizedEmail | None


class UpdateTaskData(TaskChanges, total=False):
    assignee_email: NormalizedEmail | None


class PlacementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID
    board_id: UUID
    column_id: UUID
    position: int


class TaskResponse(CardTask):
    placements: list[PlacementResponse] = Field(default_factory=list)


class WebTaskResponse(TaskResponse):
    is_author: bool


class SearchResult(BaseModel):
    items: list[TaskResponse]
    limit: int
    offset: int
    has_more: bool
