# The platform: web app, API and one-command start

```
browser ──► nginx :80 ──►  /        web   (Next.js, web/)
                      └──► /api/    api   (FastAPI, src/sql_agent/api/)  ──► agent (LangGraph)
                                       │                                   ├─► sandbox DB (read-only)
                                       │                                   └─► Kafka (sql_queries, feedback_events)
                                       └──► PostgreSQL "sqlagent"
                                              ├─ schema app:  users, reports, schemas, approvals
                                              └─ Gold views:  gold_daily_summary, gold_error_categories, …
```

Start everything with `make up` (or `scripts/up.ps1` on Windows) and open http://localhost.
`api-seed` runs the database migrations and creates the demo and admin accounts from `.env`
before the API starts.

## API

All endpoints except `/auth/*`, `/health` and `/metrics` need `Authorization: Bearer <token>`.
The user id always comes from the token.

| Area | Endpoint | Purpose |
|---|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `GET /me` | email + password, JWT (HS256, `JWT_SECRET`) |
| Agent | `POST /analyze` | analyze a query; the report is saved for the user. `schema_id` uses an uploaded schema |
| Agent | `POST /reports/{id}/approve` | approve the proposed fix (works after an API restart). `POST /approve` is the old form |
| History | `GET /reports`, `GET /reports/{id}` | your past queries; filters `status`, `category`, `q`, paging; admins: `all_users=true` |
| Schemas | `POST /schemas`, `GET /schemas`, `GET /schemas/{id}`, `DELETE /schemas/{id}` | upload `CREATE TABLE` statements; parsed with SQLGlot, never executed |
| Stats | `GET /stats/me` | your numbers, from the reports table (up to date immediately) |
| Stats | `GET /stats/overview` | admins: platform numbers from the Gold views; falls back to the reports table until Gold has data (`source` says which) |
| Ops | `GET /health`, `GET /metrics` | liveness, models, Prometheus |

Protection:

- Passwords hashed with bcrypt; roles `user` and `admin` (admins see all reports and the platform stats).
- Rate limits with slowapi: `RATE_LIMIT_ANALYZE` per user (protects the Groq key), `RATE_LIMIT_AUTH` per IP. Behind nginx the API reads the real client IP (`--proxy-headers`).
- Request bodies over `MAX_REQUEST_BYTES` get `413`; SQL is limited to 10,000 characters and DDL to 200,000.
- CORS only for `CORS_ORIGINS`. The web app calls `/api` on its own origin, so it needs no CORS.

Database: `src/sql_agent/api/db.py` (SQLAlchemy models) and Alembic migrations in
`src/sql_agent/api/migrations/`. Locally without Docker the API uses SQLite (`data/app.db`).
New migration after changing the models:

```bash
alembic revision --autogenerate -m "what changed"     # uses APP_DB_URL
alembic upgrade head
```

## Web app

Next.js + TypeScript + Tailwind + shadcn/ui, in `web/`:

| Page | What it does |
|---|---|
| `/login`, `/register` | accounts |
| `/` Workspace | Monaco SQL editor with a schema picker; errors underlined in the editor; error cards with category, explanation and status; side-by-side diff of the fix with **Approve** |
| `/history` | past queries with filters by status and category; a row reopens the report |
| `/dashboard` | charts from `/stats/me` (error rate, top errors, trend, fix and approval rates); admins also see the platform stats |
| `/schemas` | upload and view your schemas |

The TypeScript types are generated from the API: after changing the API run `make openapi`
(writes `web/openapi.json` and `web/src/lib/api-types.ts`). CI fails when they are out of date.

## Grafana

Grafana (http://localhost:3000) stays for operations and monitoring dashboards; the business
numbers for users are shown inside the web app.
