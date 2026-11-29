# ClaimRelay

ClaimRelay helps people discover and complete benefits they may be entitled to. The product brief is in `Project context.md`.

## Start it with Docker (recommended for judges and teammates)

Install and start Docker Desktop, then from the repository root run:

```powershell
docker compose up --build
```

Open **http://localhost:3000**. The Compose file builds the frontend and backend images and starts a local PostgreSQL container. No `.env` file or provider secret is needed for the main screen. Optional AI and speech integrations can be configured later.

Stop with `Ctrl+C`, then run `docker compose down`. The demo database is preserved in a Docker volume. To remove it too, run `docker compose down --volumes`.

The same project can be cloned from GitHub:

```powershell
git clone https://github.com/dev-shubhangi1410/ClaimRelay.git
cd ClaimRelay
docker compose up --build
```

The repository owner must set GitHub visibility to **Public** for judges to clone it. The configured Git remote is `https://github.com/dev-shubhangi1410/ClaimRelay.git`.

## Run without Docker

Install Node.js 22.12+ and Python 3.11. The backend uses SQLite by default for this local-only path, so PostgreSQL is not required.

Terminal 1, frontend:

```powershell
cd frontend
npm ci
npm run dev
```

Open the Vite URL printed in the terminal (normally http://localhost:5173).

Terminal 2, backend:

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
python manage.py migrate
python manage.py seed_retirement
python manage.py runserver
```

The API health endpoint is http://localhost:8000/api/health/. The demo dashboard works without calling external AI or STT services.

### Claim and evidence API

- `GET /api/case/` returns the versioned case snapshot.
- `GET /api/claims/{id}/` returns a claim and its case snapshot.
- `POST /api/documents/upload/` accepts multipart `file`, `case_id`, `document_type`, and `external_processing_consent=true`.
- `POST /api/documents/{id}/confirm/` confirms fields after the user reviews Gemini's extraction.
- `GET /api/claims/{id}/export/` downloads a simulated PDF application draft. It does not submit a claim.
- The conversation module can dispatch `UpdateConfirmedFacts`, `DiscoverEntitlements`, `PrepareApplication`, `ReportRejection`, `ResolveAction`, and read commands through `claims.domain.execute_intent(...)`. It checks case version and idempotency and returns an authoritative snapshot.

Document extraction requires `GEMINI_API_KEY` and explicit per-upload consent. Without the key, the API remains available and reports `PROVIDER_UNAVAILABLE`; the synthetic seed case is generated locally without Gemini.

## Collaborating from GitHub

See [`COLLABORATION.md`](COLLABORATION.md) for clone, branch, pull request, and coding-agent instructions. Do not make unrelated changes directly on `main`; work on a feature branch and merge via pull request.

## Docker files

- `docker-compose.yml` describes the frontend, backend, database, host port, and their startup order.
- `frontend/Dockerfile` builds the React app and packages the static site in Nginx.
- `backend/Dockerfile` packages Django and its Python dependencies.
- `frontend/nginx.conf` serves the main screen on port 80 inside the container and forwards `/api/` requests to Django.

`docker compose up --build` builds images from these recipes on the machine where it runs. You normally commit the Dockerfiles and Compose file to GitHub; you do not commit the built images.

## Dependency baseline

- Frontend: React, TypeScript, and Vite; Node.js 22.12+.
- Backend: Django REST Framework; Python 3.11.
- Docker path: PostgreSQL 16 is included in Compose; direct local backend mode defaults to SQLite.
- Keep dependency intent in `frontend/package.json` and `backend/requirements.txt`; commit `frontend/package-lock.json` and `backend/requirements.lock` so Docker and native installs use the same resolved versions.
- Keep real credentials in an ignored `.env` file. `.env.example` contains placeholders only. AI, STT, and Supabase keys are not needed to start the demo.
