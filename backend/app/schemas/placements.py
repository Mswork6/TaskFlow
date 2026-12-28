from typing import Annotated

from pydantic import ConfigDict, Field
from typing_extensions import NotRequired, TypedDict

from app.schemas.tasks import InputId

PlacementPosition = Annotated[int, Field(ge=0)]


class AddPlacement(TypedDict):
    __pydantic_config__ = ConfigDict(extra="forbid", strict=True)

    board_id: InputId
    column_id: InputId
    position: NotRequired[PlacementPosition]


class MovePlacement(TypedDict):
    __pydantic_config__ = ConfigDict(extra="forbid", strict=True)

    column_id: InputId
    position: PlacementPosition
