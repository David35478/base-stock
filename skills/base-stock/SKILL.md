---
name: base-stock
description: Portfolio Manager for Coinbase tokenized stocks on Base — run the six-agent research team, get CIO decisions, and keep a private simulated book with drift checks and approval-gated rebalance proposals through the base-stock MCP server. Use when the user asks to research a tokenized stock, review their portfolio, or rebalance.
---

# base-stock — Portfolio Manager skill

An agent-managed rebalancer for Coinbase-issued tokenized stocks on Base
(NVDAc, AAPLc, AMDc and the rest of the tradable universe). You (the LLM)
act as the portfolio team; the human always approves and executes.

## Open to every user

One deployment serves everyone. No invitation, no admin, no shared secret:

- **Research is public.** Market data, the six agents, the debate and CIO
  decisions work with no key at all.
- **Each user gets a private book.** One personal API key owns one portfolio,
  one proposal list and one tracked wallet. Keys are created by the user
  through the `register_key` tool (or `POST /api/keys`), never handed out by
  an operator.

## Install (once, per LLM client)

The agent is an MCP server exposing 26 typed tools at

```
https://base-stock-production.up.railway.app/mcp
```

**Step 1 — add the server, no key yet.** Research tools work immediately.

```jsonc
// Claude Desktop (claude_desktop_config.json), via the mcp-remote bridge
{"mcpServers": {"base-stock": {"command": "npx", "args": [
  "-y", "mcp-remote", "https://base-stock-production.up.railway.app/mcp"]}}}
```

```bash
# Claude Code
claude mcp add --transport http base-stock \
  https://base-stock-production.up.railway.app/mcp
```

**Step 2 — create the user's own key.** Ask the model to run `register_key`.
It answers with `api_key` (shown once) and the `owner_id` of the new book.
The key is a plain string starting with `bsk_`.

**Step 3 — reconnect with the key** so the portfolio tools act on that book:

```bash
claude mcp remove base-stock
claude mcp add --transport http base-stock \
  https://base-stock-production.up.railway.app/mcp \
  --header "Authorization: Bearer bsk_..."
```

```jsonc
// Claude Desktop: same config plus a header
{"mcpServers": {"base-stock": {"command": "npx", "args": [
  "-y", "mcp-remote", "https://base-stock-production.up.railway.app/mcp",
  "--header", "Authorization: Bearer bsk_..."]}}}
```

Any HTTP MCP client works the same way: URL above, header
`Authorization: Bearer <key>` (or `X-API-Key: <key>`). Replacing a key is the
same two-step: call `register_key` again, reconnect with the new one.

**Other model APIs (OpenAI/Anthropic function calling, LangGraph, your own
loop).** Use the REST endpoints the tools proxy: interactive schema at
`https://base-stock-production.up.railway.app/docs`, machine schema at
`/openapi.json`, one `POST /api/...` per tool, same key header. A new key is
`POST /api/keys`.

**Local stdio (same machine, no network).**

```json
{"mcpServers": {"base-stock": {
    "command": "python3", "args": ["-m", "app.mcp_server"],
    "cwd": "/path/to/base-stock/api",
    "env": {"BASE_STOCK_API_KEY": "bsk_..."}}}}
```

`claude mcp add base-stock -- python3 -m app.mcp_server` (run inside `api/`).
Needs `DATABASE_URL`; without `BASE_STOCK_API_KEY` it works on the shared
demo book. `python3 -m app.schema` brings the database up to date.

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
   the caller's book, drift vs targets and the deterministic trade plan. A
   brand-new book is empty (404): `add_holding` seeds it, `connect_wallet` +
   `sync_wallet` loads real on-chain balances.
5. **Propose** — `create_proposal` files a PENDING rebalance proposal.
   Nothing moves until approved.
6. **Approve** — with the human's explicit yes, `approve_proposal(id)` applies
   the plan to that user's simulated book. Never approve without a human
   confirmation in the conversation.
7. **Reject** — `reject_proposal(id)` if the human declines.

## Wallet (the user's, never yours)

The manager holds no keys. Every user connects their own wallet manually
with **Coinbase Wallet MCP** in their own LLM client: they sign every swap,
and execution results live in that client.

Optional read-only tracking (server side): `connect_wallet(address)` →
`sync_wallet` reads on-chain Base balances via `eth_call` → `set_autopilot`
turns on the monitoring agent, which re-syncs, checks drift and files
pending proposals on an interval. It never approves or executes. Both are
scoped to the caller's key, so one user's wallet never appears in another's
book.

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
