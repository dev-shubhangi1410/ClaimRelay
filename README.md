# ClaimRelay

ClaimRelay helps people discover and prepare retirement benefit claims. A first conversation creates a new retirement case. The optional Arjun Kumar seed and documents are synthetic test fixtures.

## Start it with Docker (recommended for judges and teammates)

Install and start Docker Desktop, then from the repository root run:

```powershell
docker compose up --build
```

Open **http://localhost:3000**. The Compose file builds the frontend and backend images and starts a local PostgreSQL container. The first screen guides voice or typed onboarding. No `.env` file or provider secret is needed for a typed conversation. Optional AI and speech integrations can be configured later.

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
python manage.py runserver
```

The API health endpoint is http://localhost:8000/api/health/. The case screen works without calling external AI or STT services.

## Add provider keys for a live product test

Copy `.env.example` to `.env` in the repository root. Add `GEMINI_API_KEY` and/or `GROQ_API_KEY` for intent parsing and document extraction, and `SARVAM_API_KEY` for transcription and speech synthesis. The keys stay in the Django backend; `.env` is ignored by Git. GroqCloud is tried first by default; set `AI_PROVIDER=gemini` to reverse the order. The second configured AI provider is attempted when the first fails or returns invalid output. If both configured providers fail, the request returns an error. If neither key is set, manual conversation uses the deterministic local parser so the app still starts. GroqCloud PDF extraction renders documents of up to three pages as images. Start or restart `docker compose up --build` after editing `.env`. For native development, restart the Django process.

Open http://localhost:3000 (Docker) or http://localhost:5173 (native). Speak or type your retirement details to create a case and two claim workspaces. Upload identity proof and an employment service record under Documents, check external AI processing consent, review the extracted fields, and confirm each document. A name discrepancy blocks both claims until a corrected service record is uploaded and confirmed. Once the claims are ready, export a draft, then try reporting a simulated rejection and asking what remains pending. No institutional submission occurs.

### Fresh-case acceptance journey

1. Start with no saved case in the browser, or choose **Start another case**. Say or type: “My name is Asha Rao. I retired by superannuation, I am 60, I have 28 years of service, and I left service.” Expect two discovered claims and two required-document actions.
2. Upload an identity proof showing “Asha Rao”; review and confirm the extracted name. Upload a service record showing “Asha R. Rao”; review and confirm it. Expect one shared name discrepancy blocking both claims.
3. Upload a corrected service record showing “Asha Rao”; review and confirm it. Expect the discrepancy resolved, both document actions completed, and both claims ready.
4. Open either claim and choose **Export Draft**. Expect a PDF with the applicant's name and a review-only notice, with no demo-case wording.
5. Say “My EPF claim was rejected due to a service record name mismatch,” then confirm the simulated rejection. Ask “What remains pending?” Expect the rejection follow-up action in the summary.

The automated version is `python manage.py test claims.test_fresh_journey`; it uses the local intent parser and mocked document extraction. Run the steps above with your configured speech and extraction providers to verify the live integrations.

Each case has a random access token stored in the browser and sent as `X-Case-Token` on case requests. The token grants access to that case; keep it private. **Start another case** opens new onboarding while keeping existing cases in this browser's saved-case list. Anyone using the same browser profile can open those saved cases. For a production deployment, configure a private `DJANGO_SECRET_KEY` and set `DJANGO_DEBUG=false`. The optional `python manage.py seed_retirement` command creates a synthetic fixture for tests; the app never selects it automatically.

### Claim and evidence API

- `POST /api/conversation/turn/` with no `case_id` starts onboarding; its first successful `create_case` response returns `case_access_token` and the versioned snapshot.
- `GET /api/case/?case_id={id}` returns the versioned snapshot with the matching `X-Case-Token` header.
- `GET /api/claims/{id}/` returns a claim and its case snapshot.
- `POST /api/documents/upload/` accepts multipart `file`, `case_id`, `document_type`, and `external_processing_consent=true`.
- `POST /api/documents/{id}/confirm/` confirms fields after the user reviews extraction.
- `GET /api/claims/{id}/export/` downloads a simulated PDF application draft. It does not submit a claim.
- The conversation module can dispatch `UpdateConfirmedFacts`, `DiscoverEntitlements`, `PrepareApplication`, `ReportRejection`, `ResolveAction`, and read commands through `claims.domain.execute_intent(...)`. It checks case version and idempotency and returns an authoritative snapshot.

Document extraction requires a Gemini or GroqCloud key and explicit per-upload consent to send the document to either configured provider. Without both keys, the API remains available and reports `PROVIDER_UNAVAILABLE` for uploads. The synthetic seed case can be generated locally without AI for tests.

## Collaborating from GitHub

Clone the public GitHub repository, work on a feature branch, and open a pull request to `main`. Keep `.env` and real documents out of Git.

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
