from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import NotRequired, TypedDict

ColumnName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ColumnPosition = Annotated[int, Field(ge=0)]


class CreateColumn(TypedDict):
    __pydantic_config__ = ConfigDict(extra="forbid", strict=True)

    name: ColumnName
    position: NotRequired[ColumnPosition]


class ColumnChanges(TypedDict, total=False):
    __pydantic_config__ = ConfigDict(
        extra="forbid", strict=True, json_schema_extra={"minProperties": 1}
    )

    name: ColumnName
    position: ColumnPosition


def require_column_change(changes: ColumnChanges) -> ColumnChanges:
    if not changes:
        raise ValueError("Supply a name or a position.")
    return changes


UpdateColumn = Annotated[ColumnChanges, AfterValidator(require_column_change)]


class ColumnResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    board_id: UUID
    name: str
    position: int
