from asyncio import TaskGroup, get_running_loop, sleep, timeout
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select, text

from app.database import SessionLocal
from app.main import app
from app.services import placements
from app.services.board_access import lock_boards
from app.services.board_members import remove_member
from app.services.boards import delete_board
from app.services.columns import delete_column
from app.services.placement_integrity import lock_task_graph
from test_boards import BOARDS, TOKEN, create_board, invite, new_user, parallel, task_state
from test_columns import create_column
from test_tasks import INBOX, TASKS, create_task

PLACEMENTS = "/api/v1/placements"


def add(client, task, column, headers, **fields):
    return client.post(f"{TASKS}/{task['id']}/placements", headers=headers, json={
        "board_id": column["board_id"], "column_id": column["id"], **fields,
    })


def move(client, card, column, headers, position=0):
    response = client.patch(f"{PLACEMENTS}/{card['id']}", headers=headers, json={
        "column_id": column["id"], "position": position,
    })
    assert response.status_code == 200, response.text
    return response.json()


def remove(client, card, headers):
    return client.delete(f"{PLACEMENTS}/{card['id']}?confirm=true", headers=headers)


def cards_in(client, column, headers):
    detail = client.get(f"{BOARDS}/{column['board_id']}", headers=headers)
    assert detail.status_code == 200
    return next(group["cards"] for group in detail.json()["columns"] if group["id"] == column["id"])


@pytest.mark.parametrize("removal", ["column", "card", "board"])
def test_roadmap_sprint_full_rest_scenario(client, new_user, removal):
    _, headers = new_user()
    roadmap = create_board(client, headers, name="Роадмап")
    sprint = create_board(client, headers, name="Спринт")
    planned, progress, released = [
        create_column(client, roadmap, headers, name) for name in ("Запланировано", "В процессе", "В релизе")
    ]
    todo, working, review, done = [
        create_column(client, sprint, headers, name)
        for name in ("К выполнению", "В работе", "Проверка", "Готово")
    ]
    task = create_task(client, headers, "Новая возможность", planned)
    task_url = f"{TASKS}/{task['id']}"
    roadmap_card = task["placements"][0]
    assert cards_in(client, todo, headers) == []
    roadmap_card = move(client, roadmap_card, progress, headers)
    added = add(client, task, todo, headers)
    assert added.status_code == 201
    sprint_card = added.json()
    assert sprint_card["task_id"] == task["id"]
    for stage in (working, review, done):
        sprint_card = move(client, sprint_card, stage, headers)
        assert cards_in(client, progress, headers)[0]["id"] == roadmap_card["id"]
        assert client.get(task_url, headers=headers).json()["updated_at"] == task["updated_at"]
    roadmap_card = move(client, roadmap_card, released, headers)
    assert cards_in(client, done, headers)[0]["id"] == sprint_card["id"]
    amended = client.patch(task_url, json={"title": "Возможность готова", "description": "Готово"}, headers=headers)
    assert amended.status_code == 200
    for column in (released, done):
        current = cards_in(client, column, headers)[0]["task"]
        assert current["id"] == task["id"] and current["title"] == "Возможность готова"
        assert current["description"] == "Готово"
    if removal == "column":
        removed = client.delete(f"/api/v1/columns/{done['id']}?confirm=true", headers=headers)
    elif removal == "card":
        removed = remove(client, sprint_card, headers)
    else:
        removed = client.delete(f"{BOARDS}/{sprint['id']}?confirm=true", headers=headers)
    assert removed.status_code == 204
    assert client.get(task_url, headers=headers).json()["placements"] == [roadmap_card]
    assert client.delete(f"/api/v1/columns/{released['id']}?confirm=true", headers=headers).status_code == 204
    assert client.get(task_url, headers=headers).status_code == 404


def test_distribute_inbox_authorship_and_duplicate_placement(client, new_user):
    _, owner = new_user()
    member_user, member = new_user()
    board = create_board(client, owner)
    column = create_column(client, board, owner, "Target")
    other = create_column(client, create_board(client, owner), owner, "Other")
    assert invite(client, board, member_user, owner).status_code == 201
    existing = create_task(client, owner, "Existing", column)
    task = create_task(client, owner, "Inbox")
    assert add(client, task, column, member).status_code == 404
    assert add(client, task, column, owner, position=5).status_code == 409
    assert [entry["id"] for entry in client.get(INBOX, headers=owner).json()] == [task["id"]]
    placed = add(client, task, column, owner, position=0)
    assert placed.status_code == 201 and placed.json()["task_id"] == task["id"]
    assert client.get(INBOX, headers=owner).json() == []
    distributed = client.get(f"{TASKS}/{task['id']}", headers=owner).json()
    assert not distributed["is_inbox"] and distributed["updated_at"] > task["updated_at"]
    assert distributed["created_at"] == task["created_at"]
    assert [card["task_id"] for card in cards_in(client, column, owner)] == [task["id"], existing["id"]]
    assert add(client, task, column, owner).json()["code"] == "placement_already_exists"
    member_target = create_column(client, create_board(client, member), member, "Member target")
    assert add(client, task, member_target, member).status_code == 403
    unrelated = client.post(f"{TASKS}/{task['id']}/placements", headers=owner, json={
        "board_id": board["id"], "column_id": other["id"],
    })
    assert unrelated.status_code == 404
    authored = create_task(client, member, "Soon inaccessible", column)
    assert client.delete(f"{BOARDS}/{board['id']}/members/{member_user['id']}", headers=owner).status_code == 204
    assert add(client, authored, member_target, member).status_code == 404


def test_ordering_and_move_scope(client, new_user):
    _, headers = new_user()
    board = create_board(client, headers)
    first = create_column(client, board, headers, "First")
    second = create_column(client, board, headers, "Second")
    other = create_column(client, create_board(client, headers), headers, "Other")
    a = create_task(client, headers, "A", first)
    b = create_task(client, headers, "B", first)
    c = create_task(client, headers, "C", second)
    copied = add(client, b, other, headers)
    assert copied.status_code == 201
    outside = copied.json()
    card = b["placements"][0]
    invalid = client.patch(f"{PLACEMENTS}/{card['id']}", headers=headers, json={
        "column_id": other["id"], "position": 0,
    })
    assert invalid.status_code == 404
    for value, status in ((10, 409), (-1, 422), (None, 422), ("0", 422)):
        assert client.patch(f"{PLACEMENTS}/{card['id']}", headers=headers, json={
            "column_id": second["id"], "position": value,
        }).status_code == status

    def order(column):
        return [(item["task_id"], item["position"]) for item in cards_in(client, column, headers)]

    card = move(client, card, first, headers, 0)
    assert order(first) == [(b["id"], 0), (a["id"], 1)]
    card = move(client, card, second, headers, 0)
    assert order(first) == [(a["id"], 0)]
    assert order(second) == [(b["id"], 0), (c["id"], 1)]
    current = client.get(f"{TASKS}/{b['id']}", headers=headers).json()
    assert outside in current["placements"] and current["updated_at"] == b["updated_at"]
    assert remove(client, card, headers).status_code == 204
    assert order(second) == [(c["id"], 0)] and order(other) == [(b["id"], 0)]
    assert remove(client, outside, headers).status_code == 204
    assert client.get(f"{TASKS}/{b['id']}", headers=headers).status_code == 404
    assert task_state(client, UUID(b["id"])) == (None, set())


@pytest.mark.parametrize("keeps_assignment", [True, False])
def test_member_removal_preserves_hidden_placement_and_rechecks_assignment(client, new_user, keeps_assignment):
    owner_user, owner = new_user()
    member_user, member = new_user()
    shared = create_board(client, owner)
    hidden = create_board(client, owner, "personal")
    visible_column = create_column(client, shared, owner, "Visible")
    target_column = create_column(client, shared, owner, "Member can move")
    hidden_column = create_column(client, hidden, owner, "Hidden")
    assert invite(client, shared, member_user, owner).status_code == 201
    assignee = owner_user if keeps_assignment else member_user
    task = create_task(client, owner, "Both boards", visible_column, assignee_id=assignee["id"])
    assert add(client, task, hidden_column, owner).status_code == 201
    assert client.get(f"{BOARDS}/{hidden['id']}", headers=member).status_code == 404
    moved = move(client, task["placements"][0], target_column, member)
    assert cards_in(client, visible_column, owner) == []
    assert remove(client, moved, member).status_code == 204
    assert client.get(f"{TASKS}/{task['id']}", headers=member).status_code == 404
    stored, board_ids = task_state(client, UUID(task["id"]))
    assert board_ids == {hidden["id"]}
    assert stored.assignee_id == (UUID(assignee["id"]) if keeps_assignment else None)
    hidden_card = cards_in(client, hidden_column, owner)[0]
    assert hidden_card["task_id"] == task["id"]


def test_placement_channel_csrf_and_confirmation(client, new_user):
    _, owner = new_user()
    _, outsider = new_user()
    first = create_column(client, create_board(client, owner), owner, "First")
    target = create_column(client, create_board(client, owner), owner, "Target")
    task = create_task(client, owner, "Card", first)
    card = task["placements"][0]
    card_url = f"{PLACEMENTS}/{card['id']}"
    add_url = f"{TASKS}/{task['id']}/placements"
    token = client.post(TOKEN, headers=owner).json()["token"]
    bearer = {"Authorization": f"Bearer {token}"}
    data = {"column_id": first["id"], "position": 0}
    assert move(client, card, first, bearer) == card
    assert add(client, task, target, bearer | owner).status_code == 403
    assert remove(client, card, bearer | owner).status_code == 403
    assert client.patch(card_url, json=data, headers=outsider).status_code == 404
    assert remove(client, card, outsider).status_code == 404
    assert client.patch(f"{PLACEMENTS}/{uuid4()}", json=data, headers=outsider).json() == client.patch(
        card_url, json=data, headers=outsider,
    ).json()
    assert client.delete(card_url + "?confirm=false", headers=owner).status_code == 400
    assert client.delete(card_url, headers=owner).status_code == 400
    for method, url, body in (
        ("POST", add_url, {"board_id": target["board_id"], "column_id": target["id"]}),
        ("PATCH", card_url, data), ("DELETE", card_url + "?confirm=true", None),
    ):
        for name in ("Origin", "X-Requested-With"):
            no_csrf = {key: value for key, value in owner.items() if key != name}
            response = client.request(method, url, headers=no_csrf, json=body)
            assert response.status_code == 403 and response.json()["code"] == "csrf_failed"
    assert client.patch(card_url, headers=owner, json={**data, "board_id": target["board_id"]}).status_code == 422
    assert client.delete(TOKEN, headers=owner).status_code == 204
    assert client.patch(card_url, json=data, headers=bearer).status_code == 401


def test_concurrent_duplicate_add_and_last_placement_removal(client, new_user):
    _, headers = new_user()
    first = create_column(client, create_board(client, headers), headers, "First")
    second = create_column(client, create_board(client, headers), headers, "Second")
    task = create_task(client, headers, "Concurrent add", first)
    assert parallel(
        lambda: add(client, task, second, headers), lambda: add(client, task, second, headers)
    ) == [201, 409]
    assert len(cards_in(client, second, headers)) == 1
    competing = create_task(client, headers, "Add or remove", first)
    result = parallel(
        lambda: add(client, competing, second, headers),
        lambda: remove(client, competing["placements"][0], headers),
    )
    current = client.get(f"{TASKS}/{competing['id']}", headers=headers)
    if result == [201, 204]:
        assert [card["board_id"] for card in current.json()["placements"]] == [second["board_id"]]
    else:
        assert result == [204, 404] and current.status_code == 404


def test_concurrent_full_and_card_deletion(client, new_user):
    _, headers = new_user()
    first = create_column(client, create_board(client, headers), headers, "First")
    second = create_column(client, create_board(client, headers), headers, "Second")
    task = create_task(client, headers, "Concurrent delete", first)
    assert add(client, task, second, headers).status_code == 201
    result = parallel(
        lambda: client.delete(f"{TASKS}/{task['id']}?confirm=true", headers=headers),
        lambda: remove(client, task["placements"][0], headers),
    )
    assert result in ([204, 204], [204, 404])
    assert task_state(client, UUID(task["id"])) == (None, set())


def test_concurrent_moves_use_current_order(client, new_user):
    _, headers = new_user()
    column = create_column(client, create_board(client, headers), headers, "Race")
    a, b, c = [create_task(client, headers, title, column) for title in ("A", "B", "C")]

    def relocate(task, position):
        card_id = task["placements"][0]["id"]
        return client.patch(f"{PLACEMENTS}/{card_id}", headers=headers, json={
            "column_id": column["id"], "position": position,
        })

    assert parallel(lambda: relocate(c, 0), lambda: relocate(a, 1)) == [200, 200]
    cards = cards_in(client, column, headers)
    assert [card["position"] for card in cards] == [0, 1, 2]
    assert [card["task_id"] for card in cards] in (
        [c["id"], a["id"], b["id"]], [c["id"], b["id"], a["id"]],
    )
    assert {card["task_id"]: card["task"]["updated_at"] for card in cards} == {
        task["id"]: task["updated_at"] for task in (a, b, c)
    }


@pytest.mark.parametrize("concurrent_change", ["membership", "source_column", "board"])
def test_waiting_move_rechecks_authorization_and_existence(client, new_user, monkeypatch, concurrent_change):
    owner_user, owner = new_user()
    member_user, member = new_user()
    board = create_board(client, owner)
    first = create_column(client, board, owner, "First")
    second = create_column(client, board, owner, "Second")
    assert invite(client, board, member_user, owner).status_code == 201
    card = create_task(client, owner, "Racing move", first)["placements"][0]
    token = client.post(TOKEN, headers=member).json()["token"]
    board_id, owner_id, member_id = map(UUID, (board["id"], owner_user["id"], member_user["id"]))

    async def race():
        request_pid = get_running_loop().create_future()

        async def observe_graph_lock(session, *args, **kwargs):
            request_pid.set_result(await session.scalar(select(func.pg_backend_pid())))
            return await lock_task_graph(session, *args, **kwargs)

        monkeypatch.setattr(placements, "lock_task_graph", observe_graph_lock)
        async with (
            timeout(10), SessionLocal() as session,
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=str(client.base_url)) as http,
        ):
            await lock_boards(session, {board_id})
            blocker = await session.scalar(select(func.pg_backend_pid()))
            async with TaskGroup() as group:
                pending = group.create_task(http.patch(f"{PLACEMENTS}/{card['id']}", json={
                    "column_id": second["id"], "position": 0,
                }, headers={"Authorization": f"Bearer {token}"}))
                waiting = await request_pid
                while not await session.scalar(text(
                    "SELECT :blocker = ANY(pg_blocking_pids(:waiting))"
                ), {"blocker": blocker, "waiting": waiting}):
                    assert not pending.done()
                    await sleep(0.01)
                if concurrent_change == "membership":
                    await remove_member(session, board_id, owner_id, member_id)
                elif concurrent_change == "source_column":
                    await delete_column(session, UUID(first["id"]), owner_id, confirmed=True)
                else:
                    await delete_board(session, board_id, owner_id, confirmed=True)
            assert pending.result().status_code == 404

    client.portal.call(race)
    if concurrent_change == "membership":
        assert cards_in(client, first, owner)[0]["id"] == card["id"]
        assert cards_in(client, second, owner) == []
    else:
        assert task_state(client, UUID(card["task_id"])) == (None, set())
