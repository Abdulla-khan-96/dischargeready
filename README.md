# DischargeReady

Hospital insurance-desk assistant for cashless pre-authorisation and discharge preparation (synthetic data only).

> **Disclaimer**: This is an independent engineering project using **synthetic data and synthetic insurer rules only**. It is not affiliated with or endorsed by any insurer, hospital, or regulatory body, and must never be used with real patient data.

---

## Quick Start (One Command with Docker)

### Prerequisites
1. Install **Docker Desktop** (includes `docker` and `docker compose`): https://www.docker.com/products/docker-desktop/
2. Start Docker Desktop and wait until it says **Engine running**.

### Run the whole stack
From the repository root (`c:\khan\medic`):

```powershell
.\start.ps1
```

(Or manually: `Copy-Item .env.example .env` once, then `docker compose up --build`.)

Once running:
- **DischargeReady UI**: http://localhost:5173 (synthetic local-dev login: click any seeded account chip, password `DemoPass!2026`)
- **FastAPI Docs (Swagger)**: http://localhost:8000/docs
- **MinIO Console (S3 storage UI)**: http://localhost:9001

Run the repeatable 55-case synthetic evaluation suite:
```powershell
cd backend
python -m app.evaluation.runner
```

To stop everything (keeping your database and uploaded files):
```powershell
docker compose down
```

To reset all containers and wipe the local database/storage volumes:
```powershell
docker compose down -v
```

---

## Docker Crash Course (What Each Piece Does)

If you are new to Docker, here is how the pieces fit together:

- **Image vs. Container**: A `Dockerfile` is a recipe. Building it creates a read-only **image** (`backend/Dockerfile` for Python, `frontend/Dockerfile` for React). Running that image creates a live **container**.
- **`docker-compose.yml`**: Runs all 5 containers together on a private virtual network:
  1. `postgres` — PostgreSQL 16 database.
  2. `minio` — S3-compatible object storage for uploaded PDFs/images.
  3. `api` — FastAPI backend. On startup it runs Alembic migrations (`alembic upgrade head`), loads synthetic cataract cases (`python -m app.seeds.synthetic_data`), and starts `uvicorn` on port `8000`.
  4. `worker` — Background worker polling the Postgres `jobs` table and running document extraction (`AI_PROVIDER=mock` offline parser by default, or `AI_PROVIDER=gemini` with `GEMINI_API_KEY` set in `.env`).
  5. `frontend` — Builds the TypeScript React app and serves it on port `5173`.
- **Docker Networking**: Inside `docker-compose.yml`, containers talk to each other by **service name** (`postgres:5432`, `minio:9000`). Your browser on Windows talks to `localhost:5173`, `localhost:8000`, and `localhost:9000`. That is why `.env.example` separates `S3_ENDPOINT_URL=http://minio:9000` (used by the API container) from `S3_PUBLIC_ENDPOINT_URL=http://localhost:9000` (used for short-lived download links opened by your browser).
- **Volumes (`postgres_data`, `minio_data`)**: Containers are ephemeral, so named volumes keep database rows and uploaded files across restarts.

---

## Running Tests Locally

Backend unit & API tests:
```powershell
cd backend
python -m pytest -v
```

Frontend typecheck & production build:
```powershell
cd frontend
npm.cmd run typecheck
npm.cmd run build
```
