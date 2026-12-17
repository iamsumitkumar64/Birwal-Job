# TJob Frontend — Next.js 14 (App Router + MUI)

Responsive multi-page dashboard built with **Next.js 14.2**, **React 18**, **TypeScript**, **Material UI (MUI)**, and **Notistack**, connected to the FastAPI backend via REST (`/api` proxy / `FASTAPI_URL`) and WebSockets (`/ws/events`).

---

## Pages & Components

- **`/` (`DiscoverView`)**: KPI cards (`Verified Contacts`, `Waiting to Send`, `Sent Today`, `Email Search`), `ChipInput` tags for roles and cities, `Smart AI Search` toggle, and live search start/stop controls.
- **`/leads` (`LeadsView` / `WorkspaceView`)**: Paginated, sortable, filterable MUI contacts table on desktop + infinite-scroll cards on mobile, CSV export, lead suppression, and the `SendEmailsDrawer` for template + limit/delay configuration.
- **`/outreach` (`OutreachView`)**: Email template editor, **Personalize with My Resume** (`POST /outreach/tailor`), **Preview Email** (`POST /outreach/preview`), and **Daily Sending Limits & Pace** (`daily_limit` `1–1000`, `min_delay_seconds >= 35`, `max_delay_seconds`), persisted directly to `PUT /auth/profile` and synced with `AppContext`.
- **`/activity` (`ActivityView` + `JobsStatusBar`)**: Live background status (`Email Search`, `Auto-Sender`, `Next Batch In`, `Sending Right Now`, `Waiting to Send`, `Sent Today` from DB `users.daily_limit`, `Failed`, `Safety Pause`), queue cancel controls, and status reference cards.
- **`/settings` (`SettingsView`)**: PDF resume upload/preview, AI resume RAG chunk status & re-indexing, candidate profile links, encrypted Gmail App Password, and preferred job portals.

---

## Development & Build

```bash
npm install
npm run dev        # http://localhost:3000 (or :3010 via docker-compose)
npx tsc --noEmit   # TypeScript typecheck
npm run build      # Production build
```

Set `FASTAPI_URL` (default `http://backend:8000` in Docker Compose, `http://localhost:8005` locally) to point Next.js to the backend API.
