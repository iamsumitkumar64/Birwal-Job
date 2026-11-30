# ClearReach — Verified HR Lead Discovery, Resume RAG & Safe Outreach

Full-stack job outreach platform built with **FastAPI**, **PostgreSQL (`pgvector`)**, **Next.js 14 (App Router + MUI)**, **Playwright**, **Google Gemini**, and an **MCP Server** (`/mcp/rag`).

---

## Key Features

- **Zero-Fabrication HR Email Discovery:** Discovers HR and recruiting emails from job portals, ATS boards, JSON-LD `JobPosting` schemas, and company career pages (`fast_http_client.py` + `playwright_crawler.py`). Never guesses or fabricates `hr@domain` addresses.
- **Multi-Layer Email Verification:** Filters out generic/marketing/system addresses, validates syntax and domain typos, resolves DNS MX records, and performs non-intrusive SMTP mailbox probes (`email_extractor.py`).
- **AI Discovery & Resume RAG (`pgvector` + Gemini):**
  - Indexes uploaded PDF resumes into `vector_chunks` (`vector(768)` + HNSW cosine index) using `gemini-embedding-001`.
  - Optional **AI Discovery** (`use_ai`) expands search queries and de-obfuscates emails (`hr [at] company [dot] com`) using `gemini-2.5-flash` structured output.
  - **Tailor with Resume RAG** (`POST /outreach/tailor`) customizes outreach email templates from your top matching resume chunks while preserving Jinja placeholders.
  - **MCP Server (`/mcp/rag`):** Exposes `search_resume_chunks`, `search_leads`, and `get_outreach_status` over Streamable HTTP.
- **Safe Rate-Limited Outreach & Bounce Sync:**
  - Dedicated `outreach-worker` cron processes batches with configurable daily limits and **35–75s random SMTP jitter**.
  - Encrypted Gmail App Password storage (Fernet), sandboxed Jinja2 email rendering, and IMAP DSN bounce syncing (`POST /outreach/sync-bounces`).
- **Multi-Page Responsive Frontend:**
  - `/` — **Discover:** KPI cards, `ChipInput` badge inputs for roles/cities, AI Discovery toggle, and live search controls.
  - `/leads` — **HR Emails:** Paginated, sortable, filterable MUI table on desktop + infinite-scroll cards on mobile (`<=768px`), CSV export, and lead suppression.
  - `/outreach` — **Outreach:** Email template composer, **Tailor with Resume RAG**, sending limits/jitter config, and live HTML iframe preview.
  - `/activity` — **Activity & Queue:** Live crawler/cron status bar, queue controls, and inline Status & Terms Reference.
  - `/settings` — **Settings:** Resume PDF upload/preview + RAG chunk status/re-indexing, profile links, encrypted Gmail App Password, and preferred job portals.

---

## Project Structure

```text
Birwal-Job/
├── docker-compose.yaml            # frontend, backend, crawler-worker, outreach-worker, database (pgvector), pgadmin
├── .env.example                   # Host port mappings
├── backend/
│   ├── main.py                    # FastAPI app + mounted MCP server (/mcp/rag)
│   ├── cli.py                     # CLI runner
│   ├── requirements.txt
│   ├── assets/templates/          # Fallback cold_outreach.html / cold_outreach.txt
│   ├── domain/enums.py            # Lead/outreach status enums
│   ├── feature/
│   │   ├── auth/                  # Register, login, profile, PDF resume upload + RAG indexing
│   │   ├── scraper/               # Find leads, list leads, CSV/Excel export
│   │   ├── templates/             # CRUD for user email templates
│   │   ├── outreach/              # Send outreach, preview, RAG tailor, IMAP bounce sync
│   │   ├── analytics/             # Outreach stats
│   │   ├── events/                # WebSocket live event stream (/ws/events)
│   │   └── mcp/                   # FastMCP server (/mcp/rag)
│   ├── infrastructure/
│   │   ├── ai/                    # Gemini client (embeddings + structured output) & PDF chunker
│   │   ├── crawler_client/        # Source discoverer, fast HTTP, Playwright, email extractor
│   │   ├── database/              # Async/sync SQLAlchemy config & pgvector init_db migrations
│   │   ├── email_client/          # SMTP client & HTML formatter
│   │   ├── events/                # Postgres LISTEN/NOTIFY event bus
│   │   ├── repository/            # SQLAlchemy models & repositories (incl. VectorRepository)
│   │   └── security/              # JWT, bcrypt password hashing, Fernet secret encryption
│   ├── workers/
│   │   ├── crawler_worker.py      # Background lead discovery worker
│   │   └── outreach_cron.py       # Scheduled rate-limited email sender
│   └── tests/                     # Pytest suite (15 tests)
└── frontend/
    └── src/
        ├── app/                   # Next.js App Router pages (/, /leads, /outreach, /activity, /settings)
        ├── components/            # AppShell, ChipInput, DiscoverView, LeadsView, OutreachView, ActivityView, SettingsView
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

> `GEMINI_API_KEY` is optional. When omitted, regex/JSON-LD discovery, DNS MX + SMTP verification, resume upload, and outreach sending continue to work normally.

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

### Backend Tests

```bash
cd backend
.venv/bin/pytest -v
```

### Frontend Production Build

```bash
cd frontend
npm run build
```
