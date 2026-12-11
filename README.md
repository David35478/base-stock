# base-stock — Portfolio Manager

AI portfolio manager for Coinbase-issued tokenized stocks on Base. Six
specialized agents research, debate, check risk and decide; a deterministic
allocation engine turns decisions into rebalance proposals and trades. The user
brings **their own separate agent wallet** (a hot wallet funded for trading,
kept apart from their main wallet), so a buy, sell, rebalance or due DCA order
is signed and broadcast by the server with no per-trade tap. A client that
prefers manual signing can still receive the exact swap legs and sign them in
its own wallet MCP instead.

## Install the agent on any LLM

The agent is an MCP server — Claude Desktop, Claude Code, ChatGPT (connectors)
or any MCP client can use it. Full instructions and the workflow live in
[skills/base-stock/SKILL.md](skills/base-stock/SKILL.md).

**Open to every user.** One deployment serves everyone: the server is
`https://base-stock-production.up.railway.app/mcp`, research tools work with
no key, and each user's portfolio is keyed to the Base wallet address they
already connected in their own LLM — the model passes it as the `wallet`
argument on every portfolio tool, so nothing needs signing up for. A personal
key (`POST /api/keys`, then `Authorization: Bearer bsk_...`) remains available
as a REST fallback and owns its own separate book. There is no shared or demo
book: a request with neither a wallet nor a key is research-only. No shared
secret, no operator involvement.

### Setup, step by step

1. **Add the connector** in the LLM client: name `base-stock`, URL
   `https://base-stock-production.up.railway.app/mcp`, no authentication.
   (Claude: Settings → Connectors → Add custom connector. ChatGPT: Settings →
   Connectors → Advanced → Developer mode → Add.)
2. **Give it your Base address** — the same address your wallet app or Base
   Wallet MCP already uses. That address is the key to your private book:
   same address, same book, on any client. Nothing to sign up for.
3. **Load the book**: the agent calls `connect_wallet` then `sync_wallet`, and
   your real on-chain holdings and USDC appear on the dashboard.
4. **Register the agent wallet once** (only if you want automatic execution):
   tell the agent *"use this wallet for trading: 0x<private key>"* and it calls
   `register_agent_wallet(private_key="0x…", wallet=0x…)`. The key is encrypted
   at rest, never returned by any tool, and never leaves the server. Fund that
   wallet with USDC on Base so there is something to trade with.
5. **Check it**: *"is my agent wallet ready?"* → `get_agent_wallet` must answer
   `registered: true, enabled: true`. Then ask for a quote before a real trade:
   *"what would $20 of NVDAc cost right now?"* (`search_markets` →
   `get_asset`).

Never send a seed phrase, a main-wallet key or funds beyond what you are
willing to lose; the agent wallet is a separate hot wallet by design.

### Example prompts

```
what tokenized stocks are on Base?                     → search_markets
research AMDc and tell me if it's a buy                → search_markets → run_research(address) → get_decision(run_id)
how's my portfolio?                                    → get_wallet_status → get_portfolio
buy $50 of NVDA                                       → buy_stock (agent wallet signs)
sell half my AAPLc                                     → sell_stock
rebalance me back on target                            → rebalance (sells fund the buys)
buy $50 of NVDA every week                             → create_standing_order(dca_buy)
buy if NVDAc drops below $120                          → create_standing_order(limit_buy)
make it 40% NVDAc, 20% AAPLc                           → set_targets → rebalance
don't risk more than $200 a trade                      → set_risk_limits
how much have I made?                                  → get_performance
what did you do while I was away?                      → get_history / get_agent_activity
```

### Configuration (environment)

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | local Postgres | Book, policy, proposals, audit log |
| `AGENT_WALLET_SECRET` | derived from `DATABASE_URL` | Keystore password for stored agent-wallet keys — set it explicitly in production and keep it stable, or stored keys become undecryptable |
| `STANDING_ORDERS_INTERVAL_SECONDS` | `300` | How often the service checks due DCA schedules |
| `SLIPPAGE_BPS` | `50` | Slippage carried into each swap's `min_out` |
| `MAX_PRICE_AGE_MINUTES` | `1440` | Refuse to size on an older reference price |
| `MCP_ALLOWED_HOSTS` | unset | Optional comma-separated Host allowlist for `/mcp` |

Stdio (Claude Desktop / Claude Code), from the `api/` directory:

```json
{"mcpServers": {"base-stock": {
    "command": "python3", "args": ["-m", "app.mcp_server"],
    "cwd": "/path/to/base-stock/api",
    "env": {"BASE_STOCK_API_KEY": "bsk_..."}}}}
```

Streamable HTTP: the deployed API mounts the MCP app at `/mcp` on the same
port as the REST API. Standalone: `python3 -m app.mcp_server --http`.

## Run it

Requires Python 3.12+ and Postgres (`DATABASE_URL`).

```bash
cd api
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --port 8000   # dashboard API + health at /api/health
```

Deployed (Railway): the root `Dockerfile` builds the API from `python:3.12-slim`,
installs `api/requirements.txt`, and the container starts
`alembic upgrade head && uvicorn app.main:app` on `$PORT`. The dashboard and
skill live in the same repo.

## Deploy and roll back

CI never holds the production key. A deploy is one push to `main`; Railway
rebuilds the image, boots it, and only sends traffic once `/api/health` answers.

1. Merge to `main` (`git push origin main`). Railway's GitHub integration picks
   the commit up; with the CLI: `railway up --service api`, or
   `railway redeploy` for the current build.
2. Confirm the commit is live before reporting success:
   `curl -s https://base-stock-production.up.railway.app/api/health` → `200`,
   and `POST /mcp` `initialize` → `200` with a tool list.
3. Migrations run at boot (`alembic upgrade head`); every migration in
   `api/alembic/versions/` must be additive-first (new nullable columns before
   a backfill, drops in a later release) so a rollback can return to the
   previous image.

**Rollback:** Railway dashboard → Deployments → the previous successful
deployment → **Redeploy** (or `railway rollback`). Code rollback is
`git revert <sha> && git push origin main`; never force-push `main`. If a
schema change cannot go back, roll forward with a new migration instead, and
say so in the deployment note. Agent-wallet keys stay readable as long as
`AGENT_WALLET_SECRET` is unchanged — changing it is a breaking change, not a
rollback.

## Wallet

Three ways to trade, all with the user's own keys:

- **Manual (fallback):** each user connects their own wallet with
  **Coinbase Wallet MCP** in their LLM client and signs every swap there.
  Trading goes `buy_stock` / `sell_stock` / `rebalance` → the response's
  `swaps` list (exact `wallet_address`, `from_token`, `to_token`,
  `from_amount` base units, `network: base`) → the wallet MCP `swap` tool
  once per leg → `record_execution` with each leg's status and tx hash.
  REST equivalents: `POST /api/wallet/trade`, `POST /api/wallet/rebalance`,
  `POST /api/proposals/{id}/execution/prepare`,
  `POST /api/proposals/{id}/execution/record`
  (`api/app/trading.py`: sizes from the reference price, caps sells at the
  synced position and buys at the synced USDC, and never edits the book —
  the chain does, via `sync_wallet`).
- **Automatic (the user's own separate agent wallet):** the user registers the
  private key of a hot wallet funded for trading and kept apart from their main
  wallet — `POST /api/agent-wallet` (MCP `register_agent_wallet`). From then on
  `buy_stock`, `sell_stock`, `rebalance` and due DCA orders sign and send their
  prepared swaps from that wallet themselves: the server signs with
  `AGENT_WALLET_SECRET`-encrypted keystore material and broadcasts to Base
  through the Aerodrome router, so no per-trade tap is needed. The key is never
  returned; `DELETE /api/agent-wallet` forgets it. `GET /api/agent-wallet`
  reports the address and when it last signed.
- **Server wallet mode (optional):** if the host sets `WALLET_MCP_URL`,
  approving a proposal with `mode: "wallet"` routes real USDC swaps through
  Coinbase Wallet MCP — the user's wallet still signs; a failed leg stops
  the run and the proposal stays pending. Requires a verified wallet
  (`POST /api/wallet/connect`).

Read-only tracking: `connect_wallet` → `sync_wallet` → `set_autopilot`
lets the agent watch balances and file pending proposals on a schedule.

## Policy, risk and automation

Every book carries its own policy row (`api/app/policy.py`), edited from the
dashboard's **Policy** page or the `get_policy` / `set_targets` /
`set_risk_limits` / `set_notifications` tools:

- **Targets and band:** weights per book (0–1, remainder is cash) and the
  rebalance threshold. Drift, plans, proposals and autopilot all read it.
- **Risk limits:** `max_order_usd`, `max_daily_usd` (rolling 24h turnover) and
  `max_position_pct`, enforced in `trading.size_order` before a proposal is
  filed.
- **Price freshness:** sizing refuses a reference price older than
  `MAX_PRICE_AGE_MINUTES` (default 1440) unless the caller passes
  `allow_stale: true`; the response says the price's age.
- **Slippage:** every prepared leg carries `min_out` (reference output minus
  `SLIPPAGE_BPS`, default 50) and that bps value, for the wallet to enforce.
- **Notifications:** a per-owner webhook receives `proposal.created`,
  `drift.breach` and `execution.*` events.
- **Cost basis and P&L:** confirmed executions build an average-cost book;
  `GET /api/performance` returns realized and unrealized P&L.
- **Standing orders:** limit buys/sells and DCA schedules
  (`POST /api/orders`) file normal pending proposals when they trigger. DCA
  schedules are checked by the service itself every
  `STANDING_ORDERS_INTERVAL_SECONDS` (default 300); limit orders evaluate on
  `POST /api/orders/run` or the `run_standing_orders` tool.

Manual holdings are retired: `POST/DELETE /api/portfolio/holdings` return 410.
The chain is the source of truth — use `POST /api/wallet/sync`.

## Layout

- `api/` — FastAPI + Postgres: agents, debate, CIO, allocation engine, MCP server (`app/mcp_server.py`)
- `web/` — Next.js dashboard
- `skills/base-stock/` — skill + automation workflow for any LLM client
- `PLAN.md` / `BUILD_LOG.md` — build plan and dated log
