# Deploy

## Site (Vercel)
- The site is `web/`, a standalone Next.js 15 app. It is fully static: no API routes, no env vars, no runtime fetch.
- Deploy from the `web` directory. On a GitHub import set **Root Directory = `web`**; framework is detected as Next.js (`web/vercel.json` pins it). Or from a terminal: `cd web && npx vercel --prod`.
- Build locally the way Vercel does: `cd web && npm ci && npm run build`.
- The FastAPI service (`api/`) is not deployed to Vercel; it runs on Railway from the root `Dockerfile`.
