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
- **Each user gets a private book, keyed to their own wallet.** Users already
  connected their Base wallet in their own LLM (Base wallet MCP), so that
  address is their identity: pass it as the `wallet` argument to any
  portfolio or wallet tool and it selects their portfolio, proposals and
  tracked wallet — no key to copy. A personal API key from `POST /api/keys`
  still works and owns its own separate book.

## Install (once, per LLM client)

The agent is an MCP server exposing 37 typed tools at

```
https://base-stock-production.up.railway.app/mcp
```

**Step 1 — add the server.** Everything works immediately: research is
public, and portfolio tools use the user's own wallet address.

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

**Step 2 — tell the model the wallet address** the user connected in their own
wallet app / Base wallet MCP, e.g. *"my wallet is 0xAbC…123"*. The model passes
it as `wallet` on every portfolio tool (`get_portfolio`, `sync_wallet`, …):
that address is the key to their book. Same address, same book, on any device
and any client; a different address is a different book. A first-time book is
empty (404) until `connect_wallet` + `sync_wallet` loads real on-chain balances
(or a seeded book is created server-side for that address).

**Optional — a personal key instead of the address.** `POST /api/keys`
returns `bsk_…` (shown once); reconnect with it so the portfolio tools act on
that key's book, entirely separate from any wallet-keyed book:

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

Any HTTP MCP client works the same way: URL above, either the `wallet`
argument on the tool call or the headers `Authorization: Bearer <key>` /
`X-API-Key: <key>` (a key wins over a wallet argument). On plain REST, the
wallet is the `X-Wallet-Address` header or `?wallet=0x…` query parameter.
Replacing a key is the same two-step: mint one with `POST /api/keys`, reconnect
with the new one.

**Other model APIs (OpenAI/Anthropic function calling, LangGraph, your own
loop).** Use the REST endpoints the tools proxy: interactive schema at
`https://base-stock-production.up.railway.app/docs`, machine schema at
`/openapi.json`, one `POST /api/...` per tool, `X-Wallet-Address: 0x…` for the
user's own book or `Authorization: Bearer bsk_…`. A new key is
`POST /api/keys`.

**Local stdio (same machine, no network).**

```json
{"mcpServers": {"base-stock": {
    "command": "python3", "args": ["-m", "app.mcp_server"],
    "cwd": "/path/to/base-stock/api",
    "env": {"BASE_STOCK_API_KEY": "bsk_..."}}}}
```

`claude mcp add base-stock -- python3 -m app.mcp_server` (run inside `api/`).
Needs `DATABASE_URL`. Without `BASE_STOCK_API_KEY`, research tools work and
portfolio tools use the `wallet` argument; there is no shared or demo book.
`python3 -m app.schema` brings the database up to date.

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
   the caller's book, drift vs targets and the deterministic trade plan: pass
   `wallet` = the user's Base wallet address. A brand-new book is empty (404):
   `connect_wallet` + `sync_wallet` loads real on-chain balances.
5. **Propose** — `create_proposal` files a PENDING rebalance proposal.
   Nothing moves until approved.
6. **Buy or sell** — `buy_stock(symbol, notional_usd, wallet)` or
   `sell_stock(symbol, quantity|notional_usd, wallet)` sizes the order from
   the reference price and returns exact `swaps` for the user's wallet (see
   below). `rebalance(wallet)` does a whole pass in one call.
7. **Approve** — `approve_proposal(id)` applies the plan to the *simulated*
   book only. For the user's real wallet, execute through their wallet MCP
   (below), not with approval.
8. **Reject** — `reject_proposal(id)` if the human declines.

## Trading the user's real wallet

The manager never signs. Buys and sells run as three deterministic steps:

1. **Size** — `buy_stock` / `sell_stock` / `rebalance`. Quantity comes from
   the labeled reference price, never from you. Sells are capped at the
   synced on-chain position, buys at the synced USDC; if the sync failed the
   response says `balance_sync.status = "failed"` and the funds check was
   skipped.
2. **Swap** — the response contains `swaps`, one per leg:

   ```json
   {"leg_id": 12, "side": "buy", "symbol": "NVDAc",
    "wallet_address": "0x…", "from_token": "0x8335…", "to_token": "0xb200…",
    "from_amount": "50000000", "min_out": "48350000", "slippage_bps": 50,
    "network": "base"}
   ```

   Call the user's wallet MCP `swap` tool once per leg with exactly those
   fields (`from_amount` is base units: USDC has 6 decimals, stocks 8) and
   pass `min_out` as the swap's minimum received — the quote is only valid
   down to that floor, `slippage_bps` is the tolerance it encodes.
   Buys spend an exact USDC amount; sells spend an exact token quantity.
   Sells come first: they fund the buys. The user approves each swap in their
   wallet — that signature is the real approval.
3. **Record** — `record_execution(proposal_id, results, wallet)` with
   `[{"leg_id": 12, "status": "confirmed", "tx_hash": "0x…"}]` per leg
   (`failed` when the wallet refused). The proposal ends `executed`,
   `execution_partial` or `execution_failed`, and the tx hash is stored.
   Then `sync_wallet` to refresh the book from the chain.

`prepare_swaps(proposal_id, wallet)` re-shows the legs of any proposal
(including one from `create_proposal` or autopilot) without duplicating them.
Never claim a trade happened before `record_execution` has a tx hash.

## Wallet (the user's, never yours)

The manager holds no keys. Every user connects their own wallet manually
with **Coinbase Wallet MCP** in their own LLM client: they sign every swap,
and execution results live in that client.

Optional read-only tracking (server side): `connect_wallet(address)` →
`sync_wallet` reads on-chain Base balances via `eth_call` → `set_autopilot`
turns on the monitoring agent, which re-syncs, checks drift and files
pending proposals on an interval. It never approves or executes. All of it is
scoped to the caller's book — the `wallet` address, or the personal key — so
one user's wallet and holdings never appear in another's book.

If the deployment has `WALLET_MCP_URL` configured, `approve_proposal(id,
mode="wallet")` can route the approved plan through Coinbase Wallet MCP
server-side — the user's wallet still signs every swap, and a failed leg
stops the run with the proposal left pending.

## Policy and limits (per book)

Each wallet's book has its own policy; read it with `get_policy(wallet)`.

- `set_targets(targets, wallet, band)` — weights per book
  (`{"strategic": {"NVDAc": 0.4}, "tactical": {"AMDc": 0.5}, "cash": {}}`),
  0–1 each and summing to at most 1.0, plus the rebalance band. Get the user's
  confirmation before changing their policy.
- `set_risk_limits(risk, wallet)` — `max_order_usd`, `max_daily_usd`,
  `max_position_pct`; enforced before any order is sized.
- `set_notifications(webhook_url, wallet)` — posts `proposal.created`,
  `drift.breach` and `execution.*`.
- `get_performance(wallet)` — cost basis, realized and unrealized P&L.
- Standing orders: `create_standing_order(kind, symbol, wallet, …)` with
  `limit_buy` (fires at or below `trigger_price`), `limit_sell` (at or above)
  or `dca_buy` (every `interval_days`); `list_standing_orders`,
  `cancel_standing_order`, `run_standing_orders` evaluate them now. A trigger
  files a normal pending proposal — the wallet still signs.

A reference price older than the deployment's `MAX_PRICE_AGE_MINUTES` is
refused; pass `allow_stale: true` only when the user explicitly accepts it.

## Automation

The recurring loop (run it on a schedule or leave autopilot on):

1. `sync_wallet` (if tracking) → 2. `get_drift` → 3. if any position drifts
beyond its band, `run_research` on the movers → 4. `rebalance` (or
`create_proposal`) → 5. notify the human with the legs and wait; they sign the
`swaps` in their wallet, then you `record_execution` and `sync_wallet`.

Guardrails: one pending proposal per book; approval is always human;
balances come from on-chain reads, never invented; every action lands in
the append-only audit log (`get_history`).
