from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from logging import getLogger

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.account import router as account_router
from app.api.auth import router as auth_router
from app.api.boards import router as boards_router
from app.api.columns import router as columns_router
from app.api.health import router as health_router
from app.api.placements import router as placements_router
from app.api.tasks import router as tasks_router
from app.core.config import get_settings
from app.core.errors import ApiError
from app.database import engine
from app.mcp.server import MCP_PATH, AuthenticatedMcp, create_mcp_session_manager
from app.realtime.websocket import router as websocket_router

logger = getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    mcp_sessions = create_mcp_session_manager(settings)
    app.state.mcp_origin = settings.app_origin
    app.state.mcp_app = mcp_sessions.handle_request
    try:
        async with mcp_sessions.run():
            yield
    finally:
        await engine.dispose()


app = FastAPI(
    title="TaskFlow",
    docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
    swagger_ui_oauth2_redirect_url=None,
    redoc_url=None,
    lifespan=lifespan,
)
app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(account_router, prefix="/api/v1")
app.include_router(boards_router, prefix="/api/v1")
app.include_router(columns_router, prefix="/api/v1")
app.include_router(placements_router, prefix="/api/v1")
app.include_router(tasks_router, prefix="/api/v1")
app.include_router(websocket_router)
app.add_route(MCP_PATH, AuthenticatedMcp(), include_in_schema=False)


def error_response(error: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code, content=error.body.model_dump(), headers=error.headers
    )


@app.exception_handler(ApiError)
async def handle_api_error(_request: Request, error: ApiError) -> JSONResponse:
    return error_response(error)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    _request: Request, _error: RequestValidationError
) -> JSONResponse:
    return error_response(ApiError(422, "validation_error", "Request fields are invalid."))


@app.middleware("http")
async def protect_error_responses(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    try:
        response = await call_next(request)
    except Exception as error:
        # Database and validation exceptions can embed raw credentials or SQL parameters.
        logger.error("Unhandled request error (%s)", type(error).__name__)
        response = error_response(ApiError(500, "internal_error", "Internal server error."))
    if request.url.path in {"/api/v1/boards", "/api/v1/tasks", "/api/v1/inbox"} or request.url.path.startswith(
        (
            "/api/v1/auth/", "/api/v1/account/", "/api/v1/boards/", "/api/v1/columns/",
            "/api/v1/tasks/", "/api/v1/placements/",
        )
    ):
        response.headers["Cache-Control"] = "no-store"
    return response
