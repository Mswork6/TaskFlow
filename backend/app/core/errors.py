from http import HTTPStatus

from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str


class ApiError(Exception):
    def __init__(
        self, status_code: int, code: str, message: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.body = ErrorBody(code=code, message=message)
        self.headers = headers


def api_errors(*status_codes: int) -> dict[int, dict]:
    return {
        code: {"model": ErrorBody, "description": HTTPStatus(code).phrase}
        for code in status_codes
    }
