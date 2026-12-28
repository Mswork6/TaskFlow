from asyncio import Lock, gather, timeout
from dataclasses import dataclass, field
from time import time
from uuid import UUID

from starlette.websockets import WebSocket

from app.core.security import WebSession


@dataclass(eq=False)
class Connection:
    socket: WebSocket
    session: WebSession
    lock: Lock = field(default_factory=Lock)
    accepted: bool = False


connections: dict[UUID, set[Connection]] = {}


def add(connection: Connection) -> None:
    connections.setdefault(connection.session.user_id, set()).add(connection)


def discard(connection: Connection) -> None:
    user_id = connection.session.user_id
    sockets = connections.get(user_id)
    if sockets is not None:
        sockets.discard(connection)
        if not sockets:
            connections.pop(user_id, None)


async def _close_socket(connection: Connection, code: int) -> None:
    try:
        async with timeout(0.5):
            await connection.socket.close(code)
    except Exception:
        pass


async def accept(connection: Connection) -> bool:
    async with connection.lock:
        if connection not in connections.get(connection.session.user_id, ()):
            return False
        if connection.session.expires_at <= time():
            discard(connection)
            await _close_socket(connection, 1008)
            return False
        async with timeout(0.5):
            await connection.socket.accept()
        connection.accepted = True
        return True


async def close(connection: Connection, code: int = 1008) -> None:
    async with connection.lock:
        if connection in connections.get(connection.session.user_id, ()):
            discard(connection)
            await _close_socket(connection, code)


async def close_session(session: WebSession) -> None:
    await gather(*(
        close(socket) for socket in tuple(connections.get(session.user_id, ()))
        if socket.session.session_id == session.session_id
    ))


async def send(user_ids: set[UUID], event: dict[str, str]) -> None:
    async def deliver(connection: Connection) -> None:
        if not connection.accepted:
            return
        async with connection.lock:
            if connection not in connections.get(connection.session.user_id, ()):
                return
            if connection.session.expires_at <= time():
                discard(connection)
                await _close_socket(connection, 1008)
                return
            try:
                async with timeout(0.5):
                    await connection.socket.send_json(event)
            except Exception:
                discard(connection)
                await _close_socket(connection, 1011)

    await gather(*(deliver(socket) for user_id in user_ids for socket in tuple(connections.get(user_id, ()))))
