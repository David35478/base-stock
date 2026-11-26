---
name: base-stock
description: Portfolio Manager for Coinbase tokenized stocks on Base — run the six-agent research team, get CIO decisions, check drift and file rebalance proposals through the base-stock MCP server. Use when the user asks to research a tokenized stock, review their portfolio, or rebalance.
---

# base-stock — Portfolio Manager skill

An agent-managed rebalancer for Coinbase-issued tokenized stocks on Base
(NVDAc, AAPLc, AMDc and the rest of the tradable universe). You (the LLM)
act as the portfolio team; the human always approves and executes.

## Install (once, per LLM client)

The agent is an MCP server. Any MCP client can install it:

- **Claude Desktop / any stdio client** (`claude_desktop_config.json`):
  ```json
  {"mcpServers": {"base-stock": {
      "command": "python3", "args": ["-m", "app.mcp_server"],
      "cwd": "/path/to/base-stock/api"}}}
  ```
- **Claude Code**: `claude mcp add base-stock -- python3 -m app.mcp_server` (run inside `api/`)
- **ChatGPT / web clients**: run the server with `--http` (streamable HTTP) and add the URL under Connectors.
- **Hosted**: the deployed API already serves the tools; point the client at its URL.

The API needs `DATABASE_URL` (Postgres). Model keys, when used for live
research, come from the server environment (`OPENAI_API_KEY` or
`ANTHROPIC_API_KEY`) — never from the client.

## Workflow

1. **Find the asset** — `search_markets("NVIDIA")` → ticker, feed, pool.
2. **Research** — `run_research(symbol)` runs all six agents (fundamental,
   sentiment, technician, valuation, debate, risk) and the CIO decision.
   Takes about a minute; use `get_run_status` if you polled `run_research`.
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
