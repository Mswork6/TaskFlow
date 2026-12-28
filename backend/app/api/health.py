from asyncio import timeout

from asyncpg import PostgresError
from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine

router = APIRouter()


@router.get(
    "/health",
    responses={503: {"description": "PostgreSQL unavailable"}},
)
async def health(response: Response) -> dict[str, str]:
    try:
        async with timeout(2), engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, PostgresError, OSError, TimeoutError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PostgreSQL unavailable",
            headers={"Cache-Control": "no-store"},
        ) from error

    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}
