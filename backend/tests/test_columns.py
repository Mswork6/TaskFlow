from asyncio import TaskGroup, get_running_loop, sleep, timeout
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select, text

from app.database import SessionLocal
from app.main import app
from app.models import Task, TaskPlacement
from app.services import columns
from app.services.board_access import lock_boards
from app.services.board_members import remove_member
from app.services.boards import delete_board
from test_boards import BOARDS, SEED_TIME, TOKEN, create_board, invite, new_user, parallel, task_state

BASE = "/api/v1/columns"


def column_path(column):
    return f"{BASE}/{column['id']}"


def collection_path(board):
    return f"{BOARDS}/{board['id']}/columns"


def create_column(client, board, headers, name, **fields):
    response = client.post(collection_path(board), json={"name": name, **fields}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def board_order(client, board, headers):
    response = client.get(f"{BOARDS}/{board['id']}", headers=headers)
    assert response.status_code == 200
    return [(column["name"], column["position"]) for column in response.json()["columns"]]


def seed_placed_task(client, columns, author, assignee):
    async def seed():
        async with SessionLocal() as session:
            task = Task(
                id=uuid4(), title="Column deletion fixture", is_inbox=False,
                created_by=UUID(author["id"]), assignee_id=UUID(assignee["id"]),
                updated_at=SEED_TIME,
            )
            session.add(task)
            await session.flush()
            session.add_all([
                TaskPlacement(
                    task_id=task.id, board_id=UUID(column["board_id"]),
                    column_id=UUID(column["id"]), position=0,
                ) for column in columns
            ])
            await session.commit()
            return task.id

    return client.portal.call(seed)


def test_owner_and_member_create_and_reorder_columns(client, new_user):
    _, owner = new_user()
    member_user, member = new_user()
    board = create_board(client, owner)
    other = create_board(client, owner, "personal")
    create_column(client, other, owner, "Unchanged")
    assert invite(client, board, member_user, owner).status_code == 201
    first = create_column(client, board, owner, "  First  ")
    second = create_column(client, board, member, "Second")
    middle = create_column(client, board, member, "Middle", position=1)
    assert first == {"id": first["id"], "name": "First", "board_id": board["id"], "position": 0}
    assert second["position"] == middle["position"] == 1
    assert board_order(client, board, owner) == [("First", 0), ("Middle", 1), ("Second", 2)]
    rename = client.patch(column_path(first), json={"name": "Renamed"}, headers=member)
    assert rename.status_code == 200 and rename.json()["name"] == "Renamed"
    move = client.patch(column_path(second), json={"position": 0}, headers=owner)
    assert move.status_code == 200 and move.json()["position"] == 0
    change = client.patch(column_path(middle), json={"name": "Both", "position": 1}, headers=member)
    assert change.status_code == 200 and change.json() == middle | {"name": "Both", "position": 1}
    assert board_order(client, board, owner) == [("Second", 0), ("Both", 1), ("Renamed", 2)]
    assert client.delete(column_path(middle) + "?confirm=true", headers=member).status_code == 204
    assert board_order(client, board, owner) == [("Second", 0), ("Renamed", 1)]
    assert board_order(client, other, owner) == [("Unchanged", 0)]


def test_invalid_input_and_out_of_range_position_are_atomic(client, new_user):
    _, owner = new_user()
    board = create_board(client, owner)
    column = create_column(client, board, owner, "Initial")
    for data in ({}, {"name": ""}, {"name": "  "}, {"name": None}, {"name": 4}):
        assert client.post(collection_path(board), json=data, headers=owner).status_code == 422
    for position in (-1, "0", 0.5, True, None):
        assert client.post(
            collection_path(board), json={"name": "New", "position": position}, headers=owner
        ).status_code == 422
        assert client.patch(column_path(column), json={"position": position}, headers=owner).status_code == 422
    for data in ({}, {"name": None}, {"name": " "}, {"board_id": str(uuid4())}):
        assert client.patch(column_path(column), json=data, headers=owner).status_code == 422
    for method, path, data in (
        ("POST", collection_path(board), {"name": "New", "position": 2}),
        ("PATCH", column_path(column), {"name": "Should roll back", "position": 1}),
    ):
        result = client.request(method, path, json=data, headers=owner)
        assert result.status_code == 409 and result.json()["code"] == "column_position_out_of_range"
    assert board_order(client, board, owner) == [("Initial", 0)]


def test_column_operations_hide_closed_boards_and_stop_after_membership_ends(client, new_user):
    _, owner = new_user()
    member_user, member = new_user()
    _, stranger = new_user()
    board = create_board(client, owner)
    personal = create_board(client, owner, "personal")
    column = create_column(client, board, owner, "Shared")
    private = create_column(client, personal, owner, "Private")
    assert invite(client, board, member_user, owner).status_code == 201

    def assert_hidden(target_board, target_column, headers):
        assert client.post(
            collection_path(target_board), json={"name": "Denied"}, headers=headers
        ).status_code == 404
        hidden = client.patch(column_path(target_column), json={"name": "Denied"}, headers=headers)
        unknown = client.patch(f"{BASE}/{uuid4()}", json={"name": "Denied"}, headers=headers)
        assert hidden.status_code == unknown.status_code == 404 and hidden.json() == unknown.json()
        assert client.delete(column_path(target_column) + "?confirm=true", headers=headers).status_code == 404

    assert_hidden(board, column, stranger)
    assert_hidden(personal, private, member)
    member_path = f"{BOARDS}/{board['id']}/members/{member_user['id']}"
    assert client.delete(member_path, headers=owner).status_code == 204
    assert_hidden(board, column, member)
    assert invite(client, board, member_user, owner).status_code == 201
    assert client.delete(member_path, headers=member).status_code == 204
    assert_hidden(board, column, member)


def test_columns_require_cookie_csrf_and_confirmation(client, new_user):
    _, owner = new_user()
    board = create_board(client, owner)
    column = create_column(client, board, owner, "Initial")
    token = client.post(TOKEN, headers=owner).json()["token"]
    for method, path, data in (
        ("POST", collection_path(board), {"name": "Denied"}),
        ("PATCH", column_path(column), {"name": "Denied"}),
        ("DELETE", column_path(column) + "?confirm=true", None),
    ):
        assert client.request(method, path, json=data).status_code == 401
        bearer = owner | {"Authorization": f"Bearer {token}"}
        assert client.request(method, path, json=data, headers=bearer).status_code == 403
        for header in ("Origin", "X-Requested-With"):
            without = {key: value for key, value in owner.items() if key != header}
            refused = client.request(method, path, json=data, headers=without)
            assert refused.status_code == 403 and refused.json()["code"] == "csrf_failed"
    for query in ("", "?confirm=false"):
        assert client.delete(column_path(column) + query, headers=owner).status_code == 400
    assert board_order(client, board, owner) == [("Initial", 0)]
    assert client.delete(column_path(column) + "?confirm=true", headers=owner).status_code == 204
    assert board_order(client, board, owner) == []


def test_delete_column_reconciles_tasks_and_assignments_across_hidden_boards(client, new_user):
    author, owner = new_user()
    assignee, assignee_headers = new_user()
    visitor, member = new_user()
    board = create_board(client, owner)
    assert invite(client, board, assignee, owner).status_code == 201
    assert invite(client, board, visitor, owner).status_code == 201
    accessible_to_assignee = create_board(client, assignee_headers, "personal")
    inaccessible_to_assignee = create_board(client, owner, "personal")
    hidden_owned = create_column(client, accessible_to_assignee, assignee_headers, "Hidden owned")
    hidden_unowned = create_column(client, inaccessible_to_assignee, owner, "Hidden unowned")
    removed = create_column(client, board, member, "Remove")
    untouched = create_column(client, board, member, "Keep")
    keep_assignment = seed_placed_task(client, [removed, hidden_owned], author, assignee)
    clear_assignment = seed_placed_task(client, [removed, hidden_unowned], author, assignee)
    delete_task = seed_placed_task(client, [removed], author, assignee)
    keep_task = seed_placed_task(client, [untouched], author, assignee)
    assert client.delete(column_path(removed) + "?confirm=true", headers=member).status_code == 204
    kept, boards = task_state(client, keep_assignment)
    assert boards == {accessible_to_assignee["id"]}
    assert kept.assignee_id == UUID(assignee["id"]) and kept.updated_at == SEED_TIME
    cleared, boards = task_state(client, clear_assignment)
    assert boards == {inaccessible_to_assignee["id"]}
    assert cleared.assignee_id is None and cleared.updated_at > SEED_TIME
    assert task_state(client, delete_task) == (None, set())
    unaffected, boards = task_state(client, keep_task)
    assert boards == {board["id"]} and unaffected.assignee_id == UUID(assignee["id"])
    assert board_order(client, board, owner) == [("Keep", 0)]
    assert board_order(client, accessible_to_assignee, assignee_headers) == [("Hidden owned", 0)]


def test_concurrent_creates_move_and_delete_keep_positions_dense(client, new_user):
    _, owner = new_user()
    board = create_board(client, owner)
    first = create_column(client, board, owner, "Original")

    def insert(name):
        return client.post(collection_path(board), json={"name": name, "position": 0}, headers=owner)

    assert parallel(lambda: insert("One"), lambda: insert("Two")) == [201, 201]
    detail = client.get(f"{BOARDS}/{board['id']}", headers=owner).json()
    target = next(column for column in detail["columns"] if column["name"] == "One")
    assert parallel(
        lambda: client.patch(column_path(target), json={"position": 1}, headers=owner),
        lambda: client.delete(column_path(first) + "?confirm=true", headers=owner),
    ) == [200, 204]
    assert board_order(client, board, owner) == [("Two", 0), ("One", 1)]


def test_concurrent_column_deletions_remove_task_only_after_last_placement(client, new_user):
    owner_user, owner = new_user()
    _, other = new_user()
    first = create_column(client, create_board(client, owner), owner, "First")
    second = create_column(client, create_board(client, other), other, "Second")
    task_id = seed_placed_task(client, [first, second], owner_user, owner_user)
    assert parallel(
        lambda: client.delete(column_path(first) + "?confirm=true", headers=owner),
        lambda: client.delete(column_path(second) + "?confirm=true", headers=other),
    ) == [204, 204]
    assert task_state(client, task_id) == (None, set())


@pytest.mark.parametrize("concurrent_change", ["exclude", "delete_board"])
def test_waiting_column_operation_rechecks_access_and_existence(
    client, new_user, concurrent_change, monkeypatch
):
    owner_user, owner = new_user()
    member_user, member = new_user()
    board = create_board(client, owner)
    column = create_column(client, board, owner, "Initial")
    assert invite(client, board, member_user, owner).status_code == 201
    board_id, owner_id, member_id = map(UUID, (board["id"], owner_user["id"], member_user["id"]))

    async def race():
        request_pid = get_running_loop().create_future()

        async def observe_board_lock(session, board_ids):
            request_pid.set_result(await session.scalar(select(func.pg_backend_pid())))
            return await lock_boards(session, board_ids)

        monkeypatch.setattr(columns, "lock_boards", observe_board_lock)
        async with (
            timeout(10), SessionLocal() as session,
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=str(client.base_url)) as http,
        ):
            await lock_boards(session, {board_id})
            backend_pid = await session.scalar(select(func.pg_backend_pid()))
            async with TaskGroup() as concurrent:
                pending = concurrent.create_task(http.patch(
                    column_path(column), json={"name": "Must not apply"}, headers=member
                ))
                waiting_pid = await request_pid
                while not await session.scalar(text(
                    "SELECT :blocker = ANY(pg_blocking_pids(:waiting))"
                ), {"blocker": backend_pid, "waiting": waiting_pid}):
                    assert not pending.done()
                    await sleep(0.01)
                if concurrent_change == "exclude":
                    await remove_member(session, board_id, owner_id, member_id)
                else:
                    await delete_board(session, board_id, owner_id, confirmed=True)
            assert pending.result().status_code == 404

    client.portal.call(race)
    if concurrent_change == "exclude":
        assert board_order(client, board, owner) == [("Initial", 0)]
    else:
        assert client.get(f"{BOARDS}/{board['id']}", headers=owner).status_code == 404
