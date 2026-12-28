from datetime import datetime

from pydantic import BaseModel, Field


class TokenState(BaseModel):
    active: bool
    created_at: datetime | None


class IssuedToken(TokenState):
    token: str = Field(repr=False)
