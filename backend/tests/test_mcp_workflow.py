from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.database import SessionLocal
from app.main import app
from app.mcp import tools as mcp_tools
from app.services.api_tokens import authenticate_api_token, revoke_api_token
from test_boards import BOARDS, create_board, invite, new_user
from test_columns import create_column
from test_mcp import MCP_PATH, TOKEN_PATH, issue_token
from test_placements import add
from test_tasks import TASKS, create_task


@asynccontextmanager
async def connect(origin, token):
    async with (
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), headers={"Authorization": f"Bearer {token}"},
        ) as wire,
        streamable_http_client(origin + MCP_PATH, http_client=wire) as (reader, writer, _),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        yield session


async def call(session, name, **data):
    result = await session.call_tool(name, data)
    assert not result.isError, result.content
    return result.structuredContent


async def error(session, name, **data):
    result = await session.call_tool(name, data)
    assert result.isError and result.structuredContent is None
    return result.content[0].text


def test_mcp_workflow_assigns_by_email_and_id_and_matches_rest(client, new_user):
    owner, owner_headers = new_user()
    member, member_headers = new_user()
    outsider, _ = new_user()
    board = create_board(client, owner_headers)
    empty = create_board(client, owner_headers, "personal", "Empty")
    todo = create_column(client, board, owner_headers, "To do")
    done = create_column(client, board, owner_headers, "Done")
    assert invite(client, board, member, owner_headers).status_code == 201
    token = issue_token(client, owner_headers)
    origin = str(client.base_url).rstrip("/")

    async def workflow():
        async with (
            connect(origin, token) as mcp,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=origin,
                headers={"Authorization": f"Bearer {token}"},
            ) as rest,
        ):
            listed = await call(mcp, "list_boards")
            assert listed["boards"] == (await rest.get(BOARDS)).json()
            board_id = next(row["id"] for row in listed["boards"] if row["id"] == board["id"])
            columns = (await call(mcp, "list_columns", board_id=board_id))["columns"]
            assert columns == [todo, done]
            assert await call(mcp, "list_columns", board_id=empty["id"]) == {"columns": []}
            missing = await error(
                mcp, "create_task", title="Invalid", board_id=board_id, column_id=todo["id"],
                assignee_email="unknown@example.com",
            )
            other = await error(
                mcp, "create_task", title="Invalid", board_id=board_id, column_id=todo["id"],
                assignee_email=outsider["email"],
            )
            assert missing == other and missing.startswith("invalid_assignee:")
            assert (await error(
                mcp, "create_task", title="Invalid", board_id=board_id, column_id=todo["id"],
                assignee_email=member["email"], assignee_id=None,
            )).startswith("ambiguous_assignee:")
            created = await call(
                mcp, "create_task", title="Migrate data", description="Initial", board_id=board_id,
                column_id=todo["id"], assignee_email=f"  {member['email'].upper()}  ",
            )
            assert created["assignee_id"] == member["id"]
            task_id = created["id"]
            assert await call(mcp, "get_task", task_id=task_id) == (await rest.get(f"{TASKS}/{task_id}")).json()
            params = {"q": "MIGRATE", "board_id": board_id, "limit": 1, "offset": 0}
            found = await call(mcp, "search_tasks", **params)
            assert found == (await rest.get(TASKS, params=params)).json()
            assert found["items"] == [created] and not found["has_more"]
            updated = await call(
                mcp, "update_task", task_id=task_id, board_id=board_id,
                assignee_id=owner["id"], description="Updated",
            )
            assert updated["assignee_id"] == owner["id"] and updated["description"] == "Updated"
            edited = await call(mcp, "update_task", task_id=task_id, title="Renamed")
            assert edited["assignee_id"] == owner["id"]
            reassigned = await call(
                mcp, "update_task", task_id=task_id, board_id=board_id,
                assignee_email=f"  {member['email'].upper()}  ",
            )
            assert reassigned["assignee_id"] == member["id"]
            assert (await error(
                mcp, "update_task", task_id=task_id, board_id=board_id,
                assignee_email=None, assignee_id=owner["id"],
            )).startswith("ambiguous_assignee:")
            assert (await error(mcp, "update_task", task_id=task_id, assignee_email=None)).startswith(
                "invalid_task_changes:"
            )
            cleared = await call(mcp, "update_task", task_id=task_id, board_id=board_id, assignee_email=None)
            assert cleared["assignee_id"] is None
            card = await call(
                mcp, "move_task", placement_id=found["items"][0]["placements"][0]["id"],
                column_id=done["id"], position=0,
            )
            assert card["column_id"] == done["id"] and card["task_id"] == task_id
            final = (await rest.get(f"{TASKS}/{task_id}")).json()
            assert final == await call(mcp, "get_task", task_id=task_id)
            assert final["updated_at"] == cleared["updated_at"]
            assert final["placements"] == [card]
            own_inbox = await call(mcp, "create_task", title="Private inbox")
            assert own_inbox["is_inbox"] and own_inbox["placements"] == []

    client.portal.call(workflow)


def test_mcp_hides_inaccessible_data_and_rechecks_membership(client, new_user):
    _, owner = new_user()
    member_user, member = new_user()
    _, outsider = new_user()
    board = create_board(client, owner)
    extra = create_board(client, owner)
    hidden = create_board(client, owner, "personal")
    first = create_column(client, board, owner, "Shared")
    another = create_column(client, extra, owner, "Other shared")
    hidden_column = create_column(client, hidden, owner, "Hidden")
    assert invite(client, board, member_user, owner).status_code == 201
    assert invite(client, extra, member_user, owner).status_code == 201
    task = create_task(client, owner, "Visible title", first)
    for column in (another, hidden_column):
        assert add(client, task, column, owner).status_code == 201
    private_task = create_task(client, owner, "Owner inbox")
    member_token = issue_token(client, member)
    outsider_token = issue_token(client, outsider)
    origin = str(client.base_url).rstrip("/")

    async def exercise():
        async with (
            connect(origin, member_token) as mcp,
            connect(origin, outsider_token) as unauthorized,
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin, headers=owner) as rest,
        ):
            assert len((await call(mcp, "list_boards"))["boards"]) == 2
            result = await call(mcp, "search_tasks", q="visible", limit=1)
            assert len(result["items"]) == 1 and not result["has_more"]
            visible = result["items"][0]
            assert {card["board_id"] for card in visible["placements"]} == {board["id"], extra["id"]}
            for session, task_id in ((mcp, private_task["id"]), (unauthorized, task["id"])):
                assert (await error(session, "get_task", task_id=task_id)).startswith("task_not_found:")
            assert (await call(unauthorized, "list_boards")) == {"boards": []}
            assert (await error(mcp, "list_columns", board_id=hidden["id"])).startswith("board_not_found:")
            assert (await error(mcp, "search_tasks", board_id=hidden["id"])).startswith("board_not_found:")
            assert (await error(mcp, "move_task", placement_id=task["placements"][0]["id"],
                                column_id=another["id"], position=0)).startswith("column_not_found:")
            assert (await call(mcp, "update_task", task_id=task["id"], title="Member edit"))["title"] == "Member edit"
            for group in (board, extra):
                assert (await rest.delete(f"{BOARDS}/{group['id']}/members/{member_user['id']}")).status_code == 204
            assert (await error(mcp, "get_task", task_id=task["id"])).startswith("task_not_found:")
            assert (await error(mcp, "update_task", task_id=task["id"], title="Denied")).startswith("task_not_found:")
            assert (await error(mcp, "move_task", placement_id=task["placements"][0]["id"],
                                column_id=first["id"], position=0)).startswith("placement_not_found:")
            assert (await call(mcp, "search_tasks", q="member edit"))["items"] == []
            for name in ("delete_task", "add_placement", "create_board", "create_column", "invite_member", "issue_api_token"):
                assert await error(mcp, name) == "Unknown tool."
            invalid = await error(mcp, "create_task", title={"secret": "do-not-echo"}, user_id=str(uuid4()))
            assert invalid == "validation_error: Tool arguments are invalid."

    client.portal.call(exercise)


def test_mcp_mutation_rechecks_token_after_transport_authentication(client, new_user, monkeypatch):
    user, headers = new_user()
    origin = str(client.base_url).rstrip("/")
    token = issue_token(client, headers)
    task = create_task(client, headers, "Unchanged")

    async def revoke_then_check(session, value, *, for_mutation=False):
        assert for_mutation
        async with SessionLocal() as other_session:
            await revoke_api_token(other_session, UUID(user["id"]))
        return await authenticate_api_token(session, value, for_mutation=for_mutation)

    monkeypatch.setattr(mcp_tools, "authenticate_api_token", revoke_then_check)

    async def exercise():
        async with connect(origin, token) as mcp:
            result = await error(mcp, "update_task", task_id=task["id"], title="Must not apply")
            assert result.startswith("invalid_bearer_token:")

    client.portal.call(exercise)
    assert client.get(f"{TASKS}/{task['id']}", headers=headers).json()["title"] == "Unchanged"
