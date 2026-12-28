from functools import lru_cache
from secrets import token_urlsafe
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_ignore_empty=True, hide_input_in_errors=True)

    postgres_host: str = "db"
    postgres_port: int = 5432
    postgres_db: str = "taskflow"
    postgres_user: str = "taskflow"
    postgres_password: SecretStr
    app_environment: Literal["development", "production"] = "development"
    app_origin: str = "http://127.0.0.1:8080"
    jwt_secret: SecretStr = Field(default_factory=lambda: SecretStr(token_urlsafe(32)))

    @model_validator(mode="after")
    def validate_session_settings(self) -> Self:
        origin = urlsplit(self.app_origin)
        if (
            not origin.hostname
            or origin.username is not None
            or self.app_origin != f"{origin.scheme}://{origin.netloc}"
        ):
            raise ValueError("APP_ORIGIN must be an origin without a path, query or fragment")
        if self.secure_cookie:
            if origin.scheme != "https" or "jwt_secret" not in self.model_fields_set:
                raise ValueError("Production requires an HTTPS APP_ORIGIN and JWT_SECRET")
        elif origin.scheme != "http" or origin.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Development APP_ORIGIN must use HTTP on a loopback host")
        if len(self.jwt_secret.get_secret_value().encode()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 bytes")
        return self

    @property
    def secure_cookie(self) -> bool:
        return self.app_environment == "production"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
