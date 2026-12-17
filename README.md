# TJob — Verified HR Lead Discovery, Resume RAG & Safe Outreach

Full-stack job outreach platform built with **FastAPI**, **PostgreSQL (`pgvector`)**, **Next.js 14 (App Router + MUI)**, **Playwright**, **SearXNG**, **Google Gemini**, and an **MCP Server** (`/mcp/rag`).

---

## Architecture & End-to-End Code Flow

```mermaid
flowchart LR
  UI["Next.js 14 UI (:3010)"] -->|REST + JWT| API["FastAPI Backend (:8005)"]
  UI <-->|WS /ws/events| API
  API -->|Enqueue job| DB[("PostgreSQL + pgvector (:5435)")]
  API <-->|LISTEN / NOTIFY| DB
  CW["crawler-worker"] -->|Poll & claim| DB
  CW -->|Meta-search| SX["SearXNG (:8080)"]
  CW -->|HTTP / Playwright + MX & SMTP probe| WEB["Job Portals & Career Pages"]
  API -->|Enqueue outreach_inbox| DB
  OW["outreach-worker (cron)"] -->|Expand & claim batch| DB
  OW -->|SMTP + Resume PDF| SMTP["Gmail / SMTP"]
```

### 1. Lead Discovery Flow (`POST /scraper/find-leads` → `crawler_worker.py`)
1. The UI (`/`) submits roles, cities, `target_leads`, and `use_ai` to `POST /scraper/find-leads`, which persists a `QUEUED` `crawler_jobs` row in PostgreSQL.
2. `crawler-worker` (`backend/workers/crawler_worker.py`) polls PostgreSQL every `CRAWLER_POLL_INTERVAL_SECONDS` (default `5s`), claims the next `QUEUED` job, and spawns a cancellation watcher.
3. `FindLeadsHandler` queries **SearXNG** (`http://searxng:8080`), job boards, JSON-LD `JobPosting` schemas, and company career pages (`/careers`, `/jobs`, `/contact`) using `FastHttpClient` + `PlaywrightCrawler` (with optional Gemini query expansion & email de-obfuscation).
4. Extracted emails are deduplicated against `visited_urls` (SHA-256) and `suppressed_emails`, validated for syntax/MX/optional SMTP `RCPT TO`, and saved to `hr_contacts` + `exports/leads_master.xlsx`.
5. Progress events (`discovery:started`, `discovery:lead_added`, `discovery:completed`) are published via PostgreSQL `LISTEN/NOTIFY` and streamed to the UI over `/ws/events`.

### 2. Outreach & Rate-Limited Sending Flow (`POST /outreach/send` → `outreach_cron.py`)
1. From **Write & Send** (`/outreach`) or the **Contacts** (`/leads`) send drawer, the UI saves the template, persists `daily_limit` (`1–1000`, DB default `250`), `min_delay_seconds` (`>= 35`), and `max_delay_seconds` via `PUT /auth/profile`, and enqueues an `outreach_inbox` event via `POST /outreach/send`.
2. **Single Source of Truth:** Daily sending limits live exclusively in PostgreSQL (`users.daily_limit`)—there is no environment-variable cap overriding the database.
3. `outreach-worker` (`backend/workers/outreach_cron.py`) runs on a tick (`OUTREACH_CRON_INTERVAL_SECONDS`, default `120s`):
   - **Lease & Inbox Maintenance:** Reclaims expired `LOCKED` leases (`reclaim_expired_leases`), expands `PENDING` `outreach_inbox` rows into `email_outbox`, and updates `worker_heartbeats` (`cron:status`).
   - **Cooldown & Circuit Breaker:** If `cooldown_until > now`, the tick is skipped. Once `cooldown_until <= now`, `consecutive_failures` resets to `0` and `cooldown_until` / `circuit_breaker_reason` are cleared.
   - **Throttled Batch Dispatch:** Claims up to `OUTREACH_MAX_BATCH_PER_USER` (default `2`) `PENDING` rows, enforces `users.daily_limit` and restart-safe `last_sent_at` jitter (`min_delay_seconds`–`max_delay_seconds`), runs pre-send suppression + deliverability checks, renders the sandboxed Jinja2 template, and sends via SMTP with the user's uploaded PDF resume.
   - **Failure Isolation & Lease Release:** Pre-send invalid/suppressed addresses mark that contact `DEAD` without tripping the account-wide circuit breaker. Only 3 consecutive actual SMTP send failures trip the 15-minute `Safety Pause`. A `finally` block releases any unprocessed `LOCKED` items back to `PENDING` if a batch exits early.
4. `POST /outreach/sync-bounces` scans IMAP for DSN bounces and adds them to `suppressed_emails`.

### 3. Resume RAG & MCP Server (`/mcp/rag`)
- Uploading a PDF resume (`POST /auth/resume`) chunks and embeds it into `vector_chunks` (`vector(768)` + HNSW cosine index) using `gemini-embedding-001`.
- `POST /outreach/tailor` personalizes email templates using top matching resume chunks.
- FastMCP is mounted at `/mcp/rag` exposing `search_resume_chunks`, `search_leads`, and `get_outreach_status`.

---

## Project Structure

```text
Birwal-Job/
├── docker-compose.yaml            # frontend, backend, crawler-worker, outreach-worker, searxng, database, pgAdmin
├── .env.example                   # Host port mappings
├── searxng/settings.yml           # Local SearXNG meta-search config
├── backend/
│   ├── main.py                    # FastAPI app + /ws/events + mounted MCP server (/mcp/rag)
│   ├── cli.py                     # CLI runner (find-leads, send-emails, stats, export-excel)
│   ├── requirements.txt
│   ├── assets/templates/          # Fallback cold_outreach.html / cold_outreach.txt
│   ├── domain/enums.py            # Lead/outreach status enums
│   ├── feature/
│   │   ├── auth/                  # Register, login, profile/limits, encrypted SMTP creds, PDF resume + RAG
│   │   ├── scraper/               # Find/list/suppress leads, CSV/Excel import & export
│   │   ├── templates/             # CRUD for user email templates
│   │   ├── outreach/              # Enqueue send, status, cancel, preview, RAG tailor, IMAP bounce sync
│   │   ├── analytics/             # Outreach stats
│   │   ├── events/                # WebSocket live event stream (/ws/events)
│   │   └── mcp/                   # FastMCP server (/mcp/rag)
│   ├── infrastructure/
│   │   ├── ai/                    # Gemini client & PDF chunker
│   │   ├── crawler_client/        # Source discoverer, fast HTTP, Playwright, email extractor
│   │   ├── database/              # Async/sync SQLAlchemy config & init_db migrations
│   │   ├── email_client/          # SMTP client & HTML formatter
│   │   ├── events/                # Postgres LISTEN/NOTIFY event bus
│   │   ├── repository/            # SQLAlchemy models & repositories (outbox, outreach, leads, vectors)
│   │   └── security/              # JWT, bcrypt password hashing, Fernet secret encryption
│   ├── workers/
│   │   ├── crawler_worker.py      # Background lead discovery worker
│   │   └── outreach_cron.py       # Scheduled rate-limited email sender
│   └── tests/
└── frontend/
    └── src/
        ├── app/                   # Next.js 14 App Router pages (/, /leads, /outreach, /activity, /settings)
        ├── components/            # AppShell, DiscoverView, LeadsView, WorkspaceView, OutreachView, ActivityView, SettingsView
        └── lib/                   # Typed API client & WebSocket hook
```

---

## Quick Start (Docker Compose)

### 1. Environment Files

```bash
cp .env.example .env
cp backend/.env.example backend/.env
```

Edit `backend/.env` as needed. To enable **AI Discovery**, **768-dim `pgvector` embeddings**, and **Tailor with Resume RAG**, set:

```env
GEMINI_API_KEY=your_gemini_api_key
```

> `GEMINI_API_KEY` is optional. When omitted, regex/JSON-LD discovery, DNS MX + SMTP verification, resume upload, and outreach sending work normally. Daily sending limits are configured per-user in PostgreSQL (`users.daily_limit`, default `250`) via the UI or `PUT /auth/profile`.

### 2. Start All Services

```bash
docker compose up -d --build
```

### 3. Service URLs

| Service | URL |
|---|---|
| Frontend | `http://localhost:3010` |
| Backend API & Swagger Docs | `http://localhost:8005/docs` |
| MCP Server (Streamable HTTP) | `http://localhost:8005/mcp/rag` |
| PostgreSQL (`pgvector/pgvector:pg17`) | `localhost:5435` |
| pgAdmin | `http://localhost:8085` |

---

## Verification

### Frontend Typecheck & Build

```bash
docker exec job-mail-sender-frontend npx tsc --noEmit
cd frontend && npm run build
```

### Backend Tests

```bash
cd backend && pytest -v
```
