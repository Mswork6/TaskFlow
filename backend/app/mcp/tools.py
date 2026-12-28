from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from logging import getLogger
from typing import Annotated, Any
from uuid import UUID

from mcp.server import Server
from mcp.shared.exceptions import McpError
from mcp.types import INVALID_PARAMS, CallToolResult, ErrorData, TextContent, Tool, ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request
from typing_extensions import TypedDict

from app.core.errors import ApiError
from app.core.security import parse_bearer_token
from app.database import SessionLocal
from app.schemas.boards import BoardSummary
from app.schemas.columns import ColumnResponse
from app.schemas.tasks import CreateTaskData, InputId, PlacementResponse, SearchResult, TaskResponse, UpdateTaskData
from app.services import boards, columns, placements, task_queries, tasks
from app.services.api_tokens import authenticate_api_token

logger = getLogger(__name__)


class NoArgs(TypedDict):
    __pydantic_config__ = ConfigDict(extra="forbid", strict=True)


class BoardArgs(NoArgs):
    board_id: InputId


class TaskArgs(NoArgs):
    task_id: InputId


class SearchArgs(NoArgs, total=False):
    q: str
    board_id: InputId
    limit: Annotated[int, Field(ge=1, le=100)]
    offset: Annotated[int, Field(ge=0)]


class UpdateArgs(UpdateTaskData):
    task_id: InputId


class MoveArgs(NoArgs):
    placement_id: InputId
    column_id: InputId
    position: Annotated[int, Field(ge=0)]


class BoardList(BaseModel):
    boards: list[BoardSummary]


class ColumnList(BaseModel):
    columns: list[ColumnResponse]


async def list_boards(session: AsyncSession, user_id: UUID, _: NoArgs) -> BoardList:
    return BoardList(boards=[
        BoardSummary.from_board(board, user_id) for board in await boards.list_boards(session, user_id)
    ])


async def list_columns(session: AsyncSession, user_id: UUID, data: BoardArgs) -> ColumnList:
    rows = await columns.list_columns(session, data["board_id"], user_id)
    return ColumnList(columns=[ColumnResponse.model_validate(row) for row in rows])


async def search_tasks(session: AsyncSession, user_id: UUID, data: SearchArgs) -> SearchResult:
    return await task_queries.search_tasks(
        session, user_id, query=data.get("q"), board_id=data.get("board_id"),
        limit=data.get("limit", 50), offset=data.get("offset", 0),
    )


async def get_task(session: AsyncSession, user_id: UUID, data: TaskArgs) -> TaskResponse:
    return await task_queries.get_task(session, data["task_id"], user_id)


async def create_task(session: AsyncSession, user_id: UUID, data: CreateTaskData) -> TaskResponse:
    return await tasks.create_task(session, user_id, data)


async def update_task(session: AsyncSession, user_id: UUID, data: UpdateArgs) -> TaskResponse:
    changes = {key: value for key, value in data.items() if key != "task_id"}
    return await tasks.update_task(session, data["task_id"], user_id, changes)


async def move_task(session: AsyncSession, user_id: UUID, data: MoveArgs) -> PlacementResponse:
    placement = await placements.move_placement(
        session, data["placement_id"], user_id, column_id=data["column_id"], position=data["position"],
    )
    return PlacementResponse.model_validate(placement)


ARGUMENT_DESCRIPTIONS = {
    "board_id": "Board ID from list_boards. With an assignment, use an accessible shared board.",
    "column_id": "Column ID from list_columns for the specified board or the placement's current board.",
    "task_id": "Task ID from search_tasks or create_task.",
    "placement_id": "Placement ID from get_task or search_tasks for the card on the desired board.",
    "position": "Zero-based position in the destination column.",
    "q": "Case-insensitive literal substring of the title or description. Omit to list tasks.",
    "limit": "Page size from 1 to 100. Defaults to 50.",
    "offset": "Number of unique tasks to skip. Defaults to 0.",
    "title": "Nonblank task title.",
    "description": "Task description. Null clears it.",
    "priority": "One of low, medium, high, or null to clear.",
    "due_date": "Calendar date YYYY-MM-DD or null to clear.",
    "assignee_email": "Shared-board owner or member email. Use instead of assignee_id; null clears assignment.",
    "assignee_id": "Shared-board owner or member ID. Use instead of assignee_email; null clears assignment.",
}


@dataclass(frozen=True)
class ToolHandler:
    definition: Tool
    arguments: TypeAdapter[Any]
    run: Callable[[AsyncSession, UUID, Any], Awaitable[BaseModel]]
    mutates: bool


def _tool(handler, arguments, output, description: str, *, mutates: bool = False) -> ToolHandler:
    adapter = TypeAdapter(arguments)
    schema = adapter.json_schema()
    for name, field in schema.get("properties", {}).items():
        field["description"] = ARGUMENT_DESCRIPTIONS[name]
    if "assignee_email" in schema.get("properties", {}):
        schema["not"] = {"required": ["assignee_email", "assignee_id"]}
    return ToolHandler(
        Tool(
            name=handler.__name__, description=description, inputSchema=schema,
            outputSchema=output.model_json_schema(),
            annotations=ToolAnnotations(readOnlyHint=not mutates),
        ),
        adapter, handler, mutates,
    )


TOOLS = {
    tool.definition.name: tool for tool in (
        _tool(list_boards, NoArgs, BoardList, "List the boards you can access and discover board IDs."),
        _tool(list_columns, BoardArgs, ColumnList, "List columns of an accessible board in display order."),
        _tool(search_tasks, SearchArgs, SearchResult,
              "Search unique tasks in your inbox and accessible boards. Filter by board and paginate."),
        _tool(get_task, TaskArgs, TaskResponse, "Read a task and its accessible placements."),
        _tool(create_task, CreateTaskData, TaskResponse,
              "Create a task in your inbox, or pass both board_id and column_id to create it in a column.",
              mutates=True),
        _tool(update_task, UpdateArgs, TaskResponse,
              "Edit supplied task fields. Use board_id of an accessible shared placement to change the assignee.",
              mutates=True),
        _tool(move_task, MoveArgs, PlacementResponse,
              "Move one existing card by placement_id within its current board.",
              mutates=True),
    )
}


def _error(code: str, message: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=f"{code}: {message}")], isError=True)


def create_mcp_server() -> Server:
    server = Server("TaskFlow")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return [handler.definition for handler in TOOLS.values()]

    # SDK validation can include raw argument values in an error. Validate here and return a safe message.
    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any] | CallToolResult:
        handler = TOOLS.get(name)
        if handler is None:
            raise McpError(ErrorData(code=INVALID_PARAMS, message="Unknown tool."))
        try:
            data = handler.arguments.validate_python(arguments)
            request: Request = server.request_context.request
            token = parse_bearer_token(request.headers.getlist("authorization"))
            async with SessionLocal() as session:
                # Hold the token lock through the same transaction as the mutation.
                actor = await authenticate_api_token(session, token, for_mutation=handler.mutates) if token else None
                if actor is None:
                    return _error("invalid_bearer_token", "A valid API token is required.")
                result = await handler.run(session, actor.id, data)
                return result.model_dump(mode="json")
        except ValidationError:
            return _error("validation_error", "Tool arguments are invalid.")
        except ApiError as error:
            return _error(error.body.code, error.body.message)
        except Exception as error:
            logger.error("MCP tool failed (%s)", type(error).__name__)
            return _error("internal_error", "Internal server error.")

    return server
