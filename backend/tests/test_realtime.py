import json
from asyncio import Event, TaskGroup, timeout
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, datetime, timedelta
from threading import Event as ThreadEvent
from uuid import uuid4

import anyio
import httpx
import jwt
import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocket, WebSocketDisconnect

from app.main import app
from app.core.config import get_settings
from app.core.security import SESSION_COOKIE
from app.realtime import connections, events as broker
from app.realtime import websocket as websocket_route
from test_boards import BOARDS, create_board, invite, new_user
from test_columns import create_column
from test_mcp import issue_token
from test_mcp_workflow import call, connect
from test_placements import add, move, remove
from test_tasks import TASKS, create_task

LISTS = {"type": "boards.changed"}
INBOX = {"type": "inbox.changed"}


def board_event(board):
    return {"type": "board.changed", "board_id": board["id"]}


def receive(socket, wait=2):
    async def message():
        with anyio.fail_after(wait):
            return await socket._send_rx.receive()

    return socket.portal.call(message)


def events(socket, *expected):
    actual = [json.loads(receive(socket)["text"]) for _ in expected]
    assert sorted(actual, key=str) == sorted(expected, key=str)


def silent(socket):
    with pytest.raises(TimeoutError):
        receive(socket, wait=0.05)


def jwt_header(user_id, seconds):
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": user_id, "jti": str(uuid4()), "iat": now, "exp": now + timedelta(seconds=seconds)},
        get_settings().jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    return f"{SESSION_COOKIE}={token}"


def test_socket_authentication_expiry_logout_and_cleanup(client, new_user):
    user, headers = new_user()
    _, independent = new_user()
    token = issue_token(client, headers)
    for path, denied_headers in (
        ("/ws", {"Origin": headers["Origin"]}),
        ("/ws", headers | {"Origin": "https://untrusted.example"}),
        ("/ws", {key: value for key, value in headers.items() if key != "Origin"}),
        ("/ws", headers | {"Authorization": f"Bearer {token}"}),
        ("/ws?token=test-placeholder", headers),
        ("/ws", headers | {"Cookie": f"{SESSION_COOKIE}=bad"}),
        ("/ws", headers | {"Cookie": jwt_header(user["id"], -1)}),
        ("/ws", headers | {"Cookie": jwt_header(str(uuid4()), 10)}),
    ):
        with pytest.raises(WebSocketDisconnect) as denied, client.websocket_connect(path, headers=denied_headers):
            pytest.fail("Handshake accepted invalid credentials")
        assert denied.value.code == 1008
    with client.websocket_connect("/ws", headers=headers | {"Cookie": jwt_header(user["id"], 2)}) as expiring:
        assert receive(expiring, wait=4)["code"] == 1008
    with (
        client.websocket_connect("/ws", headers=headers) as first,
        client.websocket_connect("/ws", headers=headers) as second,
        client.websocket_connect("/ws", headers=independent) as other,
    ):
        first.send_json({"subscribe": str(uuid4())})
        silent(first)
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
        assert receive(first)["code"] == receive(second)["code"] == 1008
        silent(other)
    assert not connections.connections


def test_logout_closes_pending_handshake_for_its_session_only(client, new_user, monkeypatch):
    user, headers = new_user()
    independent = headers | {"Cookie": jwt_header(user["id"], 120)}
    paused = ThreadEvent()
    resume = Event()
    session_factory = websocket_route.SessionLocal

    @asynccontextmanager
    async def pause_after_user_lookup():
        async with session_factory() as session:
            yield session
        paused.set()
        await resume.wait()

    def connect_pending():
        with pytest.raises(WebSocketDisconnect) as denied:
            with client.websocket_connect("/ws", headers=headers):
                pytest.fail("A handshake started before logout was accepted after logout")
        assert denied.value.code == 1008

    with (
        client.websocket_connect("/ws", headers=headers) as active,
        client.websocket_connect("/ws", headers=independent) as other,
        ThreadPoolExecutor(max_workers=1) as worker,
    ):
        monkeypatch.setattr(websocket_route, "SessionLocal", pause_after_user_lookup)
        handshake = worker.submit(connect_pending)
        try:
            assert paused.wait(timeout=5)
            assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
            assert receive(active)["code"] == 1008
        finally:
            client.portal.call(resume.set)
        handshake.result(timeout=5)
        create_board(client, independent, "personal")
        events(other, LISTS)
    assert not connections.connections


def test_private_board_and_inbox_are_isolated_across_connections(client, new_user):
    _, owner = new_user()
    _, other = new_user()
    with (
        client.websocket_connect("/ws", headers=owner) as first,
        client.websocket_connect("/ws", headers=owner) as second,
        client.websocket_connect("/ws", headers=other) as outsider,
    ):
        board = create_board(client, owner, "personal")
        for socket in (first, second):
            events(socket, LISTS)
        path = f"{BOARDS}/{board['id']}"
        assert client.patch(path, headers=owner, json={"name": "Renamed"}).status_code == 200
        for socket in (first, second):
            events(socket, LISTS, board_event(board))
        column = create_column(client, board, owner, "Queue")
        for socket in (first, second):
            events(socket, board_event(board))
        column_path = f"/api/v1/columns/{column['id']}"
        assert client.patch(column_path, headers=owner, json={"name": "Doing"}).status_code == 200
        for socket in (first, second):
            events(socket, board_event(board))
        task = create_task(client, owner, "Private inbox")
        for socket in (first, second):
            events(socket, INBOX)
        task_path = f"{TASKS}/{task['id']}"
        assert client.patch(task_path, headers=owner, json={"title": "Edited"}).status_code == 200
        for socket in (first, second):
            events(socket, INBOX)
        assert add(client, task, column, owner).status_code == 201
        for socket in (first, second):
            events(socket, INBOX, board_event(board))
        assert client.delete(column_path + "?confirm=true", headers=owner).status_code == 204
        for socket in (first, second):
            events(socket, board_event(board))
        inbox = create_task(client, owner, "To delete")
        for socket in (first, second):
            events(socket, INBOX)
        assert client.delete(f"{TASKS}/{inbox['id']}?confirm=true", headers=owner).status_code == 204
        for socket in (first, second):
            events(socket, INBOX)
            silent(socket)
        silent(outsider)


def test_visible_placement_changes_and_move_audiences(client, new_user):
    _, owner = new_user()
    reader_user, reader = new_user()
    both_user, both = new_user()
    first = create_board(client, owner)
    second = create_board(client, owner)
    assert invite(client, first, reader_user, owner).status_code == 201
    for board in (first, second):
        assert invite(client, board, both_user, owner).status_code == 201
    source = create_column(client, first, owner, "First")
    dest = create_column(client, second, owner, "Second")
    moved_to = create_column(client, second, owner, "Moved")
    with (
        client.websocket_connect("/ws", headers=reader) as first_only,
        client.websocket_connect("/ws", headers=both) as both_boards,
    ):
        task = create_task(client, owner, "Shared task", source)
        events(first_only, board_event(first))
        events(both_boards, board_event(first))
        card = add(client, task, dest, owner)
        assert card.status_code == 201
        events(both_boards, board_event(first), board_event(second))
        silent(first_only)
        moved = move(client, card.json(), moved_to, owner)
        events(both_boards, board_event(second))
        silent(first_only)
        assert client.patch(f"{TASKS}/{task['id']}", headers=both, json={"title": "Shared edit"}).status_code == 200
        events(first_only, board_event(first))
        events(both_boards, board_event(first), board_event(second))
        assert remove(client, moved, owner).status_code == 204
        events(both_boards, board_event(first), board_event(second))
        silent(first_only)
        assert client.delete(f"{TASKS}/{task['id']}?confirm=true", headers=owner).status_code == 204
        events(first_only, board_event(first))
        events(both_boards, board_event(first))


@pytest.mark.parametrize("action", ["exclude", "leave", "delete"])
def test_lost_access_is_neutral_and_assignee_change_is_shared(client, new_user, action):
    _, owner = new_user()
    member_user, member = new_user()
    observer_user, observer = new_user()
    first = create_board(client, owner)
    second = create_board(client, owner)
    assert invite(client, second, observer_user, owner).status_code == 201
    source = create_column(client, first, owner, "First")
    dest = create_column(client, second, owner, "Second")
    with (
        client.websocket_connect("/ws", headers=owner) as owning,
        client.websocket_connect("/ws", headers=member) as losing,
        client.websocket_connect("/ws", headers=observer) as observing,
    ):
        assert invite(client, first, member_user, owner).status_code == 201
        events(owning, board_event(first))
        events(losing, LISTS, board_event(first))
        task = create_task(client, owner, "With assignee", source, assignee_id=member_user["id"])
        events(owning, board_event(first))
        events(losing, board_event(first))
        assert add(client, task, dest, owner).status_code == 201
        events(owning, board_event(first), board_event(second))
        events(observing, board_event(second))
        silent(losing)
        if action == "delete":
            assert client.delete(f"{BOARDS}/{first['id']}?confirm=true", headers=owner).status_code == 204
            events(owning, LISTS, board_event(second))
        else:
            member_path = f"{BOARDS}/{first['id']}/members/{member_user['id']}"
            assert client.delete(member_path, headers=member if action == "leave" else owner).status_code == 204
            events(owning, board_event(first), board_event(second))
        events(losing, LISTS)
        events(observing, board_event(second))
        assert client.get(f"{TASKS}/{task['id']}", headers=observer).json()["assignee_id"] is None
        if action != "delete":
            create_task(client, owner, "After losing access", source)
            events(owning, board_event(first))
        silent(losing)


def test_rollback_sends_nothing_and_failed_delivery_keeps_committed_change(client, new_user, monkeypatch):
    _, headers = new_user()
    with client.websocket_connect("/ws", headers=headers) as socket:
        async def fail_commit(_):
            raise RuntimeError("Test rollback")

        with monkeypatch.context() as patch:
            patch.setattr(AsyncSession, "commit", fail_commit)
            assert client.post(BOARDS, headers=headers, json={"name": "Rolled back", "type": "personal"}).status_code == 500
        assert client.get(BOARDS, headers=headers).json() == []
        silent(socket)

        async def fail_delivery(*_):
            raise RuntimeError("Test delivery failure")

        with monkeypatch.context() as patch:
            patch.setattr(connections, "send", fail_delivery)
            board = create_board(client, headers, "personal", "Committed")
        assert client.get(BOARDS, headers=headers).json() == [board]
        silent(socket)


def test_post_commit_dispatch_rechecks_membership_changed_by_concurrent_request(client, new_user, monkeypatch):
    _, owner = new_user()
    member_user, member = new_user()
    board = create_board(client, owner)
    assert invite(client, board, member_user, owner).status_code == 201
    column = create_column(client, board, owner, "Queue")
    origin = str(client.base_url).rstrip("/")
    with (
        client.websocket_connect("/ws", headers=owner) as owning,
        client.websocket_connect("/ws", headers=member) as losing,
    ):
        async def race():
            paused, resume = Event(), Event()
            actual_session = broker.SessionLocal

            @asynccontextmanager
            async def delay_first_dispatch():
                if not paused.is_set():
                    paused.set()
                    await resume.wait()
                async with actual_session() as session:
                    yield session

            monkeypatch.setattr(broker, "SessionLocal", delay_first_dispatch)
            async with (
                timeout(5), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as http,
                TaskGroup() as group,
            ):
                created = group.create_task(http.post(TASKS, headers=owner, json={
                    "title": "Already committed", "board_id": board["id"], "column_id": column["id"],
                }))
                await paused.wait()
                read = await http.get(f"{BOARDS}/{board['id']}", headers=member)
                assert read.json()["columns"][0]["cards"][0]["task"]["title"] == "Already committed"
                try:
                    removed = await http.delete(f"{BOARDS}/{board['id']}/members/{member_user['id']}", headers=owner)
                    assert removed.status_code == 204
                finally:
                    resume.set()
            assert created.result().status_code == 201

        client.portal.call(race)
        events(owning, board_event(board), board_event(board))
        events(losing, LISTS)
        silent(losing)


def test_socket_send_failure_drops_only_the_broken_connection(client, new_user, monkeypatch):
    _, headers = new_user()
    send_json = WebSocket.send_json

    async def fail_one_socket(socket, data, *args, **kwargs):
        if socket.headers.get("x-test-broken") == "yes":
            raise OSError("Simulated socket send failure")
        await send_json(socket, data, *args, **kwargs)

    monkeypatch.setattr(WebSocket, "send_json", fail_one_socket)
    with (
        client.websocket_connect("/ws", headers=headers | {"X-Test-Broken": "yes"}) as broken,
        client.websocket_connect("/ws", headers=headers) as healthy,
    ):
        task = create_task(client, headers, "Committed despite socket failure")
        assert receive(broken)["code"] == 1011
        events(healthy, INBOX)
        assert client.get(f"{TASKS}/{task['id']}", headers=headers).status_code == 200
        create_task(client, headers, "Further delivery")
        events(healthy, INBOX)


def test_mcp_mutations_notify_the_same_websocket_sessions(client, new_user):
    _, owner = new_user()
    member_user, member = new_user()
    board = create_board(client, owner)
    assert invite(client, board, member_user, owner).status_code == 201
    first = create_column(client, board, owner, "First")
    second = create_column(client, board, owner, "Second")
    token = issue_token(client, owner)
    origin = str(client.base_url).rstrip("/")
    with ExitStack() as stack:
        sockets = [stack.enter_context(client.websocket_connect("/ws", headers=headers)) for headers in (owner, member)]

        async def exercise():
            async with connect(origin, token) as session:
                task = await call(session, "create_task", title="MCP task", board_id=board["id"], column_id=first["id"])
                await call(session, "update_task", task_id=task["id"], title="Edited via MCP")
                await call(session, "move_task", placement_id=task["placements"][0]["id"], column_id=second["id"], position=0)

        client.portal.call(exercise)
        for socket in sockets:
            events(socket, board_event(board), board_event(board), board_event(board))
            silent(socket)
