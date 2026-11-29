# Working with a teammate

## Clone and run

Send your teammate the public GitHub repository URL:

```text
https://github.com/dev-shubhangi1410/ClaimRelay
```

They can clone and run the exact containerized setup with Docker Desktop:

```powershell
git clone https://github.com/dev-shubhangi1410/ClaimRelay.git
cd ClaimRelay
docker compose up --build
```

Then they open http://localhost:3000. Docker installs the locked frontend and backend dependencies and builds the images locally. They do not need your local `node_modules`, Python virtual environment, database, or `.env` file.

For direct development without Docker, install Node.js 22.12+ and Python 3.11 and follow the “Run without Docker” steps in `README.md`.

## Avoid editing the same branch at the same time

Each teammate should work on a named feature branch and submit a pull request:

```powershell
git switch main
git pull
git switch -c feat/short-feature-name
# Make and save your changes
git add .
git commit -m "Describe the change"
git push -u origin feat/short-feature-name
```

Open a pull request from that branch into `main`. The repository owner can add the teammate as a GitHub collaborator if they need permission to push branches. Otherwise, they can fork the public repository and open a pull request from their fork.

## Prompt for a coding agent

Give the agent this prompt before assigning a coding task:

> You are contributing to the ClaimRelay hackathon project. First read `README.md`, `COLLABORATION.md`, and `Project context.md`. Keep the existing React + TypeScript + Vite frontend, Django REST Framework backend, and Docker Compose setup. The required judge command is `docker compose up --build`; the app must show its main screen at `http://localhost:3000` without a `.env` file or any secret API key. Do not remove or rename `docker-compose.yml`, change the host port, expose credentials, or make optional AI/STT integrations block startup. Keep dependency changes in `frontend/package.json` and `backend/requirements.txt`, regenerate their lockfiles, and mention any setup limitations. Implement only the task I give you, preserve other contributors’ work, and summarize changed files and any setup limitations. Work on a feature branch and do not commit to `main`.

Then add the specific task, for example:

> Add a document checklist panel to the claim details screen. Keep the UI responsive and use demo data when no backend integration is configured. Do not change the Docker setup.

## Before merging

From the repository root, rebuild and start the full stack:

```powershell
docker compose up --build
```

Check the dashboard at http://localhost:3000 and the API at http://localhost:3000/api/health/. Stop containers with `Ctrl+C`. Check the pull request diff before merging.
