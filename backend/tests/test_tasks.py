from asyncio import TaskGroup, get_running_loop, sleep, timeout
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select, text, update

from app.database import SessionLocal
from app.main import app
from app.models import Task, TaskPlacement
from app.services import task_queries, tasks
from app.services.board_access import lock_boards
from app.services.board_members import remove_member
from app.services.boards import delete_board
from app.services.columns import delete_column
from test_boards import BOARDS, TOKEN, create_board, invite, new_user, parallel, task_state
from test_columns import create_column

TASKS = "/api/v1/tasks"
INBOX = "/api/v1/inbox"


def create_task(client, headers, title, column=None, **fields):
    body = {"title": title, **fields}
    if column:
        body |= {"board_id": column["board_id"], "column_id": column["id"]}
    response = client.post(TASKS, json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def attach_for_test(client, task, column):
    async def attach():
        async with SessionLocal() as session:
            position = await session.scalar(
                select(func.count()).select_from(TaskPlacement)
                .where(TaskPlacement.column_id == UUID(column["id"]))
            )
            session.add(TaskPlacement(
                task_id=UUID(task["id"]), board_id=UUID(column["board_id"]),
                column_id=UUID(column["id"]), position=position,
            ))
            await session.commit()

    client.portal.call(attach)


def test_inbox_crud_patch_validation_and_isolation(client, new_user):
    owner, headers = new_user()
    _, outsider = new_user()
    created = create_task(
        client, headers, "  My task  ", description="Notes", priority="medium", due_date="2027-01-02"
    )
    url = f"{TASKS}/{created['id']}"
    assert created["title"] == "My task" and created["created_by"] == owner["id"]
    assert created["is_inbox"] and created["placements"] == []
    assert created["created_at"] == created["updated_at"]
    assert client.get(INBOX, headers=headers).json() == [created]
    assert client.get(url, headers=headers).json()["is_author"] is True
    assert client.get(INBOX, headers=outsider).json() == []
    assert client.get(TASKS, headers=outsider).json()["items"] == []
    assert client.get(url, headers=outsider).status_code == 404
    assert client.patch(url, json={"title": "Other"}, headers=outsider).status_code == 404
    assert client.delete(url + "?confirm=true", headers=outsider).status_code == 404
    for fields in ({}, {"title": ""}, {"title": None}, {"priority": "invalid"},
                   {"due_date": "2027-01-02T01:00:00Z"}, {"due_date": 1800000000},
                   {"is_inbox": False}, {"position": 1}, {"created_by": owner["id"]},
                   {"assignee_id": None}, {"board_id": str(uuid4())}):
        assert client.patch(url, json=fields, headers=headers).status_code == 422
    for fields in ({}, {"title": "  "}, {"title": "Missing column", "board_id": str(uuid4())},
                   {"title": "Inbox", "assignee_id": owner["id"]}, {"title": "Date", "due_date": "2027-02-30"}):
        assert client.post(TASKS, json=fields, headers=headers).status_code == 422
    changed = client.patch(url, json={"title": "Renamed", "priority": None, "due_date": None}, headers=headers)
    assert changed.status_code == 200
    task = changed.json()
    assert task["description"] == "Notes" and task["priority"] is None and task["due_date"] is None
    assert task["id"] == created["id"] and task["created_at"] == created["created_at"]
    assert task["updated_at"] > created["updated_at"]
    cleared = client.patch(url, json={"description": None}, headers=headers)
    assert cleared.status_code == 200 and cleared.json()["description"] is None
    assert client.delete(url, headers=headers).status_code == 400
    assert client.delete(url + "?confirm=true", headers=headers).status_code == 204
    assert client.get(url, headers=headers).status_code == 404


def test_board_creation_assignment_and_column_belonging(client, new_user):
    owner, headers = new_user()
    member, participant = new_user()
    outsider, outside = new_user()
    shared = create_board(client, headers)
    personal = create_board(client, headers, "personal")
    shared_column = create_column(client, shared, headers, "Shared")
    private_column = create_column(client, personal, headers, "Private")
    assert invite(client, shared, member, headers).status_code == 201
    for body, actor, expected in (
        ({"board_id": shared["id"], "column_id": private_column["id"]}, headers, 404),
        ({"board_id": personal["id"], "column_id": private_column["id"]}, participant, 404),
        ({"board_id": personal["id"], "column_id": private_column["id"], "assignee_id": owner["id"]}, headers, 422),
        ({"board_id": shared["id"], "column_id": shared_column["id"], "assignee_id": outsider["id"]}, headers, 422),
    ):
        response = client.post(TASKS, json={"title": "Rejected", **body}, headers=actor)
        assert response.status_code == expected
    first = create_task(client, participant, "First", shared_column, assignee_id=owner["id"])
    second = create_task(client, headers, "Second", shared_column, assignee_id=member["id"])
    assert not first["is_inbox"] and first["assignee_id"] == owner["id"]
    assert [first["placements"][0]["position"], second["placements"][0]["position"]] == [0, 1]
    assert client.get(INBOX, headers=participant).json() == []
    assert client.get(f"{TASKS}/{first['id']}", headers=outside).status_code == 404


def test_shared_attributes_visibility_and_assignment_after_membership_changes(client, new_user):
    owner, headers = new_user()
    member, participant = new_user()
    _, hidden_owner = new_user()
    shared = create_board(client, headers)
    personal = create_board(client, headers, "personal")
    hidden = create_board(client, hidden_owner)
    first = create_column(client, shared, headers, "First")
    second = create_column(client, personal, headers, "Second")
    third = create_column(client, hidden, hidden_owner, "Hidden")
    assert invite(client, shared, member, headers).status_code == 201
    created = create_task(client, headers, "Shared work", first, assignee_id=member["id"])
    attach_for_test(client, created, second)
    attach_for_test(client, created, third)
    url = f"{TASKS}/{created['id']}"
    visible = client.get(url, headers=participant).json()
    assert [card["board_id"] for card in visible["placements"]] == [shared["id"]]
    assert visible["assignee_id"] == member["id"] and visible["assignee"] == member
    assert client.delete(url + "?confirm=true", headers=participant).status_code == 403
    assert client.delete(url + "?confirm=true", headers=headers).json() == client.delete(
        url + "?confirm=true", headers=participant
    ).json()
    assert client.patch(
        url, json={"assignee_id": owner["id"], "board_id": personal["id"]}, headers=headers
    ).status_code == 422
    changed = client.patch(
        url, json={"description": "From member", "assignee_id": owner["id"], "board_id": shared["id"]},
        headers=participant,
    )
    assert changed.status_code == 200 and changed.json()["assignee_id"] == owner["id"]
    for board, actor in ((shared, headers), (hidden, hidden_owner)):
        detail = client.get(f"{BOARDS}/{board['id']}", headers=actor).json()
        task = detail["columns"][0]["cards"][0]["task"]
        assert task["description"] == "From member" and task["assignee_id"] == owner["id"]
    cleared = client.patch(
        url, json={"assignee_id": None, "board_id": shared["id"]}, headers=participant
    )
    assert cleared.status_code == 200 and cleared.json()["assignee_id"] is None
    assert client.patch(
        url, json={"assignee_id": owner["id"], "board_id": shared["id"]}, headers=headers
    ).status_code == 200
    assert client.delete(
        f"{BOARDS}/{shared['id']}?confirm=true", headers=headers
    ).status_code == 204
    assert client.get(url, headers=participant).status_code == 404
    assert client.patch(url, json={"title": "Via private"}, headers=headers).status_code == 200
    private_view = client.get(url, headers=headers).json()
    assert private_view["assignee_id"] is None and private_view["assignee"] is None
    assert client.get(url, headers=hidden_owner).json()["assignee_id"] == owner["id"]
    assert client.delete(f"{BOARDS}/{personal['id']}?confirm=true", headers=headers).status_code == 204
    assert client.get(url, headers=headers).status_code == 404
    assert client.get(url, headers=hidden_owner).json()["assignee_id"] is None


def test_search_unique_pages_filter_and_literal_match(client, new_user):
    _, headers = new_user()
    _, other = new_user()
    first = create_board(client, headers)
    second = create_board(client, headers)
    hidden = create_board(client, other)
    col1 = create_column(client, first, headers, "First")
    col2 = create_column(client, second, headers, "Second")
    col3 = create_column(client, hidden, other, "Hidden")
    inbox = create_task(client, headers, "Inbox percent %_")
    multi = create_task(client, headers, "Multi", col1, description="pErCeNt %_")
    attach_for_test(client, multi, col2)
    attach_for_test(client, multi, col3)
    last = create_task(client, headers, "Percent only", col1)
    create_task(client, other, "Percent hidden", col3)
    first_page = client.get(TASKS, params={"q": "PERCENT", "limit": 2}, headers=headers).json()
    assert [item["id"] for item in first_page["items"]] == [last["id"], multi["id"]]
    assert first_page["has_more"] and first_page["limit"] == 2 and first_page["offset"] == 0
    assert {card["board_id"] for card in first_page["items"][1]["placements"]} == {first["id"], second["id"]}
    second_page = client.get(TASKS, params={"q": "percent", "limit": 2, "offset": 2}, headers=headers).json()
    assert [item["id"] for item in second_page["items"]] == [inbox["id"]]
    assert not second_page["has_more"]
    literal = client.get(TASKS, params={"q": "%_"}, headers=headers).json()
    assert [item["id"] for item in literal["items"]] == [multi["id"], inbox["id"]]
    filtered = client.get(TASKS, params={"board_id": second["id"]}, headers=headers).json()
    assert [item["id"] for item in filtered["items"]] == [multi["id"]]
    assert filtered["limit"] == 50 and filtered["offset"] == 0
    assert client.get(TASKS, params={"board_id": hidden["id"]}, headers=headers).status_code == 404
    for params in ({"limit": 101}, {"limit": 0}, {"offset": -1}):
        assert client.get(TASKS, params=params, headers=headers).status_code == 422

    task_ids = [UUID(task["id"]) for task in (inbox, multi, last)]

    async def tie_timestamps():
        async with SessionLocal() as session:
            await session.execute(update(Task).where(Task.id.in_(task_ids)).values(updated_at=func.now()))
            await session.commit()

    client.portal.call(tie_timestamps)
    tied = client.get(TASKS, params={"q": "percent"}, headers=headers).json()
    assert [item["id"] for item in tied["items"]] == [str(task_id) for task_id in sorted(task_ids)]


@pytest.mark.parametrize("detail", [True, False], ids=["detail", "search"])
def test_stale_distributed_task_candidate_is_revoked_before_hydration(
    client, new_user, monkeypatch, detail
):
    owner, owner_headers = new_user()
    member, member_headers = new_user()
    board = create_board(client, owner_headers)
    column = create_column(client, board, owner_headers, "Private after revocation")
    assert invite(client, board, member, owner_headers).status_code == 201
    survivor = create_task(client, member_headers, "Member inbox")
    hidden = create_task(
        client, owner_headers, "Formerly visible task", column,
        description="Formerly visible details", assignee_id=owner["id"],
    )
    original = task_queries._read_tasks
    resumed = False

    async def hydrate_after_revocation(session, user_id, task_ids, **options):
        nonlocal resumed
        cached_ids = list(await session.scalars(task_ids))
        assert UUID(hidden["id"]) in cached_ids
        if not detail:
            assert cached_ids == [UUID(hidden["id"]), UUID(survivor["id"])]
        async with SessionLocal() as other_session:
            await remove_member(other_session, UUID(board["id"]), UUID(owner["id"]), UUID(member["id"]))
        resumed = True
        return await original(session, user_id, select(Task.id).where(Task.id.in_(cached_ids)), **options)

    monkeypatch.setattr(task_queries, "_read_tasks", hydrate_after_revocation)
    if detail:
        response = client.get(f"{TASKS}/{hidden['id']}", headers=member_headers)
        assert response.status_code == 404
        assert response.json()["code"] == "task_not_found"
    else:
        response = client.get(TASKS, params={"limit": 1}, headers=member_headers)
        assert response.status_code == 200
        assert response.json() == {"items": [survivor], "limit": 1, "offset": 0, "has_more": False}
    assert resumed
    for value in (hidden["id"], hidden["title"], hidden["description"], owner["id"], owner["email"]):
        assert value not in response.text


def test_pagination_recalculates_page_and_has_more_when_membership_changes(client, new_user, monkeypatch):
    owner, owner_headers = new_user()
    member, member_headers = new_user()
    board = create_board(client, owner_headers)
    column = create_column(client, board, owner_headers, "Formerly visible")
    assert invite(client, board, member, owner_headers).status_code == 201
    older = create_task(client, member_headers, "Older inbox item")
    newer = create_task(client, member_headers, "Newer inbox item")
    hidden = create_task(client, owner_headers, "Revoked before paging", column)
    original = task_queries._read_tasks
    revoked = False

    async def revoke_before_statement(session, user_id, task_ids):
        nonlocal revoked
        if not revoked:
            assert list(await session.scalars(task_ids)) == [UUID(hidden["id"]), UUID(newer["id"])]
            async with SessionLocal() as other_session:
                await remove_member(other_session, UUID(board["id"]), UUID(owner["id"]), UUID(member["id"]))
            revoked = True
        # Preserve the SELECT rather than materializing IDs, as the production path does.
        return await original(session, user_id, task_ids)

    monkeypatch.setattr(task_queries, "_read_tasks", revoke_before_statement)
    first = client.get(TASKS, params={"limit": 1}, headers=member_headers)
    assert first.status_code == 200 and revoked
    assert first.json() == {"items": [newer], "limit": 1, "offset": 0, "has_more": True}
    second = client.get(TASKS, params={"limit": 1, "offset": 1}, headers=member_headers)
    assert second.status_code == 200
    assert second.json() == {"items": [older], "limit": 1, "offset": 1, "has_more": False}


def test_full_delete_compacts_both_columns_and_keeps_other_tasks(client, new_user):
    _, headers = new_user()
    first = create_column(client, create_board(client, headers), headers, "First")
    second = create_column(client, create_board(client, headers), headers, "Second")
    a = create_task(client, headers, "A", first)
    task = create_task(client, headers, "Delete", first)
    attach_for_test(client, task, second)
    b = create_task(client, headers, "B", first)
    c = create_task(client, headers, "C", second)
    url = f"{TASKS}/{task['id']}"
    assert client.delete(url, headers=headers).status_code == 400
    assert client.delete(url + "?confirm=true", headers=headers).status_code == 204
    assert task_state(client, UUID(task["id"])) == (None, set())
    for saved, position in ((a, 0), (b, 1), (c, 0)):
        result = client.get(f"{TASKS}/{saved['id']}", headers=headers).json()
        assert result["placements"][0]["position"] == position
        assert result["updated_at"] == saved["updated_at"]


def test_web_task_details_expose_only_the_current_viewers_authorship(client, new_user):
    _, author = new_user()
    member, participant = new_user()
    _, outside = new_user()
    personal = create_board(client, author, "personal")
    personal_column = create_column(client, personal, author, "Personal")
    task = create_task(client, author, "Personal authorship", personal_column)
    url = f"{TASKS}/{task['id']}"
    result = client.get(url, headers=author).json()
    assert result["is_author"] is True and result["created_by"] is None
    assert "is_author" not in client.get(TASKS, headers=author).json()["items"][0]
    assert client.get(url, headers=outside).status_code == 404
    token = client.post(TOKEN, headers=author).json()["token"]
    bearer = client.get(url, headers={"Authorization": f"Bearer {token}"}).json()
    assert "is_author" not in bearer and bearer["created_by"] is None

    shared = create_board(client, author)
    shared_column = create_column(client, shared, author, "Shared")
    assert invite(client, shared, member, author).status_code == 201
    added = client.post(url + "/placements", headers=author, json={
        "board_id": shared["id"], "column_id": shared_column["id"],
    })
    assert added.status_code == 201
    result = client.get(url, headers=participant).json()
    assert result["is_author"] is False
    assert [placement["board_id"] for placement in result["placements"]] == [shared["id"]]


def test_bearer_allowlist_and_cookie_csrf(client, new_user):
    _, headers = new_user()
    token = client.post(TOKEN, headers=headers).json()["token"]
    bearer = {"Authorization": f"Bearer {token}"}
    task = create_task(client, bearer, "Via token")
    url = f"{TASKS}/{task['id']}"
    assert client.get(url, headers=bearer).status_code == 200
    assert client.get(TASKS, headers=bearer).json()["items"][0]["id"] == task["id"]
    assert client.patch(url, json={"title": "Token edit"}, headers=bearer).status_code == 200
    assert client.get(INBOX, headers=bearer | headers).status_code == 403
    assert client.delete(url + "?confirm=true", headers=bearer | headers).status_code == 403
    broken_csrf = {key: value for key, value in headers.items() if key != "Origin"}
    assert client.post(TASKS, json={"title": "CSRF"}, headers=broken_csrf).status_code == 403
    assert client.patch(url, json={"title": "CSRF"}, headers=broken_csrf).status_code == 403
    assert client.delete(url + "?confirm=true", headers=broken_csrf).status_code == 403
    assert client.delete(TOKEN, headers=headers).status_code == 204
    assert client.get(url, headers=bearer).status_code == 401


def test_concurrent_creation_compacts_first_placements(client, new_user):
    _, headers = new_user()
    board = create_board(client, headers)
    column = create_column(client, board, headers, "Queue")

    def post(title):
        return client.post(TASKS, json={
            "title": title, "board_id": board["id"], "column_id": column["id"],
        }, headers=headers)

    assert parallel(lambda: post("A"), lambda: post("B")) == [201, 201]
    detail = client.get(f"{BOARDS}/{board['id']}", headers=headers).json()
    assert [card["position"] for card in detail["columns"][0]["cards"]] == [0, 1]


@pytest.mark.parametrize("concurrent_change", ["membership", "column", "board"])
def test_waiting_bearer_creation_rechecks_placement_context(client, new_user, monkeypatch, concurrent_change):
    owner, headers = new_user()
    member, participant = new_user()
    board = create_board(client, headers)
    column = create_column(client, board, headers, "Queue")
    assert invite(client, board, member, headers).status_code == 201
    token = client.post(TOKEN, headers=participant).json()["token"]
    board_id, owner_id, member_id = map(UUID, (board["id"], owner["id"], member["id"]))

    async def race():
        request_pid = get_running_loop().create_future()

        async def observe_board_lock(session, board_ids):
            request_pid.set_result(await session.scalar(select(func.pg_backend_pid())))
            return await lock_boards(session, board_ids)

        monkeypatch.setattr(tasks, "lock_boards", observe_board_lock)
        async with (
            timeout(10), SessionLocal() as session,
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=str(client.base_url)) as http,
        ):
            await lock_boards(session, {board_id})
            blocker = await session.scalar(select(func.pg_backend_pid()))
            async with TaskGroup() as group:
                pending = group.create_task(http.post(TASKS, json={
                    "title": "Must not appear", "board_id": board["id"], "column_id": column["id"],
                }, headers={"Authorization": f"Bearer {token}"}))
                waiting = await request_pid
                while not await session.scalar(text(
                    "SELECT :blocker = ANY(pg_blocking_pids(:waiting))"
                ), {"blocker": blocker, "waiting": waiting}):
                    assert not pending.done()
                    await sleep(0.01)
                if concurrent_change == "membership":
                    await remove_member(session, board_id, owner_id, member_id)
                elif concurrent_change == "column":
                    await delete_column(session, UUID(column["id"]), owner_id, confirmed=True)
                else:
                    await delete_board(session, board_id, owner_id, confirmed=True)
            assert pending.result().status_code == 404

    client.portal.call(race)
    assert client.get(TASKS, headers=headers).json()["items"] == []
