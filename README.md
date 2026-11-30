# ClaimRelay

ClaimRelay helps people discover and prepare retirement benefit claims. **Start a New Claim** begins voice-first onboarding and creates a private case. **Explore Demo Case** opens a clearly labelled synthetic case stored in the same database and isolated from new claims.

## Start it with Docker (recommended for judges and teammates)

Install Docker Desktop, start it, and wait until it shows **Engine running**. Open PowerShell or a terminal in the repository root (`ClaimRelay`, the folder containing `docker-compose.yml`) and run this single command:

```powershell
docker compose up
```

Compose builds the frontend and backend images automatically when they are missing, starts PostgreSQL, applies migrations, and runs the idempotent `seed_demo` command before starting the website. Keep this terminal open while testing and open **http://localhost:3000** after the services report ready. No `.env` file or provider secret is required for typed onboarding or demo exploration. If you change Dockerfiles or dependencies after the first build, run `docker compose up --build` to rebuild the images.

If port 3000 is already in use, set `CLAIMRELAY_PORT` before starting (for example, `$env:CLAIMRELAY_PORT=3001` in PowerShell), then use that port in the local URL. For live AI extraction or speech, create a root `.env` file from `.env.example`, fill in provider keys, and start Compose again. Keep Docker Desktop running throughout.

Stop with `Ctrl+C`. To stop and remove containers, run `docker compose down`. Database records and uploaded files are kept in Docker volumes. To erase those too, run `docker compose down --volumes`.

The same project can be cloned from GitHub:

```powershell
git clone https://github.com/dev-shubhangi1410/ClaimRelay.git
cd ClaimRelay
docker compose up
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

The API health endpoint is http://localhost:8000/api/health/. The first screen works without calling external AI or STT services. To explicitly seed the demo in native development, run `python manage.py seed_demo`; opening the demo in the browser also creates it if absent.

## Demo workflow without API credentials

1. Choose **Explore Demo Case**. The banner identifies the data as synthetic. The database contains EPF and EPS claims, three synthetic documents, a shared name discrepancy, prerequisite actions, and timeline records.
2. Open **Documents**. Select **Apply simulated correction** to add a synthetic corrected service record. Existing document reconciliation and action planning resolve the shared discrepancy and make both claims ready. No provider call or real institution update occurs.
3. Open a claim and choose **Export Draft**. The generated PDF is for review only and is never submitted.
4. Ask what remains pending or report a simulated rejection through the text conversation. The local parser works without AI credentials; microphone transcription still needs the configured speech provider.
5. Use **Reset Demo** to restore only the synthetic case. New claim cases and their documents remain untouched. For a terminal reset, run `python manage.py seed_demo --reset`. Plain `seed_demo` is idempotent and leaves an already explored demo unchanged.

## Add provider keys for a live product test

Copy `.env.example` to `.env` in the repository root. Add `GEMINI_API_KEY` and/or `GROQ_API_KEY` for intent parsing and document extraction, and `SARVAM_API_KEY` for transcription and speech synthesis. The keys stay in the Django backend; `.env` is ignored by Git. GroqCloud is tried first by default; set `AI_PROVIDER=gemini` to reverse the order. The second configured AI provider is attempted when the first fails or returns invalid output. If both configured providers fail, the request returns an error. If neither key is set, manual conversation uses the deterministic local parser so the app still starts. GroqCloud PDF extraction renders documents of up to three pages as images. Restart Compose with `docker compose up` after editing `.env`; use `docker compose up --build` if image files or dependencies changed. For native development, restart the Django process.

Open http://localhost:3000 (Docker) or http://localhost:5173 (native). Speak or type your retirement details to create a case and two claim workspaces. Upload identity proof and an employment service record under Documents, check external AI processing consent, review the extracted fields, and confirm each document. A name discrepancy blocks both claims until a corrected service record is uploaded and confirmed. Once the claims are ready, export a draft, then try reporting a simulated rejection and asking what remains pending. No institutional submission occurs.

### Fresh-case acceptance journey

1. Choose **Start a New Claim**. Say or type: “My name is Asha Rao. I retired by superannuation, I am 60, I have 28 years of service, and I left service.” Expect two discovered claims and two required-document actions.
2. Upload an identity proof showing “Asha Rao”; review and confirm the extracted name. Upload a service record showing “Asha R. Rao”; review and confirm it. Expect one shared name discrepancy blocking both claims.
3. Upload a corrected service record showing “Asha Rao”; review and confirm it. Expect the discrepancy resolved, both document actions completed, and both claims ready.
4. Open either claim and choose **Export Draft**. Expect a PDF with the applicant's name and a review-only notice, with no demo-case wording.
5. Say “My EPF claim was rejected due to a service record name mismatch,” then confirm the simulated rejection. Ask “What remains pending?” Expect the rejection follow-up action in the summary.

The automated version is `python manage.py test claims.test_fresh_journey`; it uses the local intent parser and mocked document extraction. Run the steps above with your configured speech and extraction providers to verify the live integrations.

Each case has a random access token stored in the browser and sent as `X-Case-Token` on case requests. The token grants access to that case; keep it private. **Start a New Claim** opens new onboarding while keeping existing cases in this browser's saved-case list. Anyone using the same browser profile can open those saved cases. For a production deployment, configure a private `DJANGO_SECRET_KEY` and set `DJANGO_DEBUG=false`. The demo is explicitly tagged in the database and is never selected as a new user's case.

### Claim and evidence API

- `POST /api/conversation/turn/` with no `case_id` starts onboarding; its first successful `create_case` response returns `case_access_token` and the versioned snapshot.
- `POST /api/demo/start/` opens the idempotent synthetic demo and returns its token and snapshot. `POST /api/demo/correct-service/` and `POST /api/demo/reset/` require that demo token.
- `GET /api/case/?case_id={id}` returns the versioned snapshot with the matching `X-Case-Token` header.
- `GET /api/claims/{id}/` returns a claim and its case snapshot.
- `POST /api/documents/upload/` accepts multipart `file`, `case_id`, `document_type`, and `external_processing_consent=true`.
- `POST /api/documents/{id}/confirm/` confirms fields after the user reviews extraction.
- `GET /api/claims/{id}/export/` downloads a simulated PDF application draft. It does not submit a claim.
- The conversation module can dispatch `UpdateConfirmedFacts`, `DiscoverEntitlements`, `PrepareApplication`, `ReportRejection`, `ResolveAction`, and read commands through `claims.domain.execute_intent(...)`. It checks case version and idempotency and returns an authoritative snapshot.

Real document extraction requires a Gemini or GroqCloud key and explicit per-upload consent to send the document to either configured provider. Without both keys, uploads report `PROVIDER_UNAVAILABLE`. The demo's synthetic correction uses stored fixture data and the existing document validation rules, so it needs no provider credentials.

## Collaborating from GitHub

Clone the public GitHub repository, work on a feature branch, and open a pull request to `main`. Keep `.env` and real documents out of Git.

## Docker files

- `docker-compose.yml` describes the frontend, backend, database, host port, and their startup order.
- `frontend/Dockerfile` builds the React app and packages the static site in Nginx.
- `backend/Dockerfile` packages Django and its Python dependencies.
- `frontend/nginx.conf` serves the main screen on port 80 inside the container and forwards `/api/` requests to Django.

`docker compose up` builds any missing images from these recipes on the machine where it runs. Use `docker compose up --build` to force a rebuild after changing an image recipe or dependency. You normally commit the Dockerfiles and Compose file to GitHub; you do not commit built images.

## Dependency baseline

- Frontend: React, TypeScript, and Vite; Node.js 22.12+.
- Backend: Django REST Framework; Python 3.11.
- Docker path: PostgreSQL 16 is included in Compose; direct local backend mode defaults to SQLite.
- Keep dependency intent in `frontend/package.json` and `backend/requirements.txt`; commit `frontend/package-lock.json` and `backend/requirements.lock` so Docker and native installs use the same resolved versions.
- Keep real credentials in an ignored `.env` file. `.env.example` contains placeholders only. AI, STT, and Supabase keys are not needed to start the demo.
