import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.core.config import Settings
from app.main import app
from app.mcp.server import create_mcp_server

MCP_PATH = "/mcp"
TOKEN_PATH = "/api/v1/account/api-token"


def issue_token(client, csrf):
    issued = client.post(TOKEN_PATH, headers=csrf)
    assert issued.status_code == 201
    return issued.json()["token"]


def test_sdk_initializes_lists_and_calls_mcp(client, csrf, signed_in):
    token = issue_token(client, csrf)

    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            headers={"Authorization": f"Bearer {token}", "Origin": csrf["Origin"]},
        ) as http_client:
            async with streamable_http_client(csrf["Origin"] + MCP_PATH, http_client=http_client) as (
                reader, writer, session_id
            ):
                async with ClientSession(reader, writer) as session:
                    initialized = await session.initialize()
                    assert initialized.serverInfo.name == "TaskFlow"
                    assert session_id() is None
                    tools = (await session.list_tools()).tools
                    assert [tool.name for tool in tools] == ["check_connection"]
                    result = await session.call_tool("check_connection", {})
                    assert not result.isError
                    assert result.structuredContent == {
                        "connected": True, "user_id": signed_in["id"]
                    }

    client.portal.call(exercise)


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_mcp_requires_bearer_even_for_web_session(client, signed_in, method):
    for headers in ({}, {"Authorization": "Bearer invalid"}):
        response = client.request(method, MCP_PATH, headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("origins", [["https://untrusted.example"], ["null"], ["duplicate"]])
def test_mcp_rejects_untrusted_or_duplicate_origin(client, csrf, signed_in, origins):
    token = issue_token(client, csrf)
    if origins == ["duplicate"]:
        origins = [csrf["Origin"], csrf["Origin"]]
    response = client.post(MCP_PATH, headers=[
        ("Authorization", f"Bearer {token}"), *[("Origin", value) for value in origins]
    ])
    assert response.status_code == 403


def test_mcp_rejects_untrusted_host(client, csrf, signed_in):
    token = issue_token(client, csrf)
    response = client.post(MCP_PATH, json={}, headers={
        "Authorization": f"Bearer {token}", "Host": "untrusted.example"
    })
    assert response.status_code == 421


@pytest.mark.parametrize("action", ["revoke", "rotate"])
def test_existing_mcp_client_loses_access_after_token_change(client, csrf, signed_in, action):
    token = issue_token(client, csrf)
    origin = csrf["Origin"]
    endpoint = origin + MCP_PATH
    token_changed = False

    async def exercise():
        nonlocal token_changed
        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                headers={"Authorization": f"Bearer {token}"},
            ) as http_client,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=origin, cookies=client.cookies, headers=csrf,
            ) as account,
            streamable_http_client(endpoint, http_client=http_client) as (reader, writer, _),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            assert not (await session.call_tool("check_connection", {})).isError
            if action == "rotate":
                changed = await account.post(TOKEN_PATH + "/rotate")
                assert changed.status_code == 200
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    headers={"Authorization": f"Bearer {changed.json()['token']}"},
                ) as replacement:
                    async with streamable_http_client(endpoint, http_client=replacement) as (
                        new_reader, new_writer, _
                    ):
                        async with ClientSession(new_reader, new_writer) as new_session:
                            await new_session.initialize()
                            result = await new_session.call_tool("check_connection", {})
                            assert result.structuredContent["user_id"] == signed_in["id"]
            else:
                assert (await account.delete(TOKEN_PATH)).status_code == 204

            token_changed = True
            await session.list_tools()

    with pytest.raises(ExceptionGroup) as rejected:
        client.portal.call(exercise)
    assert token_changed
    assert rejected.value.subgroup(
        lambda error: isinstance(error, httpx.HTTPStatusError)
        and error.response.status_code == 401
    ) is not None


def test_production_server_has_no_diagnostic_tool(client):
    settings = Settings(
        app_environment="production", app_origin="https://taskflow.example", jwt_secret="x" * 48
    )
    assert client.portal.call(create_mcp_server(settings).list_tools) == []
