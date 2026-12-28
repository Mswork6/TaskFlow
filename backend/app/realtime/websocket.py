from asyncio import timeout
from time import time

from fastapi import APIRouter, WebSocket

from app.core.config import get_settings
from app.core.security import SESSION_COOKIE, read_web_session
from app.database import SessionLocal
from app.models import User
from app.realtime import connections

router = APIRouter()


@router.websocket("/ws")
async def notifications(socket: WebSocket) -> None:
    settings = get_settings()
    if (
        socket.headers.getlist("origin") != [settings.app_origin]
        or "authorization" in socket.headers
        or socket.scope["query_string"]
    ):
        await socket.close(code=1008)
        return
    token = socket.cookies.get(SESSION_COOKIE)
    web_session = read_web_session(token, settings) if token else None
    if web_session is None:
        await socket.close(code=1008)
        return
    # Track the handshake before yielding so logout can close it by session ID.
    connection = connections.Connection(socket, web_session)
    connections.add(connection)
    try:
        async with SessionLocal() as session:
            exists = await session.get(User, web_session.user_id) is not None
        if not exists:
            await connections.close(connection)
            return
        if not await connections.accept(connection):
            return
        async with timeout(max(0, web_session.expires_at - time())):
            while (await socket.receive())["type"] != "websocket.disconnect":
                pass
    except TimeoutError:
        await connections.close(connection)
    finally:
        connections.discard(connection)
