"""MCP server exposing the Portfolio Manager API as tools for LLM apps.

Run with stdio transport (Claude Desktop, Claude Code, any MCP client):

    cd api && python3 -m app.mcp_server

Run with streamable HTTP (ChatGPT Actions-style remote connectors):

    cd api && python3 -m app.mcp_server --http --port 8001

Tools call the FastAPI app in-process (ASGI), so the same DB, agents,
deterministic calculators and audit log apply. The deployment is multi-user:
market data and research are shared, and each user owns a private portfolio
book. Identity is either the Base wallet address the user already connected in
their own LLM (pass it as `wallet` to every portfolio/wallet tool — no key
needed) or a personal API key minted at `POST /api/keys`
(`BASE_STOCK_API_KEY` for stdio, `Authorization: Bearer <key>` for HTTP).
Read-only market data is served
from the synced Coinbase tokenized-stocks data; the portfolio is a clearly
labeled SIMULATED book. No real trading, no custody, no keys.
"""

import argparse
import json
import os
from typing import Annotated

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field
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
        "and wallet tools work on one private book per user, selected by the "
        "user's own Base wallet address: ask for it once (the wallet they "
        "already connected in their wallet app or Base wallet MCP) and pass it "
        "as wallet on every portfolio/wallet tool. A personal key (or "
        "Authorization: Bearer <key>) also works and takes precedence. Use "
        "get_portfolio / get_drift / "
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

Wallet = Annotated[
    str | None,
    Field(description=(
        "The user's own Base wallet address (0x…): the wallet they already "
        "connected in their wallet app or Base wallet MCP. It selects that "
        "user's private book — ask for it once and pass it to every "
        "portfolio/wallet tool. A fixed personal API key on the connection "
        "already selects a book, so keyed clients may leave this out."
    )),
]


def _api_key() -> str:
    """The caller's personal key: forwarded from HTTP, or from the environment
    when this server runs over stdio."""
    return auth.current_key.get() or os.environ.get("BASE_STOCK_API_KEY", "").strip()


def _wallet(address: str | None) -> str:
    """The caller's Base wallet address, normalised, or "".

    Someone who already connected their wallet in their own LLM (Base wallet
    MCP) is identified by that address alone: it selects their own private
    book, so every portfolio/wallet tool takes it as an argument.
    """
    return auth.normalize_address(address or "") or ""


def _client(wallet: str | None = None) -> httpx.AsyncClient:
    # Imported lazily: main.py mounts this module's MCP app, so a module-level
    # import of main would be circular when mcp_server is the entry point.
    from .main import app as fastapi_app

    key = _api_key()
    addr = _wallet(wallet)
    if key:
        headers = {"X-API-Key": key}
    elif addr:
        headers = {"X-Wallet-Address": addr}
    else:
        headers = {"X-Anonymous": "1"}
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=fastapi_app),
        base_url="http://internal",
        headers=headers,
    )


async def _call(method: str, path: str, wallet: str | None = None, **kw) -> str:
    if wallet is not None and _wallet(wallet) == "":
        return json.dumps({"status": 400,
                           "body": {"detail": "wallet must be a 0x… Base address"}})
    async with _client(wallet) as c:
        r = await c.request(method, path, **kw)
        try:
            body = r.json()
        except Exception:
            body = r.text
        return json.dumps({"status": r.status_code, "body": body}, default=str)


@mcp.tool(annotations=_ro, description="API + database health, agent run reliability stats.")
async def health() -> str:
    return await _call("GET", "/api/health")


@mcp.tool(annotations=_ro, description="Search tokenized stocks by ticker or name. Returns symbol, name, contract address (always identify assets by contract address, never ticker alone).")
async def search_markets(search: str = "") -> str:
    return await _call("GET", "/api/assets", params={"search": search})


@mcp.tool(annotations=_ro, description="Asset detail by contract address: metadata, rights, risk disclosures and reference-price source.")
async def get_asset(address: str) -> str:
    return await _call("GET", f"/api/assets/{address}")


@mcp.tool(annotations=_ro, description="The user's SIMULATED portfolio for their own book: holdings per book (strategic/tactical/cash), reference prices and price sources. Pass wallet = the user's Base wallet address.")
async def get_portfolio(wallet: Wallet = None) -> str:
    return await _call("GET", "/api/portfolio", wallet=wallet)


@mcp.tool(annotations=_ro, description="Current allocation drift vs the target policy (5% band) for the user's own book. Pass wallet = the user's Base wallet address.")
async def get_drift(wallet: Wallet = None) -> str:
    return await _call("GET", "/api/allocation/drift", wallet=wallet)


@mcp.tool(annotations=_ro, description="Deterministic trade plan from the allocation engine for the user's own book: sells overweights, buys underweights, reports skips — no LLM arithmetic. Pass wallet = the user's Base wallet address.")
async def get_allocation_plan(wallet: Wallet = None) -> str:
    return await _call("GET", "/api/allocation/plan", wallet=wallet)


@mcp.tool(annotations=_ro, description="List this user's rebalance proposals and their status (pending/approved/rejected). Pass wallet = the user's Base wallet address.")
async def list_proposals(wallet: Wallet = None) -> str:
    return await _call("GET", "/api/proposals", wallet=wallet)


@mcp.tool(annotations=_ro, description="One rebalance proposal from this user's book: full plan with orders, costs, post-rebalance allocation and risk impact. Pass wallet = the user's Base wallet address.")
async def get_proposal(proposal_id: int, wallet: Wallet = None) -> str:
    return await _call("GET", f"/api/proposals/{proposal_id}", wallet=wallet)


@mcp.tool(annotations=_rw, description="Generate a PENDING rebalance proposal from this user's drift and the deterministic trade plan. Nothing is applied until approved. Pass wallet = the user's Base wallet address.")
async def create_proposal(wallet: Wallet = None) -> str:
    return await _call("POST", "/api/proposals", wallet=wallet)


@mcp.tool(annotations=_rw, description="Get the user's explicit approval first, then apply every order in the proposal. mode 'simulated' (default) applies to the SIMULATED portfolio; mode 'wallet' executes real swaps through Coinbase Wallet MCP — the user's own wallet signs, server config required. Never approve without a human confirmation in this conversation. Pass wallet = the user's Base wallet address.")
async def approve_proposal(proposal_id: int, wallet: Wallet = None,
                           mode: str = "simulated") -> str:
    return await _call("POST", f"/api/proposals/{proposal_id}/approve",
                       wallet=wallet, json={"mode": mode})


@mcp.tool(annotations=_ro, description="Execution legs (swaps) recorded for a proposal in wallet mode: status, amounts and tx hashes as reported by Wallet MCP. Pass wallet = the user's Base wallet address.")
async def get_execution(proposal_id: int, wallet: Wallet = None) -> str:
    return await _call("GET", f"/api/proposals/{proposal_id}/execution", wallet=wallet)


@mcp.tool(annotations=_rw, description="Reject a pending rebalance proposal from this user's book. Pass wallet = the user's Base wallet address.")
async def reject_proposal(proposal_id: int, wallet: Wallet = None) -> str:
    return await _call("POST", f"/api/proposals/{proposal_id}/reject", wallet=wallet)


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


@mcp.tool(annotations=_ro, description="Unified append-only audit trail for this user's book plus shared research decisions: decisions, proposals, approvals, audit events — newest first. Pass wallet = the user's Base wallet address.")
async def get_history(wallet: Wallet = None, limit: int = 100) -> str:
    return await _call("GET", "/api/history", wallet=wallet,
                       params={"limit": limit})


@mcp.tool(annotations=_ro, description="Per-agent evaluation stats: report counts, stance distribution, average confidence, live-vs-snapshot data mix.")
async def get_agent_activity() -> str:
    return await _call("GET", "/api/agents/activity")


@mcp.tool(annotations=_ro, description="Connected Base wallet status for this user: address, verification, autopilot state, last sync/scan, tracked positions and value. Read-only tracking; the manager never holds keys. Pass wallet = the user's Base wallet address.")
async def get_wallet_status(wallet: Wallet = None) -> str:
    return await _call("GET", "/api/wallet/status", wallet=wallet)


@mcp.tool(annotations=_rw, description="Connect (or re-verify) the user's own Base wallet to track by address. Pass their address as both address and wallet: the book it tracks is theirs alone. Pass message+signature from the wallet for verified ownership; without them it is unverified read-only tracking of public balances.")
async def connect_wallet(address: str, message: str | None = None, signature: str | None = None) -> str:
    return await _call("POST", "/api/wallet/connect", wallet=address,
                       json={"address": address, "message": message, "signature": signature})


@mcp.tool(annotations=_rw, description="Read the user's wallet live on-chain USDC + tokenized-stock balances on Base via eth_call and replace the tracked holdings in their own book. Fails loudly if the Base RPC is unreachable — never invents balances. Pass wallet = the user's Base wallet address.")
async def sync_wallet(wallet: Wallet = None) -> str:
    return await _call("POST", "/api/wallet/sync", wallet=wallet)


@mcp.tool(annotations=_rw, description="Turn the autopilot monitoring agent on/off for the user's connected wallet (interval_minutes between scans, min 5). When on, it re-syncs balances, checks drift and files PENDING rebalance proposals — it never approves or executes anything; approval stays with the human. Pass wallet = the user's Base wallet address.")
async def set_autopilot(enabled: bool, wallet: Wallet = None, interval_minutes: int = 60) -> str:
    return await _call("POST", "/api/wallet/autopilot", wallet=wallet,
                       json={"enabled": enabled, "interval_minutes": interval_minutes})


@mcp.tool(annotations=_rw, description="BUY a tokenized stock on Base with the user's own connected wallet. Sizes the order from the reference price, files a pending proposal and returns exact `swaps` (wallet_address, from_token, to_token, from_amount, network). Then call your wallet MCP `swap` tool once per item — the user's wallet signs — and finish with record_execution. notional_usd is the dollar amount. Pass wallet = the user's Base wallet address.")
async def buy_stock(symbol: str, notional_usd: float, wallet: Wallet = None) -> str:
    return await _call("POST", "/api/wallet/trade", wallet=wallet,
                       json={"side": "buy", "symbol": symbol,
                             "notional_usd": notional_usd})


@mcp.tool(annotations=_rw, description="SELL a tokenized stock on Base from the user's own connected wallet. Give quantity (tokens) or notional_usd (dollars, converted at the reference price). Refuses a sell larger than the synced wallet position. Returns exact `swaps` for the wallet MCP `swap` tool; finish with record_execution. Pass wallet = the user's Base wallet address.")
async def sell_stock(symbol: str, wallet: Wallet = None, quantity: float | None = None,
                     notional_usd: float | None = None) -> str:
    body: dict = {"side": "sell", "symbol": symbol}
    if quantity is not None:
        body["quantity"] = quantity
    if notional_usd is not None:
        body["notional_usd"] = notional_usd
    return await _call("POST", "/api/wallet/trade", wallet=wallet, json=body)


@mcp.tool(annotations=_ro, description="Prepare (once) the exact swaps for a proposal and return them as wallet MCP `swap` arguments. Nothing moves: the user's own wallet signs each swap. Then record_execution with each leg's status and tx hash. Pass wallet = the user's Base wallet address.")
async def prepare_swaps(proposal_id: int, wallet: Wallet = None) -> str:
    return await _call("POST", f"/api/proposals/{proposal_id}/execution/prepare",
                       wallet=wallet)


@mcp.tool(annotations=_rw, description="Record what the user's wallet reported for prepared swaps. results = JSON list like [{\"leg_id\":1,\"status\":\"confirmed\",\"tx_hash\":\"0x…\"}]; status is confirmed or failed, tx_hash is the 32-byte Base transaction hash. Sets the proposal to executed / execution_partial / execution_failed. Pass wallet = the user's Base wallet address.")
async def record_execution(proposal_id: int, results: str, wallet: Wallet = None) -> str:
    try:
        parsed = json.loads(results)
    except Exception:
        return json.dumps({"status": 400, "body": {
            "detail": "results must be a JSON list of {leg_id, status, tx_hash}"}})
    if isinstance(parsed, dict):
        parsed = [parsed]
    return await _call("POST", f"/api/proposals/{proposal_id}/execution/record",
                       wallet=wallet, json={"results": parsed})


@mcp.tool(annotations=_rw, description="REBALANCE the user's own Base wallet in one call: sync on-chain balances, compute drift against the target policy, file a pending proposal and return the exact `swaps` (sells first: they fund the buys). Then call your wallet MCP `swap` tool per item and finish with record_execution. Pass wallet = the user's Base wallet address.")
async def rebalance(wallet: Wallet = None) -> str:
    return await _call("POST", "/api/wallet/rebalance", wallet=wallet, json={})


@mcp.tool(annotations=_ro, description="This user's policy: target weights per book, rebalance band, risk limits (max single order / 24h turnover / position cap) and notification webhook. Pass wallet = the user's Base wallet address.")
async def get_policy(wallet: Wallet = None) -> str:
    return await _call("GET", "/api/policy", wallet=wallet)


@mcp.tool(annotations=_rw, description="Set THIS user's target allocation. targets = JSON object {\"strategic\": {\"NVDAc\": 0.4, \"AAPLc\": 0.2}, \"tactical\": {\"AMDc\": 0.5}, \"cash\": {}}. Weights are 0..1 per book and must sum to at most 1.0 (the remainder is cash). band is the rebalance threshold as a fraction (0.05 = 5%). Get the user's confirmation before changing their policy. Pass wallet = the user's Base wallet address.")
async def set_targets(targets: str, wallet: Wallet = None, band: float | None = None) -> str:
    try:
        parsed = json.loads(targets)
    except Exception:
        return json.dumps({"status": 400, "body": {
            "detail": "targets must be a JSON object of {book: {symbol: weight}}"}})
    body: dict = {"targets": parsed}
    if band is not None:
        body["band"] = band
    return await _call("PUT", "/api/policy/targets", wallet=wallet, json=body)


@mcp.tool(annotations=_rw, description="Set THIS user's risk limits: risk = JSON object with any of max_order_usd (largest single order, dollars), max_daily_usd (24h turnover, dollars), max_position_pct (largest single asset share after a buy, 0..1). Limits are enforced before any order is sized. Pass wallet = the user's Base wallet address.")
async def set_risk_limits(risk: str, wallet: Wallet = None) -> str:
    try:
        parsed = json.loads(risk)
    except Exception:
        return json.dumps({"status": 400, "body": {
            "detail": "risk must be a JSON object of limit name -> number"}})
    return await _call("PUT", "/api/policy/risk", wallet=wallet, json={"risk": parsed})


@mcp.tool(annotations=_rw, description="Set the webhook this user's agent posts to when a proposal is filed, drift breaches the band, or an execution finishes. Send an empty string to turn it off. Pass wallet = the user's Base wallet address.")
async def set_notifications(webhook_url: str, wallet: Wallet = None) -> str:
    return await _call("PUT", "/api/policy/notify", wallet=wallet,
                       json={"webhook_url": webhook_url})


@mcp.tool(annotations=_ro, description="Cost basis and P&L for this user's book: per-position cost, market value, unrealized and realized P&L, plus totals. Pass wallet = the user's Base wallet address.")
async def get_performance(wallet: Wallet = None) -> str:
    return await _call("GET", "/api/performance", wallet=wallet)


@mcp.tool(annotations=_rw, description="Create a standing order for THIS user: kind limit_buy (fires when price <= trigger_price, needs notional_usd), limit_sell (price >= trigger_price, needs quantity) or dca_buy (buys notional_usd every interval_days). A match files a normal PENDING proposal — the wallet still signs. Pass wallet = the user's Base wallet address.")
async def create_standing_order(kind: str, symbol: str, wallet: Wallet = None,
                                notional_usd: float | None = None,
                                quantity: float | None = None,
                                trigger_price: float | None = None,
                                interval_days: int | None = None,
                                book: str = "strategic") -> str:
    body = {"kind": kind, "symbol": symbol, "book": book}
    for key, value in (("notional_usd", notional_usd), ("quantity", quantity),
                       ("trigger_price", trigger_price), ("interval_days", interval_days)):
        if value is not None:
            body[key] = value
    return await _call("POST", "/api/orders", wallet=wallet, json=body)


@mcp.tool(annotations=_ro, description="List this user's standing orders (limit buys/sells and DCA schedules) with status, trigger, schedule and last proposal. Pass wallet = the user's Base wallet address.")
async def list_standing_orders(wallet: Wallet = None) -> str:
    return await _call("GET", "/api/orders", wallet=wallet)


@mcp.tool(annotations=_rw, description="Cancel one of this user's active standing orders by id. Pass wallet = the user's Base wallet address.")
async def cancel_standing_order(order_id: int, wallet: Wallet = None) -> str:
    return await _call("DELETE", f"/api/orders/{order_id}", wallet=wallet)


@mcp.tool(annotations=_rw, description="Evaluate this user's active standing orders now: compares the reference price with each trigger (and the calendar with each DCA schedule) and files pending proposals for the ones that fire, returning their swaps. Pass wallet = the user's Base wallet address.")
async def run_standing_orders(wallet: Wallet = None) -> str:
    return await _call("POST", "/api/orders/run", wallet=wallet)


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
