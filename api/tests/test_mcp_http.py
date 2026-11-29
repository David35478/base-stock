"""The hosted MCP surface: /mcp auth gate, typed tool contracts, real calls."""

import anyio
import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app import config
from app.main import app

INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
HEADERS = {"accept": "application/json, text/event-stream"}

# The 25 tools the agent exposes; a rename or a dropped tool must fail here.
EXPECTED_TOOLS = {
    "health", "search_markets", "get_asset", "get_portfolio", "get_drift",
    "get_allocation_plan", "list_proposals", "get_proposal", "add_holding",
    "remove_holding", "create_proposal", "approve_proposal", "get_execution",
    "reject_proposal", "run_research", "list_research_runs", "get_research_run",
    "get_decision", "list_decisions", "get_history", "get_agent_activity",
    "get_wallet_status", "connect_wallet", "sync_wallet", "set_autopilot",
}


def test_mcp_is_disabled_without_a_configured_token(monkeypatch):
    monkeypatch.setattr(config, "MCP_AUTH_TOKEN", "")
    # No lifespan here: the bearer gate answers before the MCP app is reached,
    # and the session manager may only be started once per process.
    client = TestClient(app)
    res = client.post("/mcp", json=INIT, headers=HEADERS)
    assert res.status_code == 503
    assert "MCP_AUTH_TOKEN" in res.json()["detail"]


def test_mcp_rejects_missing_and_wrong_tokens(monkeypatch):
    monkeypatch.setattr(config, "MCP_AUTH_TOKEN", "s3cret")
    client = TestClient(app)
    assert client.post("/mcp", json=INIT, headers=HEADERS).status_code == 401
    assert (
        client.post(
            "/mcp", json=INIT, headers={**HEADERS, "authorization": "Bearer nope"}
        ).status_code
        == 401
    )


def test_mcp_over_http_lists_typed_tools_and_calls_one(monkeypatch):
    monkeypatch.setattr(config, "MCP_AUTH_TOKEN", "s3cret")

    async def scenario():
        async with app.router.lifespan_context(app):
            transport = httpx2.ASGITransport(app=app)
            async with httpx2.AsyncClient(
                transport=transport,
                base_url="http://testserver",
                headers={"Authorization": "Bearer s3cret"},
            ) as http:
                async with streamable_http_client(
                    "http://testserver/mcp", http_client=http
                ) as streams:
                    async with ClientSession(streams[0], streams[1]) as session:
                        init = await session.initialize()
                        tools = (await session.list_tools()).tools
                        health = await session.call_tool("health", {})
                        return init, tools, health

    init, tools, health = anyio.run(scenario)
    assert init.server_info.name == "portfolio-manager"
    assert {t.name for t in tools} == EXPECTED_TOOLS
    for tool in tools:
        assert tool.description and tool.input_schema.get("type") == "object"
    assert health.is_error is False
    assert health.content and health.content[0].text
