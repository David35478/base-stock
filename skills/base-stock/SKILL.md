---
name: base-stock
description: Portfolio Manager for Coinbase tokenized stocks on Base — run the six-agent research team, get CIO decisions, check drift and file rebalance proposals through the base-stock MCP server. Use when the user asks to research a tokenized stock, review their portfolio, or rebalance.
---

# base-stock — Portfolio Manager skill

An agent-managed rebalancer for Coinbase-issued tokenized stocks on Base
(NVDAc, AAPLc, AMDc and the rest of the tradable universe). You (the LLM)
act as the portfolio team; the human always approves and executes.

## Install (once, per LLM client)

The agent is an MCP server exposing 25 typed tools. Pick whichever transport
your client speaks.

**A. Hosted (any remote MCP client — ChatGPT connectors, Claude Desktop with
a tunnel, Cursor, LangGraph, your own loop)**

The deployed API serves the tools at `/mcp` (streamable HTTP, same
process/port as the REST API):

- URL: `https://<your-railway-domain>/mcp`
- Header: `Authorization: Bearer <MCP_AUTH_TOKEN>` — the value the deployment
  was configured with. Without it the endpoint answers 401; if the server has
  no `MCP_AUTH_TOKEN` set it answers 503 and stays off.

Client snippets:

```jsonc
// Claude Desktop (claude_desktop_config.json) via mcp-remote bridge
{"mcpServers": {"base-stock": {"command": "npx", "args": [
  "-y", "mcp-remote", "https://<your-railway-domain>/mcp",
  "--header", "Authorization: Bearer ${MCP_AUTH_TOKEN}"]}}}
```

```bash
# Claude Code
claude mcp add --transport http base-stock https://<your-railway-domain>/mcp \
  --header "Authorization: Bearer $MCP_AUTH_TOKEN"
```

```python
# Python (official mcp SDK) — also what an agent loop / LangGraph node uses
import httpx, anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def run():
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {TOKEN}"}) as h:
        async with streamable_http_client("https://<domain>/mcp", http_client=h) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await s.call_tool("get_portfolio", {})
```

For a plain function-calling model (OpenAI/Anthropic `tools=[...]`) instead of
an MCP client, use the REST API the tools proxy: interactive schema at
`https://<your-railway-domain>/docs`, machine schema at `/openapi.json`, one
`POST /api/...` per tool. Same database, same audit log.

**B. Local stdio (no network, same machine)**

```json
{"mcpServers": {"base-stock": {
    "command": "python3", "args": ["-m", "app.mcp_server"],
    "cwd": "/path/to/base-stock/api"}}}
```
`claude mcp add base-stock -- python3 -m app.mcp_server` (run inside `api/`),
then `alembic upgrade head` once. Needs `DATABASE_URL`.

**C. Standalone HTTP without the REST app**

`cd api && python3 -m app.mcp_server --http --port 8001` serves the same
tools (no bearer auth — put it behind your own proxy).

The API needs `DATABASE_URL` (Postgres). Model keys, when used for live
research, come from the server environment (`OPENAI_API_KEY` or
`ANTHROPIC_API_KEY`) — never from the client.

## Workflow

1. **Find the asset** — `search_markets("NVIDIA")` → ticker, feed, pool.
2. **Research** — `run_research(symbol)` runs all six agents (fundamental,
   sentiment, technician, valuation, debate, risk) and the CIO decision.
   Takes about a minute; use `list_research_runs` / `get_research_run` if you
   polled `run_research`.
3. **Read the verdict** — `get_decision(symbol)`: BUY/HOLD/SELL, conviction,
   the debate and the risk checks behind it.
4. **Portfolio** — `get_portfolio`, `get_drift`, `get_allocation_plan` show
   the book, drift vs targets and the deterministic trade plan.
5. **Propose** — `create_proposal` files a PENDING rebalance proposal.
   Nothing moves until approved.
6. **Approve** — with the human's explicit yes, `approve_proposal(id)` applies
   the plan to the simulated portfolio. Never approve without a human
   confirmation in the conversation.
7. **Reject** — `reject_proposal(id)` if the human declines.

## Wallet (the user's, never yours)

The manager holds no keys. Every user connects their own wallet manually
with **Coinbase Wallet MCP** in their own LLM client: they sign every swap,
and execution results live in that client.

Optional read-only tracking (server side): `connect_wallet(address)` →
`sync_wallet` reads on-chain Base balances via `eth_call` → `set_autopilot`
turns on the monitoring agent, which re-syncs, checks drift and files
pending proposals on an interval. It never approves or executes.

If the deployment has `WALLET_MCP_URL` configured, `approve_proposal(id,
mode="wallet")` can route the approved plan through Coinbase Wallet MCP
server-side — the user's wallet still signs every swap, and a failed leg
stops the run with the proposal left pending.

## Automation

The recurring loop (run it on a schedule or leave autopilot on):

1. `sync_wallet` (if tracking) → 2. `get_drift` → 3. if any position drifts
beyond its band, `run_research` on the movers → 4. `create_proposal` →
5. notify the human with the proposal summary and wait for their decision.

Guardrails: one pending proposal per book; approval is always human;
balances come from on-chain reads, never invented; every action lands in
the append-only audit log (`get_history`).
