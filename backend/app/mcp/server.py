from urllib.parse import urlsplit

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from app.core.config import Settings
from app.core.security import parse_bearer_token
from app.database import SessionLocal
from app.services.api_tokens import authenticate_api_token

MCP_PATH = "/mcp"


def create_mcp_server(settings: Settings) -> FastMCP:
    server = FastMCP(
        "TaskFlow",
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[urlsplit(settings.app_origin).netloc],
            allowed_origins=[settings.app_origin],
        ),
    )
    if settings.app_environment == "development":
        # Remove this diagnostic when the application tools are added.
        @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
        def check_connection(ctx: Context) -> dict[str, str | bool]:
            """Confirm the connection and return the authenticated user's ID."""
            request = ctx.request_context.request
            return {"connected": True, "user_id": str(request.state.mcp_user_id)}

    return server


class AuthenticatedMcp:
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = Headers(scope=scope)
        origins = headers.getlist("origin")
        if origins and origins != [scope["app"].state.mcp_origin]:
            await JSONResponse(
                {"code": "invalid_origin", "message": "Origin is not allowed."}, status_code=403
            )(scope, receive, send)
            return

        token = parse_bearer_token(headers.getlist("authorization"))
        user_id = None
        if token is not None:
            async with SessionLocal() as session:
                user = await authenticate_api_token(session, token)
                if user is not None:
                    user_id = user.id

        if user_id is None:
            await JSONResponse(
                {"code": "invalid_bearer_token", "message": "A valid API token is required."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
            )(scope, receive, send)
            return

        scope.setdefault("state", {})["mcp_user_id"] = user_id
        await scope["app"].state.mcp_app(scope, receive, send)
