from asyncio import TaskGroup, sleep, timeout
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text

from app.database import SessionLocal
from app.models import ApiToken, Task
from app.services import api_tokens

ACCOUNT = "/api/v1/account/api-token"
ME = "/api/v1/auth/me"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_token_lifecycle_and_bearer_authentication(client, csrf, signed_in):
    inactive = {"active": False, "created_at": None}
    assert client.get(ACCOUNT).json() == inactive
    assert client.post(f"{ACCOUNT}/rotate", headers=csrf).status_code == 409

    created = client.post(ACCOUNT, headers=csrf)
    assert created.status_code == 201
    assert created.headers["cache-control"] == "no-store"
    assert set(created.json()) == {"active", "created_at", "token"}
    old = created.json()["token"]
    assert len(old) == 43
    state = client.get(ACCOUNT)
    assert state.json() == {"active": True, "created_at": created.json()["created_at"]}
    duplicate = client.post(ACCOUNT, headers=csrf)
    assert duplicate.status_code == 409
    assert old not in state.text and old not in duplicate.text

    async def identify(value):
        async with SessionLocal() as session:
            user = await api_tokens.authenticate_api_token(session, value)
            return str(user.id) if user else None

    assert client.portal.call(identify, old) == signed_in["id"]
    assert client.get(ME, headers=bearer(old)).status_code == 403
    renewed = client.post(f"{ACCOUNT}/rotate", headers=csrf)
    assert renewed.status_code == 200
    new = renewed.json()["token"]
    assert new != old
    assert client.portal.call(identify, old) is None
    assert client.portal.call(identify, new) == signed_in["id"]
    assert client.get(ME, headers=bearer(old)).status_code == 401
    assert client.get(ME, headers=bearer(new)).status_code == 403
    assert client.get(ACCOUNT).json() == {
        "active": True, "created_at": renewed.json()["created_at"]
    }

    revoked = client.delete(ACCOUNT, headers=csrf)
    assert revoked.status_code == 204 and not revoked.content
    assert client.get(ACCOUNT).json() == inactive
    assert client.get(ME, headers=bearer(new)).status_code == 401
    assert client.portal.call(identify, new) is None
    assert client.delete(ACCOUNT, headers=csrf).status_code == 204

    async def stored_tokens():
        async with SessionLocal() as session:
            return (
                await session.scalars(select(ApiToken).where(ApiToken.user_id == UUID(signed_in["id"])))
            ).all()

    rows = client.portal.call(stored_tokens)
    assert len(rows) == 2
    assert all(row.revoked_at is not None for row in rows)
    assert {row.token_hash for row in rows} == {sha256(value.encode()).hexdigest() for value in (old, new)}
    assert all(row.token_hash not in response.text for row in rows for response in (created, state, renewed))


def test_bearer_can_never_manage_account_even_with_valid_cookie(client, csrf, signed_in):
    value = client.post(ACCOUNT, headers=csrf).json()["token"]
    for method, path in (
        ("GET", ME), ("POST", "/api/v1/auth/logout"),
        ("GET", ACCOUNT), ("POST", ACCOUNT),
        ("POST", f"{ACCOUNT}/rotate"), ("DELETE", ACCOUNT),
    ):
        response = client.request(method, path, headers=csrf | bearer(value))
        assert response.status_code == 403
        assert response.json()["code"] == "web_session_required"
    assert client.get(ACCOUNT, headers=bearer("invalid")).status_code == 401
    assert client.get(ACCOUNT).json()["active"]
    client.cookies.clear()
    assert client.get(ACCOUNT, headers=bearer(value)).status_code == 403


def test_concurrent_token_creation_yields_exactly_one_token(client, csrf, signed_in):
    ready = Barrier(2, timeout=5)

    def create():
        ready.wait()
        return client.post(ACCOUNT, headers=csrf)

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(create) for _ in range(2)]
        responses = sorted((request.result(timeout=10) for request in requests), key=lambda r: r.status_code)
    assert [response.status_code for response in responses] == [201, 409]
    issued, conflict = responses
    assert "token" not in conflict.json()
    assert client.get(ACCOUNT).json() == {"active": True, "created_at": issued.json()["created_at"]}


@pytest.mark.parametrize("operation", ["revoke", "rotate"])
def test_bearer_mutation_finishes_before_token_change(client, csrf, signed_in, operation):
    created = client.post(ACCOUNT, headers=csrf)
    assert created.status_code == 201
    token = created.json()["token"]
    user_id = UUID(signed_in["id"])
    task_id = uuid4()

    async def race():
        async with timeout(10), SessionLocal() as mutation, SessionLocal() as management:
            actor = await api_tokens.authenticate_api_token(mutation, token, for_mutation=True)
            assert actor is not None and actor.id == user_id
            mutation_pid = await mutation.scalar(select(func.pg_backend_pid()))
            management_pid = await management.scalar(select(func.pg_backend_pid()))
            assert mutation_pid != management_pid
            change_token = (
                api_tokens.revoke_api_token(management, user_id)
                if operation == "revoke"
                else api_tokens.issue_api_token(management, user_id, rotate=True)
            )
            async with TaskGroup() as concurrent:
                change = concurrent.create_task(change_token)
                # Wait until PostgreSQL confirms that token management is blocked by this mutation.
                while not await mutation.scalar(
                    text("SELECT :mutation_pid = ANY(pg_blocking_pids(:management_pid))"),
                    {"mutation_pid": mutation_pid, "management_pid": management_pid},
                ):
                    assert not change.done()
                    await sleep(0.01)

                mutation.add(Task(
                    id=task_id, created_by=actor.id, title="Concurrent bearer write", is_inbox=True
                ))
                await mutation.commit()
            replacement = change.result()

        async with SessionLocal() as verification:
            saved_task = await verification.get(Task, task_id)
            assert saved_task is not None and saved_task.created_by == user_id
            assert await api_tokens.authenticate_api_token(verification, token) is None
            active = await api_tokens.get_active_token(verification, user_id)
            if operation == "rotate":
                assert replacement is not None and active is not None
                assert active.token_hash == sha256(replacement.value.encode()).hexdigest()
            else:
                assert active is None

    client.portal.call(race)


def test_failed_rotation_rolls_back_revocation(client, csrf, signed_in, monkeypatch, caplog):
    original = client.post(ACCOUNT, headers=csrf).json()["token"]
    monkeypatch.setattr(api_tokens, "token_urlsafe", lambda _count: original)
    failed = client.post(f"{ACCOUNT}/rotate", headers=csrf)
    assert failed.status_code == 500
    assert failed.json() == {"code": "internal_error", "message": "Internal server error."}
    assert original not in caplog.text
    assert sha256(original.encode()).hexdigest() not in caplog.text
    assert client.get(ACCOUNT).json()["active"]
    assert client.get(ME, headers=bearer(original)).status_code == 403
