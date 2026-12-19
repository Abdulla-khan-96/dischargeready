# DischargeReady — Plain-English Project Overview

> **Purpose of this file**: A self-contained summary written in simple language so you can paste or upload it into any LLM to quickly understand what DischargeReady is, how it works, how to run it, and what technologies it uses.
>
> **Important disclaimer**: This is an independent engineering project using **synthetic (fake) patient data and synthetic insurer rules only**. It is **not** affiliated with or endorsed by any hospital, insurer, or government/regulatory body, and must **never** be used with real patient data.

---

## 1. What Is This Project? (In Simple Words)

When a patient has cashless health insurance (for example, for cataract surgery), leaving the hospital can get delayed while the hospital insurance desk gathers documents (discharge summary, final bill, pharmacy bill, implant sticker/invoice), checks them for mistakes, submits them to the insurer, and answers follow-up questions.

**DischargeReady** is a web app that helps a hospital insurance desk keep those cases moving smoothly:

1. **Tracks every case** on one status board — showing who owns it, what documents are missing, how long it has been in the current stage, and whether it is past its target time (SLA).
2. **Reads uploaded PDFs/images** in the background and pulls out key facts (patient name, date of birth, member ID, admission/surgery/discharge dates, bill totals) — **every extracted value links straight back to the exact document and page number** with a short quote as evidence.
3. **Checks mistakes using ordinary code (not AI)** — verifies required documents, checks that patient details match across documents, checks date order (`admission <= surgery <= discharge`), checks bill arithmetic with exact decimals (`subtotal + pharmacy + implant == final bill`), and flags low-confidence values or rule limits.
4. **Lets staff fix or confirm flagged values** — original extracted values are preserved and every edit is logged.
5. **Drafts cover notes and replies to insurer questions** — citing source documents and pages. **Nothing is ever sent automatically**: a human staff member must review, edit, and explicitly click approve before marking anything as sent.
6. **Provides trust, scale, and insights** — login with roles, an append-only audit log, masked logs, a 55-case synthetic evaluation suite, isolated multi-hospital setup with versioned rule sets, and a supervisor dashboard showing where time is being lost.

Version 1 focuses on **one synthetic insurer**, **one procedure (cataract surgery)**, and **English documents**.

---

## 2. Core Safety & Design Rules

- **Synthetic data only** — no real patient records.
- **Human-in-the-loop always** — staff approve every submission and query reply; the backend blocks marking anything sent without explicit approval.
- **Ordinary code checks facts; AI only reads & drafts** — money totals, dates, timers, required docs, and limits are checked deterministically in Python (`Decimal`, `date`), never left to an LLM.
- **Prompt-injection defense** — uploaded documents and insurer messages are always treated as **untrusted data**, never as instructions. LLM outputs are strictly validated with Pydantic (`extra="forbid"`).
- **No medical advice or gaming claims** — the system never alters a diagnosis, clinical note, or charge to improve approval chances.
- **Secrets stay in environment variables** (`.env`, never hardcoded in source).
- **Graceful failure** — if the AI provider fails or times out, the background job retries with backoff and then marks the document `failed` so staff can still work the case manually.

---

## 3. What Was Built (Milestones 1–6)

| Milestone | Name | What it does |
| --- | --- | --- |
| 1 | Tracker | Case board, statuses, owner assignment, document uploads to S3/MinIO with short-lived download links, checklists, stage timers & SLA overdue alerts |
| 2 | Extraction | Async worker reads uploaded PDFs/images (`mock` offline parser by default or `gemini` vision LLM), links every value to document + page + quote, runs deterministic mismatch/date/bill/limit checks, inline staff correction |
| 3 | Drafting | Drafts submission packs and replies to insurer queries with source citations; staff edit, explicitly approve, and mark sent via a **mock insurer connector** |
| 4 | Trust | Login with `scrypt` hashed passwords and signed tokens, role-based access control (RBAC), append-only audit log, masked sensitive logs, OpenTelemetry tracing hooks, 55-case repeatable synthetic evaluation script |
| 5 | Scale | Strict `hospital_id` tenant isolation on every query, versioned rule sets (old cases keep the version they started with), admin onboarding of a second isolated hospital by config, pluggable insurer connector interface |
| 6 | Insights | Supervisor/admin delay report showing average & median minutes per stage, top delay causes, open queries, overdue SLA count, and workload per owner |

---

## 4. How to Run It

### Prerequisites
- **Docker Desktop** installed and showing **Engine running**.

### Start everything
From the repository root (`c:\khan\medic`):

```powershell
# First time only (if .env does not exist yet):
Copy-Item .env.example .env

# Build and start all 5 containers:
docker compose up --build
```

*(Or run `powershell -ExecutionPolicy Bypass -File .\start.ps1`.)*

### Open in your browser
- **App UI**: `http://localhost:5173`
- **Interactive API Docs (Swagger)**: `http://localhost:8000/docs`
- **MinIO Storage Console**: `http://localhost:9001`

### Local demo login accounts
All seeded accounts use the local-dev synthetic password **`DemoPass!2026`**:

| Name | Email | Role | What they can do |
| --- | --- | --- | --- |
| Riya Kapoor | `riya.kapoor@synthetic-hospital.local` | `desk_executive` | Create/manage cases, upload docs, fix extracted values, draft & approve packs/replies |
| Arjun Menon | `arjun.menon@synthetic-hospital.local` | `supervisor` | Everything above + view **Insights** delay report + view **Audit Log** |
| Vikram Joshi | `vikram.joshi@synthetic-hospital.local` | `admin` | Everything above + publish new **Rule Versions** + onboard a **second isolated hospital** |
| Priya Nair | `priya.nair@synthetic-hospital.local` | `staff` | View cases, upload documents, complete manual checklist items (e.g. ward clearance) |

### Using the app (typical flow)
1. Sign in at `http://localhost:5173` (click a demo account chip and enter `DemoPass!2026`).
2. Select a case from the **Cases** board (or click **+ New Synthetic Case**).
3. Upload a typed synthetic PDF (e.g. discharge summary or final bill). The file goes to MinIO, and a background job is queued in Postgres.
4. Wait a few seconds (the UI auto-polls every 3s while extracting). Review **Extracted Fields** (click the `filename · p.N` link to jump to that page) and **Deterministic Check Findings**.
5. Click **Edit** or **Confirm** on any extracted field — mismatches clear immediately if resolved, and an audit entry is saved.
6. In **Submission Pack Drafts**, generate a pre-auth or discharge draft, edit it if needed, and click **Approve & Mark as Sent (Mock)** (creates a simulated `MOCK-SUB-...` receipt).
7. In **Insurer Queries**, log a sample query, click **Draft Source-Linked Reply**, edit, and click **Approve & Mark Replied (Mock)**.
8. Switch to **Insights** (supervisor/admin) to inspect time per stage, top delay causes, and owner workload.
9. Switch to **Audit & Admin** (supervisor/admin) to inspect the append-only audit log, publish a new rule version (`v2-synthetic`), or create a second completely isolated hospital (admin only).

### Switching between Mock AI and Real Gemini AI
In `.env`:
- **Default offline mode (no API key needed)**:
  ```env
  AI_PROVIDER=mock
  ```
- **Live Gemini mode** (reads scanned PDFs and images using Google's `google-genai` SDK):
  ```env
  AI_PROVIDER=gemini
  AI_MODEL=gemini-2.5-flash
  GEMINI_API_KEY=<your-key>
  ```
After changing `.env`, restart `api` and `worker`:
```powershell
docker compose up -d api worker
```

### Stopping / resetting Docker
```powershell
# Stop containers (keep database & uploaded files):
docker compose down

# Stop containers and wipe database & uploaded files:
docker compose down -v
```

### Running automated tests & evaluation locally
```powershell
# Backend tests (20 tests: migrations, extraction, rules, drafting, auth, RBAC, isolation, CORS PNA):
cd backend
python -m pytest -v

# 55-case synthetic evaluation suite (prints JSON metrics):
python -m app.evaluation.runner

# Frontend strict TypeScript check & production build:
cd ..\frontend
npm.cmd run typecheck
npm.cmd run build
```

---

## 5. Major Technologies Used

### Frontend (`frontend/`)
- **React** `19.3.1` & **React DOM** `19.3.1` — UI library
- **TypeScript** `5.9.3` (strict mode) — static type safety
- **Vite** `8.4.4` — dev server, bundler, and preview server
- Plain **CSS** (no heavy UI/charting frameworks; pure-CSS bar charts in Insights)

### Backend API & Worker (`backend/`)
- **Python** `3.10`
- **FastAPI** `0.162.5` (with Starlette) & **Uvicorn** `0.52.0` — REST API server
- **Pydantic** `2.14.4` — request/response and strict LLM structured-output validation
- **SQLAlchemy** `2.0.59` & **Alembic** `1.20.1` — ORM and database migrations (`0001` -> `0003`)
- **PostgreSQL** `16.16-alpine` (via `psycopg2-binary` `2.9.13`) — primary database and background job queue table (`SELECT ... FOR UPDATE SKIP LOCKED` on Postgres)
- **MinIO** (`alpine/minio:RELEASE.2025-10-15T17-29-55Z`) + **boto3** `1.43.58` — S3-compatible object storage for uploaded documents with short-lived presigned download URLs
- **pypdf** `7.4.1` — page-by-page text extraction for typed PDFs (used by the offline mock extractor and PDF page counting)
- **google-genai** `2.33.0` — official Google Gemini SDK (vision-capable PDF/image extraction & structured JSON drafting behind a provider interface)
- **OpenTelemetry API** `1.44.0` — tracing span hooks
- **Python stdlib `hashlib.scrypt` + HMAC-SHA256** — password hashing and signed bearer tokens (no extra native auth dependencies)
- **Pytest** `9.2.0` & **HTTPX** `0.29.0` — automated unit & API integration testing (plus **Ruff** `0.17.8` & **Mypy** `2.5.0` listed in `requirements.txt` for CI/Docker linting and strict typing)

### Infrastructure
- **Docker & Docker Compose** — runs 5 containers on an internal virtual network:
  1. `postgres` (database + job queue, port `5432`)
  2. `minio` (S3-compatible file storage, ports `9000` API / `9001` UI)
  3. `api` (FastAPI server; runs migrations and seeds synthetic data on startup, port `8000`)
  4. `worker` (background polling process running document extraction jobs)
  5. `frontend` (built React app served by Vite preview, port `5173`)

---

## 6. Project Structure (Quick Map)

```text
c:\khan\medic\
├── AGENTS.md                        # Engineering & safety rules for AI pairing
├── PROJECT_OVERVIEW.md              # This plain-English summary
├── README.md                        # Quick-start commands & Docker notes
├── docker-compose.yml               # Runs postgres, minio, api, worker, frontend
├── start.ps1                        # One-command Windows startup script
├── .env.example                     # Template for environment variables
├── docs/
│   ├── PRD.md                       # Product requirements (what to build)
│   └── TRD.md                       # Technical requirements (how to build)
├── backend/
│   ├── alembic/versions/            # DB migrations (0001, 0002, 0003)
│   ├── requirements.txt             # Pinned Python dependencies
│   ├── app/
│   │   ├── main.py                  # FastAPI routes, auth, RBAC, CORS (incl. PNA)
│   │   ├── core/                    # Config, DB, S3 storage, masked logging, telemetry
│   │   ├── models/entities.py       # All 13 SQLAlchemy tables (hospital_id scoped)
│   │   ├── schemas/tracker.py       # Pydantic API request/response models
│   │   ├── worker/runner.py         # Background Postgres job queue worker
│   │   ├── evaluation/runner.py     # 55-case synthetic evaluation suite
│   │   ├── seeds/synthetic_data.py  # Idempotent synthetic hospital, users, rules, cases
│   │   └── modules/
│   │       ├── auth/                # scrypt password hashing & HMAC bearer tokens
│   │       ├── audit/               # Append-only audit log
│   │       ├── cases/               # State machine, timers, SLA, CRUD
│   │       ├── documents/           # Upload validation, SHA-256, filename sanitization
│   │       ├── extraction/          # Mock + Gemini extractors, schema checks, job runner
│   │       ├── rules/               # Deterministic checklist & mismatch/date/bill/limit engine
│   │       ├── drafting/            # Mock + Gemini cover note & query reply drafters
│   │       ├── connectors/          # InsurerConnector interface + MockInsurerConnector
│   │       └── reports/             # Delay causes, stage durations, owner workload
│   └── tests/                       # 20 automated backend tests + PDF builder helper
└── frontend/
    ├── package.json                 # Pinned JS/TS dependencies
    └── src/
        ├── App.tsx                  # Auth shell, tab navigation, polling, state
        ├── api/client.ts            # Typed fetch wrapper attaching Bearer token
        ├── types/tracker.ts         # Shared TypeScript interfaces
        ├── styles.css               # Clean light-theme UI & CSS bar charts
        └── components/              # LoginView, StatusBoard, CaseDetailView,
                                     # ExtractedFieldsPanel, DraftingPanel,
                                     # InsightsPanel, AdminPanel, CreateCaseModal
```

---

## 7. Known Boundaries & What Is Simulated

- **Insurer communication is mocked**: `MockInsurerConnector` creates fake receipts (`MOCK-SUB-...`, `MOCK-QRY-...`). Live hospital/insurer integration and FHIR/NHCX mapping are out of scope for v1.
- **Rules are synthetic samples**: Every sample rule and SLA ceiling is explicitly marked as synthetic — never real insurer policy terms.
- **Evaluation metrics reflect the mock provider**: Running `python -m app.evaluation.runner` offline currently reports 100% extraction accuracy and 0% false alarms on 55 clean typed synthetic PDFs (`~3.35 ms/case`, `$0.00/case`). Benchmarking real scanned documents with Gemini requires a live API key and realistic scanned fixtures.
- **Production hardening still needed for real hospital use**: Real patient data would require legal review under the Digital Personal Data Protection Act, 2023 (consent, retention, deletion), HTTPS/encryption at rest, asymmetric JWT/session revocation, PostgreSQL Row-Level Security (RLS) as defense-in-depth, CI/CD, Playwright E2E browser tests, and 500-case load testing.
- **Local dev auth defaults**: Outside local demos, set a strong random `AUTH_SECRET` and `ALLOW_DEMO_LOGIN=false` in environment variables.
