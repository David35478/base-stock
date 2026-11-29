# base-stock — Portfolio Manager

AI portfolio manager for Coinbase-issued tokenized stocks on Base. Six
specialized agents research, debate, check risk and decide; a deterministic
allocation engine turns decisions into rebalance proposals; **you** approve
and execute with your own wallet.

## Install the agent on any LLM

The agent is an MCP server — Claude Desktop, Claude Code, ChatGPT (connectors)
or any MCP client can use it. Full instructions and the workflow live in
[skills/base-stock/SKILL.md](skills/base-stock/SKILL.md).

**Open to every user.** One deployment serves everyone: the server is
`https://base-stock-production.up.railway.app/mcp`, research tools work with
no key, and each user's portfolio is keyed to the Base wallet address they
already connected in their own LLM — the model passes it as the `wallet`
argument on every portfolio tool, so nothing needs signing up for. A personal
key (`register_key` / `POST /api/keys`, then `Authorization: Bearer bsk_...`)
remains available and owns its own separate book. No shared secret, no
operator involvement.

Stdio (Claude Desktop / Claude Code), from the `api/` directory:

```json
{"mcpServers": {"base-stock": {
    "command": "python3", "args": ["-m", "app.mcp_server"],
    "cwd": "/path/to/base-stock/api",
    "env": {"BASE_STOCK_API_KEY": "bsk_..."}}}}
```

Streamable HTTP: the deployed API mounts the MCP app at `/mcp` on the same
port as the REST API. Standalone: `python3 -m app.mcp_server --http`.
`MCP_AUTH_TOKEN` is optional now and only kept for old clients: when set, that
one token still maps to the shared demo book.

## Run it

Requires Python 3.12+ and Postgres (`DATABASE_URL`).

```bash
cd api
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --port 8000   # dashboard API + health at /api/health
```

Deployed (Railway): the root `Dockerfile` builds the API; set `DATABASE_URL`
to your public Postgres URL.

## Wallet

Two ways to trade, both with the user's own keys:

- **Manual (recommended):** each user connects their own wallet with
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
- **Server wallet mode (optional):** if the host sets `WALLET_MCP_URL`,
  approving a proposal with `mode: "wallet"` routes real USDC swaps through
  Coinbase Wallet MCP — the user's wallet still signs; a failed leg stops
  the run and the proposal stays pending. Requires a verified wallet
  (`POST /api/wallet/connect`).

Read-only tracking: `connect_wallet` → `sync_wallet` → `set_autopilot`
lets the agent watch balances and file pending proposals on a schedule.

## Layout

- `api/` — FastAPI + Postgres: agents, debate, CIO, allocation engine, MCP server (`app/mcp_server.py`)
- `web/` — Next.js dashboard
- `skills/base-stock/` — skill + automation workflow for any LLM client
- `PLAN.md` / `BUILD_LOG.md` — build plan and dated log
