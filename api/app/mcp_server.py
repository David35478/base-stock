"""MCP server exposing the Portfolio Manager API as tools for LLM apps.

Run with stdio transport (Claude Desktop, Claude Code, any MCP client):

    cd api && python3 -m app.mcp_server

Run with streamable HTTP (ChatGPT Actions-style remote connectors):

    cd api && python3 -m app.mcp_server --http --port 8001

Tools call the FastAPI app in-process (ASGI), so the same DB, agents,
deterministic calculators and audit log apply. The deployment is multi-user:
market data and research are shared, and each personal API key owns a private
portfolio book. Get a key with the `register_key` tool, then run the server
with `BASE_STOCK_API_KEY=<key>` (stdio) or send it as
`Authorization: Bearer <key>` (HTTP). Read-only market data is served from the
synced Coinbase tokenized-stocks data; the portfolio is a clearly labeled
SIMULATED book. No real trading, no custody, no keys.
"""

import argparse
import json
import os

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import auth

mcp = MCPServer(
    name="portfolio-manager",
    title="Portfolio Manager",
    description=(
        "Multi-agent investment research team for Coinbase tokenized stocks "
        "(B20) on Base: six research agents, bull/bear debate, Risk Manager, "
        "CIO verdict, deterministic allocation and approval-gated rebalancing "
        "proposals on a SIMULATED portfolio. Reference prices are not "
        "executable market prices. No real trade execution."
    ),
    version="0.2.0",
    instructions=(
        "Workflow: search_markets to find an asset by ticker -> run_research "
        "to run all six agents, the debate, risk checks and the CIO decision "
        "-> get_decision for the verdict. Research needs no key. Portfolio "
        "tools work on one private book per user: call register_key once to "
        "create yours and get the key, then reconnect with "
        "Authorization: Bearer <key> (or the BASE_STOCK_API_KEY environment "
        "variable for stdio). Use get_portfolio / get_drift / "
        "get_allocation_plan to inspect that book. create_proposal generates a "
        "pending rebalance proposal; approve_proposal applies it — always "
        "confirm with the human user before approving. Real trading: the user "
        "connects their own wallet with Coinbase Wallet MCP in this client, and "
        "executes the approved plan there. Optionally connect_wallet "
        "(read-only) -> sync_wallet to read live Base balances -> set_autopilot "
        "true so the manager watches the wallet and files pending proposals; "
        "approval and execution always stay with the human."
    ),
)

_ro = ToolAnnotations(readOnlyHint=True)
_rw = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False)


def _api_key() -> str:
    """The caller's personal key: forwarded from HTTP, or from the environment
    when this server runs over stdio."""
    return auth.current_key.get() or os.environ.get("BASE_STOCK_API_KEY", "").strip()


def _client() -> httpx.AsyncClient:
    # Imported lazily: main.py mounts this module's MCP app, so a module-level
    # import of main would be circular when mcp_server is the entry point.
    from .main import app as fastapi_app

    key = _api_key()
    headers = {"X-API-Key": key} if key else {"X-Anonymous": "1"}
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=fastapi_app),
        base_url="http://internal",
        headers=headers,
    )


async def _call(method: str, path: str, **kw) -> str:
    async with _client() as c:
        r = await c.request(method, path, **kw)
        try:
            body = r.json()
        except Exception:
            body = r.text
        return json.dumps({"status": r.status_code, "body": body}, default=str)


@mcp.tool(annotations=_ro, description="API + database health, agent run reliability stats.")
async def health() -> str:
    return await _call("GET", "/api/health")


@mcp.tool(annotations=_ro, description="Create your own private portfolio book and return its API key (shown once). Then reconnect to this server with header 'Authorization: Bearer <key>' (or BASE_STOCK_API_KEY for stdio): the portfolio, proposal and wallet tools then act only on your book. Research tools need no key.")
async def register_key(label: str = "") -> str:
    return await _call("POST", "/api/keys", json={"label": label})


@mcp.tool(annotations=_ro, description="Search tokenized stocks by ticker or name. Returns symbol, name, contract address (always identify assets by contract address, never ticker alone).")
async def search_markets(search: str = "") -> str:
    return await _call("GET", "/api/assets", params={"search": search})


@mcp.tool(annotations=_ro, description="Asset detail by contract address: metadata, rights, risk disclosures and reference-price source.")
async def get_asset(address: str) -> str:
    return await _call("GET", f"/api/assets/{address}")


@mcp.tool(annotations=_ro, description="The SIMULATED demo portfolio: holdings per book (strategic/tactical/cash), reference prices and price sources.")
async def get_portfolio() -> str:
    return await _call("GET", "/api/portfolio")


@mcp.tool(annotations=_ro, description="Current allocation drift vs the target policy (5% band).")
async def get_drift() -> str:
    return await _call("GET", "/api/allocation/drift")


@mcp.tool(annotations=_ro, description="Deterministic trade plan from the allocation engine: sells overweights, buys underweights, reports skips — no LLM arithmetic.")
async def get_allocation_plan() -> str:
    return await _call("GET", "/api/allocation/plan")


@mcp.tool(annotations=_ro, description="List all rebalance proposals and their status (pending/approved/rejected).")
async def list_proposals() -> str:
    return await _call("GET", "/api/proposals")


@mcp.tool(annotations=_ro, description="One rebalance proposal: full plan with orders, costs, post-rebalance allocation and risk impact.")
async def get_proposal(proposal_id: int) -> str:
    return await _call("GET", f"/api/proposals/{proposal_id}")


@mcp.tool(annotations=_rw, description="Add a holding to the SIMULATED portfolio. book: strategic, tactical or cash (cash holdings are USDC, asset_address must be null).")
async def add_holding(book: str, quantity: float, asset_address: str | None = None) -> str:
    return await _call(
        "POST", "/api/portfolio/holdings",
        json={"book": book, "quantity": quantity, "asset_address": asset_address},
    )


@mcp.tool(annotations=_rw, description="Remove a holding from the SIMULATED portfolio by its holding id.")
async def remove_holding(holding_id: int) -> str:
    return await _call("DELETE", f"/api/portfolio/holdings/{holding_id}")


@mcp.tool(annotations=_rw, description="Generate a PENDING rebalance proposal from current drift and the deterministic trade plan. Nothing is applied until approved.")
async def create_proposal() -> str:
    return await _call("POST", "/api/proposals")


@mcp.tool(annotations=_rw, description="Get the user's explicit approval first, then apply every order in the proposal. mode 'simulated' (default) applies to the SIMULATED portfolio; mode 'wallet' executes real swaps through Coinbase Wallet MCP — the user's own wallet signs, server config required. Never approve without a human confirmation in this conversation.")
async def approve_proposal(proposal_id: int, mode: str = "simulated") -> str:
    return await _call("POST", f"/api/proposals/{proposal_id}/approve",
                       json={"mode": mode})


@mcp.tool(annotations=_ro, description="Execution legs (swaps) recorded for a proposal in wallet mode: status, amounts and tx hashes as reported by Wallet MCP.")
async def get_execution(proposal_id: int) -> str:
    return await _call("GET", f"/api/proposals/{proposal_id}/execution")


@mcp.tool(annotations=_rw, description="Reject a pending rebalance proposal.")
async def reject_proposal(proposal_id: int) -> str:
    return await _call("POST", f"/api/proposals/{proposal_id}/reject")


@mcp.tool(annotations=_rw, description="Run the full research workflow on an asset (by contract address): six agents, contrarian debate, risk checks, CIO decision. Returns the run id.")
async def run_research(address: str) -> str:
    return await _call("POST", f"/api/research/runs/{address}")


@mcp.tool(annotations=_ro, description="List research runs with status and how many agent reports completed.")
async def list_research_runs() -> str:
    return await _call("GET", "/api/research/runs")


@mcp.tool(annotations=_ro, description="Full research run: every agent report with stance, confidence, data quality and sources, debate rounds, risk checks.")
async def get_research_run(run_id: int) -> str:
    return await _call("GET", f"/api/research/runs/{run_id}")


@mcp.tool(annotations=_ro, description="CIO decision for a run: verdict, action, score, confidence, rationale, risk blockers.")
async def get_decision(run_id: int) -> str:
    return await _call("GET", f"/api/research/runs/{run_id}/decision")


@mcp.tool(annotations=_ro, description="Recent CIO decisions across all runs.")
async def list_decisions() -> str:
    return await _call("GET", "/api/decisions")


@mcp.tool(annotations=_ro, description="Unified append-only audit trail: decisions, proposals, approvals, audit events — newest first.")
async def get_history(limit: int = 100) -> str:
    return await _call("GET", "/api/history", params={"limit": limit})


@mcp.tool(annotations=_ro, description="Per-agent evaluation stats: report counts, stance distribution, average confidence, live-vs-snapshot data mix.")
async def get_agent_activity() -> str:
    return await _call("GET", "/api/agents/activity")


@mcp.tool(annotations=_ro, description="Connected Base wallet status: address, verification, autopilot state, last sync/scan, tracked positions and value. Read-only tracking; the manager never holds keys.")
async def get_wallet_status() -> str:
    return await _call("GET", "/api/wallet/status")


@mcp.tool(annotations=_rw, description="Connect (or re-verify) a Base wallet to track by address. Pass message+signature from the wallet for verified ownership; without them it is unverified read-only tracking of public balances.")
async def connect_wallet(address: str, message: str | None = None, signature: str | None = None) -> str:
    return await _call("POST", "/api/wallet/connect",
                       json={"address": address, "message": message, "signature": signature})


@mcp.tool(annotations=_rw, description="Read the wallet's live on-chain USDC + tokenized-stock balances on Base via eth_call and replace the tracked holdings. Fails loudly if the Base RPC is unreachable — never invents balances.")
async def sync_wallet() -> str:
    return await _call("POST", "/api/wallet/sync")


@mcp.tool(annotations=_rw, description="Turn the autopilot monitoring agent on/off for the connected wallet (interval_minutes between scans, min 5). When on, it re-syncs balances, checks drift and files PENDING rebalance proposals — it never approves or executes anything; approval stays with the human.")
async def set_autopilot(enabled: bool, interval_minutes: int = 60) -> str:
    return await _call("POST", "/api/wallet/autopilot",
                       json={"enabled": enabled, "interval_minutes": interval_minutes})


def main() -> None:
    ap = argparse.ArgumentParser(description="Portfolio Manager MCP server")
    ap.add_argument("--http", action="store_true", help="streamable HTTP instead of stdio")
    ap.add_argument("--port", type=int, default=8001)
    args = ap.parse_args()
    if args.http:
        mcp.run(transport="streamable-http", port=args.port)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
