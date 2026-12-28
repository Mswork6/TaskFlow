from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models import User


async def register_user(session: AsyncSession, email: str, password: str) -> User | None:
    statement = (
        insert(User)
        .values(email=email, password_hash=await hash_password(password))
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(User)
    )
    user = (await session.scalars(statement)).one_or_none()
    await session.commit()
    return user


async def authenticate_password(session: AsyncSession, email: str, password: str) -> User | None:
    user = await session.scalar(select(User).where(User.email == email))
    if await verify_password(password, user.password_hash if user else None):
        return user
    return None
