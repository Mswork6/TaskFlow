from urllib.parse import urlsplit

from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from app.core.config import Settings
from app.core.security import parse_bearer_token
from app.database import SessionLocal
from app.mcp.tools import create_mcp_server
from app.services.api_tokens import authenticate_api_token

MCP_PATH = "/mcp"


def create_mcp_session_manager(settings: Settings) -> StreamableHTTPSessionManager:
    return StreamableHTTPSessionManager(
        app=create_mcp_server(),
        stateless=True,
        json_response=True,
        security_settings=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[urlsplit(settings.app_origin).netloc],
            allowed_origins=[settings.app_origin],
        ),
    )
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

        await scope["app"].state.mcp_app(scope, receive, send)
