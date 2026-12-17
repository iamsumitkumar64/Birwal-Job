# TJob Backend — FastAPI, Workers & MCP Server

Vertical-slice FastAPI backend with PostgreSQL (`pgvector`), two decoupled background workers (`crawler_worker` and `outreach_cron`), PostgreSQL `LISTEN/NOTIFY` live events, and a FastMCP server mounted at `/mcp/rag`.

---

## Architecture

- **`main.py`**: FastAPI entrypoint (`lifespan` runs `init_db_async()` + `listen_pg_events`), includes all feature routers, and mounts `mcp_server.streamable_http_app()` at `/mcp/rag`.
- **`workers/crawler_worker.py`**: Polls `crawler_jobs` for `QUEUED` jobs, watches for DB cancellation, and runs `FindLeadsHandler.run_background_job` against SearXNG, job portals, and company career pages.
- **`workers/outreach_cron.py`**: Runs every `OUTREACH_CRON_INTERVAL_SECONDS` (default `120s`), reclaims expired `LOCKED` leases, expands `outreach_inbox` into `email_outbox`, enforces `users.daily_limit` from PostgreSQL (default `250`, range `1–1000`) and `min_delay_seconds` / `max_delay_seconds` (`>= 35s`), resets `consecutive_failures` after expired 15-minute cooldowns, and releases unprocessed `LOCKED` items on early exit.
- **`cli.py`**: Typer CLI (`find-leads`, `send-emails`, `stats`, `export-excel`).

---

## API Routes

### Auth & Profile (`/auth`)
- `POST /auth/register`, `POST /auth/login`, `GET /auth/me`
- `PUT /auth/profile`: Update profile links, encrypted SMTP credentials, `daily_limit` (`1–1000`), `min_delay_seconds` (`>= 35`), `max_delay_seconds`, and discovery preferences
- `GET /auth/smtp-password`
- `POST /auth/resume`, `GET /auth/resume/download`, `GET /auth/resume/rag-status`, `POST /auth/resume/reindex`

### Scraper & Leads (`/scraper`)
- `GET /scraper/status`, `POST /scraper/find-leads`, `POST /scraper/cancel`
- `GET /scraper/leads`, `POST /scraper/leads/{lead_id}/suppress`, `GET /scraper/leads/export`
- `POST /scraper/import-excel`, `POST /scraper/seed-leads`
- `POST /scraper/export-excel`, `GET /scraper/export/download`

### Templates, Outreach, Analytics & Events
- `GET/POST /templates`, `GET/PUT/DELETE /templates/{template_id}`, `POST /templates/{template_id}/set-default`
- `POST /outreach/send`, `GET /outreach/status`, `POST /outreach/cancel`
- `POST /outreach/preview`, `POST /outreach/tailor`, `POST /outreach/sync-bounces`
- `GET /analytics/stats`
- `WS /ws/events` (live event stream)
- `/mcp/rag` (FastMCP Streamable HTTP)

---

## Running Locally / in Docker

```bash
# Start full stack from repo root
docker compose up -d --build

# Run CLI commands inside the backend container
docker compose exec backend python cli.py stats
docker compose exec backend python cli.py export-excel
```
