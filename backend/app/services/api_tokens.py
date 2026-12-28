import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_api_token
from app.models import ApiToken, User

TOKEN_BYTES = 32
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True)
class NewToken:
    created_at: datetime
    value: str = field(repr=False)


async def get_active_token(session: AsyncSession, user_id: UUID) -> ApiToken | None:
    return await session.scalar(
        select(ApiToken).where(ApiToken.user_id == user_id, ApiToken.revoked_at.is_(None))
    )


async def _lock_user(session: AsyncSession, user_id: UUID) -> None:
    # FOR NO KEY UPDATE serializes token changes and allows foreign-key checks on the user.
    await session.execute(select(User.id).where(User.id == user_id).with_for_update(key_share=True))


async def issue_api_token(
    session: AsyncSession, user_id: UUID, *, rotate: bool = False
) -> NewToken | None:
    await _lock_user(session, user_id)
    active = await get_active_token(session, user_id)
    if (active is None and rotate) or (active is not None and not rotate):
        return None

    if active is not None:
        active.revoked_at = datetime.now(UTC)
        # Remove the previous entry from the partial unique index before inserting its replacement.
        await session.flush()
    issued = NewToken(created_at=datetime.now(UTC), value=token_urlsafe(TOKEN_BYTES))
    statement = (
        insert(ApiToken)
        .values(
            user_id=user_id, token_hash=hash_api_token(issued.value), created_at=issued.created_at
        )
        .on_conflict_do_nothing(index_elements=[ApiToken.token_hash])
        .returning(ApiToken.id)
    )
    if await session.scalar(statement) is None:
        raise RuntimeError("API token digest collision")
    await session.commit()
    return issued


async def revoke_api_token(session: AsyncSession, user_id: UUID) -> None:
    await _lock_user(session, user_id)
    active = await get_active_token(session, user_id)
    if active is not None:
        active.revoked_at = datetime.now(UTC)
    await session.commit()


async def authenticate_api_token(
    session: AsyncSession, value: str, *, for_mutation: bool = False
) -> User | None:
    if TOKEN_PATTERN.fullmatch(value) is None:
        return None
    statement = (
        select(User)
        .join(ApiToken, ApiToken.user_id == User.id)
        .where(ApiToken.token_hash == hash_api_token(value), ApiToken.revoked_at.is_(None))
    )
    if for_mutation:
        # Keep the active token valid throughout the caller's transaction.
        statement = statement.with_for_update(read=True, of=ApiToken)
    return await session.scalar(statement)
