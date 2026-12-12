# SQL Agent: web frontend

Next.js 15 (App Router, TypeScript strict) + Tailwind CSS 4 + shadcn/ui, Monaco editor and Recharts.
It talks to the FastAPI backend in `../src/sql_agent/api/`.

| Page | What it does |
|------|--------------|
| `/login`, `/register` | Sign in / create an account (JWT kept in `localStorage`) |
| `/` | Workspace: Monaco SQL editor, schema picker, Analyze (Ctrl/Cmd+Enter), error underlines, explanation, side-by-side fix diff, approve fix. `/?report=<id>` opens a saved report |
| `/history` | Past queries with status / category / text filters and pagination (admins: "All users") |
| `/dashboard` | KPIs and charts from `/stats/me`; admins also get a "Platform" tab (`/stats/overview`) |
| `/schemas` | Upload, inspect and delete your own `CREATE TABLE` schemas |

## Run in development

Requirements: Node 20+ (22 recommended) and the API running on `http://localhost:8000`.

```bash
cd web
npm install
npm run dev          # http://localhost:3000
```

The browser always calls the API at the relative path `/api`. In development `next.config.ts`
rewrites `/api/:path*` to `http://localhost:8000/:path*`; point it elsewhere with
`API_PROXY_TARGET`:

```bash
API_PROXY_TARGET=http://127.0.0.1:9000 npm run dev
```

In production nginx routes `/api/` to FastAPI and strips the prefix, so the same build works unchanged.

## API types

`src/lib/api-types.ts` is generated from the backend's OpenAPI document; `src/lib/types.ts` holds
friendly aliases over it. After the API changes, export a fresh `web/openapi.json` from the backend and run:

```bash
npm run gen:api      # openapi-typescript openapi.json -o src/lib/api-types.ts
npm run typecheck
```

Don't edit `api-types.ts` by hand.

## Scripts

| Script | Purpose |
|--------|---------|
| `npm run dev` | Dev server (copies Monaco into `public/monaco` first) |
| `npm run build` | Production build (`output: "standalone"`) |
| `npm run start` | Serve the production build (`next start`) |
| `npm run lint` | ESLint (flat config, non-interactive) |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run gen:api` | Regenerate API types from `openapi.json` |

Monaco is served from our own origin: `scripts/copy-monaco.mjs` copies `node_modules/monaco-editor/min/vs`
to `public/monaco/vs` (git-ignored) before `dev` and `build`, so there are no CDN requests.

## Build and run with Docker

```bash
docker build -t sql-agent-web ./web
docker run --rm -p 3000:3000 sql-agent-web
```

The image is a multi-stage build that runs the standalone server (`node server.js`) as a non-root user
on port 3000 (`HOSTNAME=0.0.0.0`). Put nginx (or another proxy) in front so `/api/` reaches FastAPI.
Without a proxy, the built-in rewrite sends `/api` to `API_PROXY_TARGET`. That value is fixed at
build time (`--build-arg API_PROXY_TARGET=http://api:8000`, which is the default).
