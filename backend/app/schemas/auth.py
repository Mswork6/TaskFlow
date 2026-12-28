from typing import Annotated
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, field_validator


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        raise ValueError("Invalid email address") from None
    return email


NormalizedEmail = Annotated[
    str, AfterValidator(normalize_email), Field(json_schema_extra={"format": "email"})
]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    email: NormalizedEmail
    password: SecretStr = Field(min_length=1, max_length=1024)

    @field_validator("password")
    @classmethod
    def validate_password(cls, password: SecretStr) -> SecretStr:
        if not password.get_secret_value().strip():
            raise ValueError("Password must not be blank")
        return password


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
