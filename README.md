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

Streamable HTTP (ChatGPT / web clients): `python3 -m app.mcp_server --http`.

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

The manager never holds keys and never signs swaps. Users connect their own
wallet manually with **Coinbase Wallet MCP** in their LLM client and execute
approved plans there. Optional read-only tracking (`connect_wallet` →
`sync_wallet` → `set_autopilot`) lets the agent watch balances and file
pending proposals on a schedule.

## Layout

- `api/` — FastAPI + Postgres: agents, debate, CIO, allocation engine, MCP server (`app/mcp_server.py`)
- `web/` — Next.js dashboard
- `skills/base-stock/` — skill + automation workflow for any LLM client
- `PLAN.md` / `BUILD_LOG.md` — build plan and dated log
