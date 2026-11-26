# Job Mail Sender & Lead Discovery — Next.js Frontend

A high-performance, modern dashboard built with **Next.js 14 (App Router)**, **TypeScript**, and **Tailwind CSS** for dynamic lead search, automated cold email outreach, live email template preview, and Excel synchronization.

---

## 🌟 Key Features

### 1. 🔍 Dynamic Real-Time Lead Search & Filtering
- **Debounced Instant Search**: Search across company names, domains, HR contacts, recruiter emails, and job titles with zero UI lag.
- **Dynamic Filters**:
  - **Mail Status**: All Leads, Ready to Send (Pending), Sent (Delivered), Failed.
  - **Startup Hubs / Cities**: Noida, Gurugram, Bengaluru, Delhi, Pune, Hyderabad, Mumbai, Remote.
  - **Tech Roles**: Full Stack Developer, Node.js Developer, MERN Developer, Backend Developer, etc.
  - **Retention & Stability**: Filter companies by culture and employee retention score (>= 60%, >= 75%, >= 85%).
- **Interactive Sorters**: Sort by recently discovered date, company name, retention score, or email in ascending/descending order.
- **View Switcher**: Toggle seamlessly between **Data Table View** and **Visual Grid Cards View**.

### 2. ✉️ Safe Cold Email Outreach Engine
- **Single-Click Direct Dispatch**: Send a personalized application to any recruiter right from the row or card with live loading spinners.
- **Batch Outreach**: Multi-select recruiters with checkboxes and trigger batch outreach with one click.
- **Anti-Spam & Gmail Safety Safeguards**:
  - Configurable daily limit (default: 50 emails/day).
  - Randomized pacing delays (60s–120s) to protect personal Gmail accounts from spam flags.
  - Authenticated SMTP with dynamic user credentials.
- **Live Dispatch Terminal**: Real-time progress bar, delivery timers, and live console stream.

### 3. 👁️ Interactive Email Live Previewer
- Dynamic parameter customization: Adjust HR Name, Company Name, Job Role, and City on the fly.
- Live Jinja2/HTML rendering replicating the exact cold outreach email received by recruiters.
- Toggle between **Visual Email Preview** and **Raw HTML Source**.
- Resume PDF attachment indicator (`assets/resumes/resume.pdf`).
- "Send Email Now" button directly from the preview modal.

### 4. 🚀 Dynamic Startup Lead Discovery (Scraper)
- Multi-source scraper trigger: Crawls Internshala, LinkedIn guest API, Himalayas, Jobicy, and official career pages (`/careers`, `/jobs`).
- Tag-based role and city customization (add/remove custom tags).
- Freshness threshold slider (e.g. jobs posted within the last 7 days).
- Live telemetry console showing dual-engine crawling, DNS MX checks, and retention scoring.

### 5. 📊 Real-Time Master Excel Sync
- Single consolidated master file (`exports/leads_master.xlsx`).
- Real-time `Mail Sent` status (YES/NO/FAILED) and exact `Sent At` timestamps.
- Optional partitioned batch sheets (500 leads per file).

---

## 🚀 Quick Start

### 1. Install Dependencies
```bash
cd job-mail-sender/frontend
npm install
```

### 2. Run the Development Server
```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

### 3. Connect with FastAPI Backend
By default, the Next.js API routes will connect to the FastAPI backend running at `http://localhost:8005`.
If the backend is not yet started, the frontend automatically activates **Interactive Engine Mode** with rich pre-loaded startup data, allowing full dynamic search, email dispatch simulation, and previewing out of the box!

To customize the backend endpoint, set the environment variable:
```bash
FASTAPI_URL=http://localhost:8005
```

### 4. Build for Production
```bash
npm run build
npm run start
```
