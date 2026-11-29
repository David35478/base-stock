"""The hosted MCP surface: open research, personal keys, typed tool contracts."""

import json

import anyio
import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import delete

from app import auth, config, mcp_server
from app.db import SessionLocal
from app.main import app
from app.models import ApiKey, Holding, ProposalRow, WalletAccount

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

# Every tool the agent exposes; a rename or a dropped tool must fail here.
EXPECTED_TOOLS = {
    "health", "register_key", "search_markets", "get_asset", "get_portfolio",
    "get_drift", "get_allocation_plan", "list_proposals", "get_proposal",
    "add_holding", "remove_holding", "create_proposal", "approve_proposal",
    "get_execution", "reject_proposal", "run_research", "list_research_runs",
    "get_research_run", "get_decision", "list_decisions", "get_history",
    "get_agent_activity", "get_wallet_status", "connect_wallet", "sync_wallet",
    "set_autopilot", "buy_stock", "sell_stock", "prepare_swaps",
    "record_execution", "rebalance",
}


BOOK_TOOLS = {
    "get_portfolio", "get_drift", "get_allocation_plan", "list_proposals",
    "get_proposal", "add_holding", "remove_holding", "create_proposal",
    "approve_proposal", "get_execution", "reject_proposal", "get_history",
    "get_wallet_status", "sync_wallet", "set_autopilot", "buy_stock",
    "sell_stock", "prepare_swaps", "record_execution", "rebalance",
}


@pytest.fixture
def key_books():
    """Rate limits cleared; keys and books created by the test removed after."""
    auth.reset_rate_limits()
    with SessionLocal() as db:
        top = db.query(ApiKey).order_by(ApiKey.id.desc()).first()
    base = top.id if top else 0
    yield base
    with SessionLocal() as db:
        ids = [r.id for r in db.query(ApiKey).filter(ApiKey.id > base).all()]
        if ids:
            db.execute(delete(Holding).where(Holding.owner_id.in_(ids)))
            db.execute(delete(ProposalRow).where(ProposalRow.owner_id.in_(ids)))
            db.execute(delete(WalletAccount).where(WalletAccount.owner_id.in_(ids)))
            db.execute(delete(ApiKey).where(ApiKey.id.in_(ids)))
            db.commit()


WALLET_MCP = "0x33333333333333333333333333333333333333c3"
WALLET_OTHER = "0x44444444444444444444444444444444444444d4"


def test_mcp_wallet_argument_scopes_a_private_book(key_books):
    """The wallet the user connected in their own LLM, passed to an MCP tool,
    selects their own book — the same book the REST surface sees for that
    address, and empty for any other address.

    The tools call `_call(method, path, wallet=…)`; this drives that entry point
    directly because a process can start only one streamable MCP session
    manager, and the transport is already covered by the test above.
    """
    async def scenario():
        empty = await mcp_server._call("GET", "/api/portfolio", wallet=WALLET_MCP)
        added = await mcp_server._call(
            "POST", "/api/portfolio/holdings", wallet=WALLET_MCP,
            json={"book": "cash", "quantity": 300, "asset_address": None})
        mine = await mcp_server._call("GET", "/api/portfolio", wallet=WALLET_MCP)
        other = await mcp_server._call("GET", "/api/portfolio", wallet=WALLET_OTHER)
        bad = await mcp_server._call("GET", "/api/portfolio", wallet="0xnope")
        return empty, added, mine, other, bad

    empty, added, mine, other, bad = anyio.run(scenario)
    assert json.loads(empty)["status"] == 404
    assert json.loads(added)["status"] == 201
    body = json.loads(mine)
    assert body["status"] == 200
    assert [h["quantity"] for h in body["body"]["holdings"]] == [300]
    assert json.loads(other)["status"] == 404
    assert json.loads(bad)["status"] == 400

    # same address, plain REST header: the identical book
    rest = TestClient(app).get("/api/portfolio",
                               headers={"X-Wallet-Address": WALLET_MCP})
    assert rest.status_code == 200
    assert [h["quantity"] for h in rest.json()["holdings"]] == [300]


def test_mcp_rejects_an_unknown_key():
    res = TestClient(app).post(
        "/mcp", json=INIT, headers={**HEADERS, "authorization": "Bearer nope"}
    )
    assert res.status_code == 401
    assert "register_key" in res.json()["detail"]


def test_legacy_shared_token_still_maps_to_the_demo_book(monkeypatch):
    monkeypatch.setattr(config, "MCP_AUTH_TOKEN", "s3cret")
    res = TestClient(app).get("/api/keys/me", headers={"Authorization": "Bearer s3cret"})
    assert res.status_code == 200
    assert res.json()["personal_key"] is False


def test_mcp_is_open_for_research_and_each_key_owns_one_book(key_books):
    async def scenario():
        async with app.router.lifespan_context(app):
            transport = httpx2.ASGITransport(app=app)
            async with httpx2.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as guest_http:
                async with streamable_http_client(
                    "http://testserver/mcp", http_client=guest_http
                ) as streams:
                    async with ClientSession(streams[0], streams[1]) as guest:
                        await guest.initialize()
                        tools = (await guest.list_tools()).tools
                        markets = await guest.call_tool("search_markets", {"search": "NVDA"})
                        portfolio = await guest.call_tool("get_portfolio", {})
                        wallet_empty = await guest.call_tool(
                            "get_portfolio", {"wallet": WALLET_MCP})
                        wallet_added = await guest.call_tool(
                            "add_holding",
                            {"book": "cash", "quantity": 120, "wallet": WALLET_MCP})
                        wallet_mine = await guest.call_tool(
                            "get_portfolio", {"wallet": WALLET_MCP})
                        minted = await guest.call_tool("register_key", {"label": "remote"})
            key = json.loads(minted.content[0].text)["body"]["api_key"]
            async with httpx2.AsyncClient(
                transport=transport,
                base_url="http://testserver",
                headers={"Authorization": f"Bearer {key}"},
            ) as member_http:
                async with streamable_http_client(
                    "http://testserver/mcp", http_client=member_http
                ) as streams:
                    async with ClientSession(streams[0], streams[1]) as member:
                        await member.initialize()
                        mine = await member.call_tool("get_portfolio", {})
                        whoami = await member.call_tool("health", {})
            return (tools, markets, portfolio, key, mine, whoami,
                    wallet_empty, wallet_added, wallet_mine)

    (tools, markets, portfolio, key, mine, whoami,
     wallet_empty, wallet_added, wallet_mine) = anyio.run(scenario)

    assert {t.name for t in tools} == EXPECTED_TOOLS
    for tool in tools:
        assert tool.description and tool.input_schema.get("type") == "object"
    # every book-scoped tool takes the user's own wallet address
    for tool in tools:
        if tool.name in BOOK_TOOLS:
            assert "wallet" in tool.input_schema["properties"], tool.name

    # research needs no key
    assert json.loads(markets.content[0].text)["status"] == 200
    # a guest cannot touch a portfolio, and is told exactly how to get one
    guest = json.loads(portfolio.content[0].text)
    assert guest["status"] == 401
    assert "register_key" in guest["body"]["detail"]

    # ...but the Base wallet address they already connected opens their own book
    assert json.loads(wallet_empty.content[0].text)["status"] == 404
    assert json.loads(wallet_added.content[0].text)["status"] == 201
    wallet_book = json.loads(wallet_mine.content[0].text)
    assert wallet_book["status"] == 200
    assert [h["quantity"] for h in wallet_book["body"]["holdings"]] == [120]

    # the key minted over MCP identifies its own fresh, empty book
    assert key.startswith(auth.KEY_NAMESPACE)
    assert json.loads(mine.content[0].text)["status"] == 404
    assert json.loads(whoami.content[0].text)["status"] == 200

    client = TestClient(app)
    me = client.get("/api/keys/me", headers={"Authorization": f"Bearer {key}"}).json()
    assert me["personal_key"] is True and me["owner_id"] > 0

    client.post(
        "/api/portfolio/holdings",
        json={"book": "cash", "quantity": 1000},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert client.get(
        "/api/portfolio", headers={"Authorization": f"Bearer {key}"}
    ).status_code == 200

    other = client.post("/api/keys", json={"label": "second"}).json()["api_key"]
    assert client.get(
        "/api/portfolio", headers={"Authorization": f"Bearer {other}"}
    ).status_code == 404
