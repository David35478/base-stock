# Architecture

## Repo layout
- `api/` — FastAPI service and the MCP server (`api/app/mcp_server.py`, 40 tools). Railway builds it from the root `Dockerfile`.
- `web/` — Next.js 15 app (App Router, Tailwind 4). This is the only web front end.
- `skills/base-stock/SKILL.md` — agent skill used by MCP clients.
- Root `package.json` has no app of its own; `dev`, `build` and `start` delegate to `web/` with `npm --prefix web run …`.

## Web routes
- `/` — public marketing site for "Bogy Agent" (`web/src/app/page.tsx`, styles in `web/src/app/site/site.css`, hand-drawn SVG art in `web/src/app/site/art.tsx`). Fonts are self-hosted in `web/public/fonts/`.
- `/app`, `/app/markets`, `/app/research`, `/app/history`, `/app/allocation`, `/app/portfolio`, `/app/policy`, `/app/wallet` — the portfolio workspace with its own header/footer (`web/src/app/app/layout.tsx`).
- Root layout `web/src/app/layout.tsx` is deliberately bare (`<html><body>` + font preload) so each area owns its chrome.

## Checks
- `cd web && npx tsc --noEmit` and `npm run build`.
- `cd api && python3 -m pytest -q` needs PostgreSQL on localhost:5432; without it the DB-backed tests error out.
