# base-stock — Portfolio Manager

AI portfolio manager for Coinbase-issued tokenized stocks on Base. Six
specialized agents research, debate, check risk and decide; a deterministic
allocation engine turns decisions into rebalance proposals; **you** approve
and execute with your own wallet.

## Install the agent on any LLM

The agent is an MCP server — Claude Desktop, Claude Code, ChatGPT (connectors)
or any MCP client can use it. Full instructions and the workflow live in
[skills/base-stock/SKILL.md](skills/base-stock/SKILL.md).

Stdio (Claude Desktop / Claude Code), from the `api/` directory:

```json
{"mcpServers": {"base-stock": {
    "command": "python3", "args": ["-m", "app.mcp_server"],
    "cwd": "/path/to/base-stock/api"}}}
```

Streamable HTTP (ChatGPT / web clients, or any remote client): the deployed
API mounts the MCP app at `/mcp` on the same port as the REST API, protected by
`Authorization: Bearer $MCP_AUTH_TOKEN` (set that on the host; without it the
path answers 503). Standalone: `python3 -m app.mcp_server --http`.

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
