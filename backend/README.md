# Job Mail Sender & Lead Discovery Platform

An automated, intelligent **Lead Discovery and Safe Outreach Platform** built with **FastAPI**, **PostgreSQL**, and **Playwright**, adopting the clean **Vertical Slice Architecture** from `fastapi-poc`.

---

## 🌟 Key Capabilities

### 1. Multi-Source Lead & Career Page Discovery (Posted <= 7 Days)
- **High-Speed Dual-Engine Architecture**: Combines `FastHttpClient` (`httpx` + `BeautifulSoup`) for sub-second API/HTML fetching with `PlaywrightCrawler` for JavaScript-rendered SPAs.
- **Direct Indian Startup Career Portals (Internshala)**: Multi-page paginated discovery of active tech startup postings for **Full Stack Developers (Node.js / MERN)** across **Noida, Gurugram, Bengaluru, Delhi, Ahmedabad, Chandigarh**, etc.
- **LinkedIn Public Jobs Guest Engine**: Automatically paginates through job cards (`start=0, 25, 50, 75, 100...`) with fast guest API fetching in ~300ms without browser timeouts.
- **Startup Tech Job Feeds**: Integrates public developer startup APIs (Jobicy, Himalayas) for active Node.js and Full Stack listings.
- **Indeed India Engine**: Pulls real-time job openings (`fromage=7`) with per-job URL extraction and deduplication.
- **Fast Domain & Career Site Crawler**:
  - Probes root domains in ~200ms using asynchronous HTTP HEAD/GET, instantly skipping dead or inactive domains.
  - Automatically crawls official company pages: `/careers`, `/jobs`, `/contact-us`, `/contact`.
  - Discovers and extracts verified HR, Talent Acquisition, and Recruiter emails directly from career pages.

### 2. Startup Health & Employee Retention Scoring
- Targets tech startups and low-to-mid size IT companies (10–250 employees).
- Evaluates stability and culture signals (0–100 score).
- Automatically filters out companies with high developer churn/turnover (e.g., where developers leave after 6–8 months).
- Threshold: 55.0/100 required for lead qualification.

### 3. Multi-Layered Zero-Waste Deduplication (Never Scrapes or Mails Twice)
- **Canonical URL Hashing**: URLs are stripped of protocol, `www`, tracking parameters (`utm_source`, `ref`, `fromage`), and fragments, then indexed as **SHA-256 hashes** in PostgreSQL (`visited_urls`).
- **In-Memory Cache**: Fast in-memory hash set eliminates redundant database roundtrips during active runs.
- **Domain & Company Guard**: Once a company is discovered, all of its career pages are recorded. Subsequent runs bypass already-explored companies immediately.
- **Outreach Locking**: `SELECT ... FOR UPDATE SKIP LOCKED` and database-level unique constraints guarantee that an email is **never** sent twice to the same address or company.

### 4. Single Master Excel File & Real-Time Outreach Sync
- **Consolidated Master File (`exports/leads_master.xlsx`)**: Maintains all verified database leads in one centralized, styled Excel workbook.
- **Live `Mail Sent` & `Sent At` Tracking**:
  - `Mail Sent`: Clearly marked as **YES** (highlighted in soft green), **NO** (pending), or **FAILED** (soft red).
  - `Sent At`: Exact date and time when the application email was delivered.
- **Real-Time Live Updates**:
  - Dispatched emails in `send-emails` instantly update the master Excel file in real time.
  - New leads discovered during `find-leads` automatically append to the master file without duplicate rows or overwriting sent statuses.
- **Optional Batching**: Partitioned 500-lead files can still be generated anytime using `--batches`.

### 5. Safe, Throttled Email Outreach
- Sends emails one-by-one with Jinja2-rendered personalization, CV/profile links, and your PDF resume attachment.
- Enforces safe pacing: **40–50 emails/day** with **60–120s randomized delays** to protect your personal Gmail from spam flags or suspensions.

---

## 📁 Vertical Slice Architecture

```
job-mail-sender/
├── main.py                          # FastAPI web entrypoint & Swagger UI (/docs)
├── cli.py                           # CLI commands (find-leads & send-emails)
├── requirements.txt                 # Pinned dependencies
├── .env.example                     # Environment configuration template
├── .env                             # Local credentials (git-ignored)
├── Dockerfile                       # Multi-stage container with Playwright Chromium
├── docker-compose.yaml              # Backend (8005), PostgreSQL (5435), pgAdmin (8085)
│
├── assets/
│   ├── resumes/resume.pdf           # Your PDF resume / CV attachment
│   └── templates/cold_outreach.html # Jinja2 personalized email template
│
├── exports/                         # Partitioned 500-lead Excel sheets
│   ├── batch_01_leads_500.xlsx
│   └── ...
│
├── domain/                          # Enums (ScrapeStatus, EmailStatus, CompanySize)
├── feature/                         # Vertical Slices
│   ├── scraper/                     # Lead scraping, career crawler & Excel exporter
│   ├── outreach/                    # Email dispatching & delivery tracking
│   └── analytics/                   # Real-time metrics & telemetry
│
└── infrastructure/                  # External services & persistence
    ├── database/                    # Async/Sync SQLAlchemy configuration
    ├── repository/                  # Database models & queries with anti-waste logic
    ├── crawler_client/              # Playwright browser, MX validator & retention filter
    └── email_client/                # fastapi-mail async SMTP client
```

---

## 🚀 Quick Start Guide

### 1. Docker Compose Setup

Run the full stack containerized:

```bash
docker compose up -d
```
- **FastAPI Backend**: `http://localhost:8005` (Interactive Swagger Docs at `/docs`)
- **PostgreSQL**: Port `5435`
- **pgAdmin 4**: `http://localhost:8085` (Email: `admin@gmail.com` / Password: `admin`)

*(Alternatively, to run only PostgreSQL in Docker and execute the app locally on your host machine: `docker compose up -d database`)*

### 2. Configure Environment (`.env`)
Copy and configure `.env` from `.env.example`:

- **Database & Ports**:
  Configure PostgreSQL credentials (`DB_USER`, `DB_PASSWORD`, `DB_NAME`, `FORWARD_DB_PORT`).
- **JWT & Auth Security**:
  Configure `JWT_SECRET_KEY` and token expiration for the email & password user authentication system.
- **Dynamic Outreach & SMTP**:
  Sender email, Gmail App Password, and SMTP server settings are entered dynamically per user directly in the UI Outreach modal and remembered in browser storage.
- **Resume Attachment**:
  Place your PDF resume at [assets/resumes/resume.pdf](file:///home/mr-birwal/Documents/job-mail/job-mail-sender/backend/assets/resumes/resume.pdf).

---

## ⚡ The Two Primary CLI Commands

You can run commands either **inside Docker** (recommended) or **on your host machine**.

### Command 1: Start Finding & Storing Leads
Crawls startup career portals (Internshala), LinkedIn jobs, and direct company career pages (`/careers`, `/jobs`), checks MX records and retention scores, saves non-duplicate leads into PostgreSQL, and auto-exports to 10 Excel files:

```bash
# Inside Docker:
docker compose exec backend python cli.py find-leads

# Or locally with .venv:
python cli.py find-leads
```

**Custom parameters example:**
```bash
docker compose exec backend python cli.py find-leads \
  --roles "Full Stack Developer, Node.js Developer, MERN Developer" \
  --cities "Noida, Gurugram, Bengaluru, Delhi, Ahmedabad, Chandigarh" \
  --days-old 7 \
  --target 5000 \
  --batch-size 500
```

### Command 2: Start Sending Personalized Emails
Dispatches personalized job application emails one-by-one with your CV profile and resume attachment:

```bash
# Inside Docker:
docker compose exec backend python cli.py send-emails

# Or locally with .venv:
python cli.py send-emails
```

**Options:**
- `--daily-limit 50`: Set maximum emails to send per day (default: 50).
- `--min-delay 60 --max-delay 120`: Set randomized delay range between emails in seconds.
- `--resume assets/resumes/resume.pdf`: Path to PDF resume attachment.

---

## 📊 Helper Commands

### View Telemetry & Database Counts
```bash
docker compose exec backend python cli.py stats
```

### Sync & Export Master Leads Excel File
```bash
docker compose exec backend python cli.py export-excel
```
To also create partitioned 500-lead files:
```bash
docker compose exec backend python cli.py export-excel --batches --batch-size 500
```

---

## 🌐 FastAPI REST API Endpoints

When running `docker compose up -d`, visit:
- **Swagger UI**: `http://localhost:8005/docs`
- **ReDoc**: `http://localhost:8005/redoc`

Available API routes:
- `POST /scraper/find-leads`: Trigger lead discovery via API
- `POST /scraper/export-excel`: Generate Excel batches
- `POST /outreach/send`: Trigger email outreach
- `POST /outreach/preview`: Preview rendered HTML template for any recruiter/company
- `GET /analytics/stats`: Real-time telemetry (total leads, emails sent today, visited pages)
