# PLAN — Portfolio Manager (AfterHours / Base tokenized stocks)

## Goal and users
A professional, multi-agent investment management dashboard for tokenized stocks on Base
(Coinbase B20 assets). Users explore supported assets, run AI research workflows (six agents),
manage Strategic + Tactical simulated portfolios, and approve rebalancing proposals.
"Working" for the MVP = acceptance criteria 1–11 in the brief (explore assets, demo portfolio,
agent workflow, CIO decision, rebalance proposal, approve/reject, audit history).

## Scope
- In scope (eventually): 8 UI sections, FastAPI backend, Postgres, provider adapter for
  Coinbase Tokenized Stocks API, six agents, deterministic quant engine, rebalancing engine,
  decision history with audit log.
- Explicitly out of scope for now: real trade execution, wallet private keys, US users trading,
  LLM financial arithmetic, fabricated data. Simulated portfolios are always labeled.

## Architecture
- Frontend: **Next.js 15 + TypeScript + Tailwind v4** in `web/` (reason: Vercel-native, the user
  already deploys this repo to Vercel). Design direction: "Technical Instrument" (dark mono,
  accent `#3ECF8E`, background `#0E1214`) per the selected design spec.
- Backend: **FastAPI + SQLAlchemy 2 + Pydantic v2** in `api/` on :8000 (reason: spec-mandated
  Python quant engine; keeps market-data layer independent of the frontend).
- DB: **PostgreSQL** via `DATABASE_URL` (local service now; Neon/Vercel later — same interface).
  Migrations with Alembic.
- Market data: provider adapter (`api/app/providers/`) — `CoinbaseProvider` (live
  `https://api.coinbase.com/v1/tokenized-stocks`) with fallback `SnapshotProvider` (labeled
  `discovery/tokens.json` demo data). Every row records `source` + `fetched_at`; freshness shown in UI.
- Quant: deterministic Python functions (allocation, drift, value) — never the LLM.
- Agent orchestration: Phase 2+, typed state objects; LLM provider configurable via env.
- Auth: none in Phase 1 (single-user demo portfolio); portfolio data is labeled simulated.
- Secrets: none required in Phase 1. `COINBASE_API_KEY`/`DATABASE_URL` read from env if present.

## Data model (Phase 1)
- `assets` — contract_address (PK), symbol, name, decimals, icon_url, isin, description,
  total_supply, chain, source, fetched_at, raw jsonb.
- `holdings` — id, book (`strategic`|`tactical`|`cash`), asset address (nullable for cash),
  quantity, label (`demo`), created_at. Seeded demo portfolio only.
- `audit_log` — id, actor, action, payload jsonb, created_at (every decision/approval recorded).

## APIs (Phase 1)
- `GET /health` · `GET /api/assets?search=` (syncs from provider, returns DB rows with source/age)
- `GET /api/assets/{address}` · `GET /api/portfolio` (holdings + deterministic allocation/value)
- `POST /api/portfolio/holdings` · `DELETE /api/portfolio/holdings/{id}`

## Risks and assumptions
- Coinbase API has no auth requirement for the read endpoints (verified in discovery) but
  rate-limits (429); the adapter caches into Postgres and falls back to the labeled snapshot.
- Assumed: API at `:8000`, web at `:3000`; on Vercel the API deploy is a follow-up (user said
  they will configure Vercel later).
- Assumed: no auth in Phase 1; single demo portfolio labeled "SIMULATED / DEMO".

## Phase 1: Dashboard, database, asset discovery, market data (this run)
Thin vertical slice through every layer: real Postgres tables, real FastAPI endpoints, UI that
reads and writes through them.
- [x] Alembic migrations for assets, holdings, audit_log; seed script for demo portfolio
- [x] Provider adapter: live Coinbase sync with labeled snapshot fallback
- [x] Portfolio API with deterministic allocation/value calc
- [x] Next.js UI (design tokens per spec): Overview, Markets, Portfolio pages
- [x] Tests: pytest for API + deterministic calc; existing vitest suite still green
- [x] Browser checks at 390px and 1280px on the running preview

## Phase 2: Six AI agents and structured research reports
Goal: user starts a research workflow on an asset; six agents produce typed reports.
- [x] Agent state machine (LangGraph-equivalent, checkpointed), typed outputs validated with Pydantic
- [x] Six agents incl. independent Contrarian; sources + timestamps stored, never fabricated
- [x] Research report page with data-quality badges

## Phase 3: Debate, risk, CIO decision
- [x] ≤3-round structured debate; Risk Manager portfolio-level checks; CIO evidence-weighted verdict
- [x] Decision saved to audit log with full report

## Phase 4: Portfolios, allocation engine, rebalancing proposals
- [x] Strategic/Tactical books; drift detection; deterministic trade planner; CIO gate; user approval updates simulated portfolio

## Phase 5: Decision history, evaluation, reliability
- [x] Decision History + Agent Activity full pages, subsequent evaluation, backtesting hooks

## Wallet MCP execution (built 2026-11-26)

`api/app/execution.py` executes an approved rebalance proposal as real swaps
through Coinbase's Wallet MCP (https://wallet-mcp.coinbase.com); the user's own
self-custodial Coinbase Wallet signs, the manager never holds keys.

- Config (opt-in): set `WALLET_MCP_URL` (e.g. `https://wallet-mcp.coinbase.com`),
  optionally `WALLET_MCP_AUTH_TOKEN` and `WALLET_MCP_SWAP_TOOL` (default `swap`).
  Without `WALLET_MCP_URL` the simulated book is the only execution path.
- API: `POST /api/proposals/{id}/approve` accepts `{"mode": "simulated"|"wallet"}`
  (default unchanged). Wallet mode requires a verified wallet
  (`POST /api/wallet/connect` with a signature); nothing is applied to the
  simulated book — the wallet's on-chain balances via `POST /api/wallet/sync`
  are the source of truth after execution.
- Swap legs: sells (token→USDC) run before buys (USDC→token); amounts are exact
  integers in base units. Every leg is recorded in `execution_legs` with the raw
  MCP response and tx hash when the server returns one; a failed leg stops the
  run, remaining legs stay `pending` and the proposal is marked
  `execution_failed`. Pre-execution refusals leave the proposal `pending`.
- `GET /api/proposals/{id}/execution` lists the legs; MCP tools
  `approve_proposal(proposal_id, mode)` and `get_execution(proposal_id)` expose this
  to LLM clients.
- Caveat (verified against docs 2026-11-26): Coinbase's deep Wallet MCP pages were
  unreachable, so the swap tool's argument schema is not confirmed — the client
  verifies the tool against the server's `tools/list` and fails loudly with the
  actual list if the name differs. Also confirm whether swaps route through Base
  tokenized-stock contracts before production use.
