# ClaimRelay

ClaimRelay is a guided workspace for understanding claims, reviewing documents, and seeing the next action. The current claim rules cover EPF settlement and EPS pension. Institutional actions shown in the demo are simulated.

## Start in one command

Install and start Docker Desktop. In the folder containing `docker-compose.yml`, run:

```sh
docker compose up
```

Open **http://localhost:3000**. Compose builds the app, starts PostgreSQL, applies migrations, and seeds the demo automatically. No `.env` file or API key is needed to reach the main screen. Stop with `Ctrl+C`. After changing source code, use `docker compose up --build` to rebuild.

## Explore without keys

1. Choose **Explore Demo Case**. Its banner marks all records as synthetic.
2. Open **Documents** and choose **Apply simulated correction**. The shared discrepancy resolves using database records and the normal validation logic.
3. Open a claim to review its status, source links, and timeline, then **Export Draft**.
4. Use the text conversation to ask “What remains pending?” or report a simulated rejection. **Reset Demo** restores only the demo case.

Each **Explore Demo Case** opens a fresh, separate synthetic case. A saved case in the same browser resumes its own progress. Docker's local database volume also persists across restarts; `docker compose down --volumes` clears **all** local cases and uploads on that computer.

**Start a New Claim** opens separate voice-first onboarding. Typing works without credentials. Microphone transcription and spoken replies require a Sarvam key; real document extraction requires a Gemini or GroqCloud key and upload consent. When a required key is absent, the app says **key not set**. No claim is submitted to an institution.

## Optional configuration

[`.env.example`](.env.example) lists the environment variables with safe defaults and blank key placeholders. Copy it to `.env` only if you want live provider features; add your own keys there. Never commit `.env` or real documents. Docker reads `.env` automatically when present.

## Verify

```sh
docker compose exec backend python manage.py test
```

The fresh-case acceptance test covers onboarding, two claims, document discrepancy and correction, draft export, simulated rejection, and a pending-action summary. It mocks document extraction; test live speech and extraction separately with your own keys. The GitHub repository must be **Public** for judges to clone it.
