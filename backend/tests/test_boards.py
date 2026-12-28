from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.security import SESSION_COOKIE
from app.database import SessionLocal
from app.models import Column, Task, TaskPlacement

BOARDS = "/api/v1/boards"
TOKEN = "/api/v1/account/api-token"
SEED_TIME = datetime(2025, 1, 1, tzinfo=UTC)


@pytest.fixture
def new_user(client, csrf):
    def create():
        credentials = {"email": f"board-{uuid4()}@example.com", "password": "board-test-password"}
        registered = client.post("/api/v1/auth/register", json=credentials, headers=csrf)
        assert registered.status_code == 201
        login = client.post("/api/v1/auth/login", json=credentials, headers=csrf)
        assert login.status_code == 200
        headers = csrf | {"Cookie": f"{SESSION_COOKIE}={client.cookies[SESSION_COOKIE]}"}
        client.cookies.clear()
        return login.json(), headers

    return create


def create_board(client, headers, board_type="shared", name="Board"):
    response = client.post(BOARDS, json={"name": name, "type": board_type}, headers=headers)
    assert response.status_code == 201
    return response.json()


def invite(client, board, invitee, headers, **flags):
    return client.post(
        f"{BOARDS}/{board['id']}/members", json={"email": invitee["email"], **flags}, headers=headers
    )


def seed_task(client, boards, author, assignee):
    async def seed():
        async with SessionLocal() as session:
            task = Task(
                id=uuid4(), title="One shared task", is_inbox=False, created_by=UUID(author["id"]),
                assignee_id=UUID(assignee["id"]), updated_at=SEED_TIME,
            )
            session.add(task)
            await session.flush()
            for index, board in enumerate(boards):
                board_id = UUID(board["id"])
                column = Column(id=uuid4(), board_id=board_id, name="Work", position=0)
                session.add(column)
                await session.flush()
                session.add(TaskPlacement(
                    task_id=task.id, board_id=board_id, column_id=column.id, position=index,
                ))
            await session.commit()
            return task.id

    return client.portal.call(seed)


def task_state(client, task_id):
    async def read():
        async with SessionLocal() as session:
            task = await session.get(Task, task_id)
            placements = await session.scalars(
                select(TaskPlacement.board_id).where(TaskPlacement.task_id == task_id)
            )
            return task, {str(board_id) for board_id in placements}

    return client.portal.call(read)


def parallel(first, second):
    ready = Barrier(2, timeout=5)

    def run(operation):
        ready.wait()
        return operation()

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(run, operation) for operation in (first, second)]
        return sorted(job.result(timeout=10).status_code for job in jobs)


def test_board_visibility_and_owner_crud(client, new_user):
    owner, owner_headers = new_user()
    _, stranger_headers = new_user()
    personal = create_board(client, owner_headers, "personal", "  Private  ")
    shared = create_board(client, owner_headers, "shared")
    stranger = create_board(client, stranger_headers, "personal")
    assert personal["name"] == "Private"
    assert personal["owner_id"] == owner["id"] and personal["role"] == "owner"
    assert client.get(BOARDS, headers=owner_headers).json() == [personal, shared]
    assert client.get(BOARDS, headers=stranger_headers).json() == [stranger]
    direct = f"{BOARDS}/{personal['id']}"
    assert client.get(direct, headers=owner_headers).json() == personal | {"columns": []}
    unknown = client.get(f"{BOARDS}/{uuid4()}", headers=stranger_headers)
    for path in (direct, f"{BOARDS}/{shared['id']}"):
        hidden = client.get(path, headers=stranger_headers)
        assert hidden.status_code == unknown.status_code == 404 and hidden.json() == unknown.json()
        assert client.patch(path, json={"name": "Hidden"}, headers=stranger_headers).status_code == 404
        assert client.delete(path + "?confirm=true", headers=stranger_headers).status_code == 404
    assert client.patch(direct, json={"type": "shared"}, headers=owner_headers).status_code == 422
    assert client.patch(direct, json={"name": " "}, headers=owner_headers).status_code == 422
    renamed = client.patch(direct, json={"name": "Renamed"}, headers=owner_headers)
    assert renamed.status_code == 200 and renamed.json()["name"] == "Renamed"


def test_invitation_roles_and_immediate_access_loss(client, new_user):
    owner, owner_headers = new_user()
    member, member_headers = new_user()
    missing = {"email": "unregistered@example.com"}
    board = create_board(client, owner_headers, "personal")
    path = f"{BOARDS}/{board['id']}"
    members = path + "/members"
    member_path = f"{members}/{member['id']}"
    owner_path = f"{members}/{owner['id']}"
    assert client.get(members, headers=member_headers).status_code == 404
    assert invite(client, board, missing, owner_headers, confirm_make_shared=True).status_code == 404
    assert invite(client, board, owner, owner_headers, confirm_make_shared=True).status_code == 409
    assert invite(client, board, member, owner_headers).json()["code"] == "make_shared_confirmation_required"
    assert client.get(path, headers=owner_headers).json()["type"] == "personal"
    assert client.get(members, headers=owner_headers).json() == {"owner": owner, "members": []}
    normalized = member | {"email": f"  {member['email'].upper()} "}
    added = invite(client, board, normalized, owner_headers, confirm_make_shared=True)
    assert added.status_code == 201 and added.json() == member
    detail = client.get(path, headers=member_headers).json()
    assert detail["type"] == "shared" and detail["role"] == "member"
    assert client.get(BOARDS, headers=member_headers).json() == [
        {key: value for key, value in detail.items() if key != "columns"}
    ]
    assert client.get(members, headers=member_headers).json() == {"owner": owner, "members": [member]}
    assert invite(client, board, member, owner_headers).status_code == 409
    assert invite(client, board, missing, member_headers).status_code == 403
    assert client.patch(path, json={"name": "Denied"}, headers=member_headers).status_code == 403
    assert client.delete(path + "?confirm=true", headers=member_headers).status_code == 403
    assert client.delete(owner_path, headers=member_headers).status_code == 403
    assert client.delete(owner_path, headers=owner_headers).status_code == 409
    assert client.delete(member_path, headers=owner_headers).status_code == 204
    assert client.get(path, headers=member_headers).status_code == 404
    assert client.get(members, headers=member_headers).status_code == 404
    assert client.get(BOARDS, headers=member_headers).json() == []
    assert invite(client, board, member, owner_headers).status_code == 201
    assert client.delete(member_path, headers=member_headers).status_code == 204
    assert client.get(path, headers=member_headers).status_code == 404


def test_concurrent_confirmed_invitations(client, new_user):
    _, owner_headers = new_user()
    member, _ = new_user()
    board = create_board(client, owner_headers, "personal")

    def add():
        return invite(client, board, member, owner_headers, confirm_make_shared=True)

    assert parallel(add, add) == [201, 409]
    members = client.get(f"{BOARDS}/{board['id']}/members", headers=owner_headers).json()
    assert members["members"] == [member]


def test_bearer_scope_and_membership_checked_on_every_request(client, new_user):
    _, owner_headers = new_user()
    member, member_headers = new_user()
    personal = create_board(client, owner_headers, "personal")
    shared = create_board(client, owner_headers)
    assert invite(client, shared, member, owner_headers).status_code == 201
    token = client.post(TOKEN, headers=member_headers).json()["token"]
    bearer = {"Authorization": f"Bearer {token}"}
    path = f"{BOARDS}/{shared['id']}"
    assert [board["id"] for board in client.get(BOARDS, headers=bearer).json()] == [shared["id"]]
    assert client.get(path, headers=bearer).status_code == 200
    assert client.get(f"{BOARDS}/{personal['id']}", headers=bearer).status_code == 404
    for method, target, data in (
        ("POST", BOARDS, {"name": "Denied", "type": "shared"}),
        ("PATCH", path, {"name": "Denied"}), ("DELETE", path + "?confirm=true", None),
        ("GET", path + "/members", None), ("POST", path + "/members", {"email": member["email"]}),
        ("DELETE", path + f"/members/{member['id']}", None),
    ):
        assert client.request(
            method, target, json=data, headers=member_headers | bearer
        ).status_code == 403
    assert client.delete(path + f"/members/{member['id']}", headers=owner_headers).status_code == 204
    assert client.get(path, headers=bearer).status_code == 404
    assert client.get(BOARDS, headers=bearer).json() == []
    assert client.get(BOARDS).status_code == 401


def test_board_deletion_preserves_hidden_placement_and_removes_last_task(client, new_user):
    owner, owner_headers = new_user()
    other, other_headers = new_user()
    first = create_board(client, owner_headers)
    hidden = create_board(client, other_headers, "personal")
    retained = seed_task(client, [first, hidden], owner, owner)
    last = seed_task(client, [first], owner, owner)
    path = f"{BOARDS}/{first['id']}"
    detail = client.get(path, headers=owner_headers)
    assert detail.status_code == 200
    assert hidden["id"] not in detail.text
    cards = [card for column in detail.json()["columns"] for card in column["cards"]]
    assert {card["task_id"] for card in cards} == {str(retained), str(last)}
    assert all(card["task"]["assignee"] == owner for card in cards)
    assert client.delete(path, headers=owner_headers).status_code == 400
    assert client.delete(path + "?confirm=false", headers=owner_headers).status_code == 400
    assert task_state(client, last)[1] == {first["id"]}
    assert client.delete(path + "?confirm=true", headers=owner_headers).status_code == 204
    task, remaining = task_state(client, retained)
    assert task is not None and task.assignee_id is None and task.updated_at > SEED_TIME
    assert remaining == {hidden["id"]}
    assert task_state(client, last) == (None, set())
    assert client.get(path, headers=owner_headers).status_code == 404
    assert client.get(f"{BOARDS}/{hidden['id']}", headers=other_headers).status_code == 200


def test_assignee_is_preserved_until_last_access_is_lost(client, new_user):
    _, owner_headers = new_user()
    member, member_headers = new_user()
    first = create_board(client, owner_headers)
    second = create_board(client, owner_headers)
    for board in (first, second):
        assert invite(client, board, member, owner_headers).status_code == 201
    task_id = seed_task(client, [first, second], member, member)
    assert client.delete(
        f"{BOARDS}/{first['id']}/members/{member['id']}", headers=owner_headers
    ).status_code == 204
    task, _ = task_state(client, task_id)
    assert task.assignee_id == UUID(member["id"]) and task.updated_at == SEED_TIME
    assert client.delete(
        f"{BOARDS}/{second['id']}/members/{member['id']}", headers=member_headers
    ).status_code == 204
    task, remaining = task_state(client, task_id)
    assert task.assignee_id is None and task.updated_at > SEED_TIME
    assert remaining == {first["id"], second["id"]}


def test_concurrent_member_removals_clear_assignment(client, new_user):
    owner, first_headers = new_user()
    _, second_headers = new_user()
    member, member_headers = new_user()
    first = create_board(client, first_headers)
    second = create_board(client, second_headers)
    assert invite(client, first, member, first_headers).status_code == 201
    assert invite(client, second, member, second_headers).status_code == 201
    task_id = seed_task(client, [first, second], owner, member)
    assert parallel(
        lambda: client.delete(f"{BOARDS}/{first['id']}/members/{member['id']}", headers=first_headers),
        lambda: client.delete(f"{BOARDS}/{second['id']}/members/{member['id']}", headers=second_headers),
    ) == [204, 204]
    task, remaining = task_state(client, task_id)
    assert task.assignee_id is None and task.updated_at > SEED_TIME
    assert remaining == {first["id"], second["id"]}
    assert client.get(BOARDS, headers=member_headers).json() == []


def test_concurrent_board_deletions_remove_task_after_both_placements(client, new_user):
    owner, first_headers = new_user()
    _, second_headers = new_user()
    first = create_board(client, first_headers)
    second = create_board(client, second_headers)
    task_id = seed_task(client, [first, second], owner, owner)
    assert parallel(
        lambda: client.delete(f"{BOARDS}/{first['id']}?confirm=true", headers=first_headers),
        lambda: client.delete(f"{BOARDS}/{second['id']}?confirm=true", headers=second_headers),
    ) == [204, 204]
    assert task_state(client, task_id) == (None, set())
