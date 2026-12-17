# Borek PM Hub (Borek Flow)

Internal project platform for Borek Solutions Group. It replaces the Excel master template: projects,
tasks and delivery are planned and followed in one place, and clients see their own projects through
a portal. In the app it is called **Borek Flow**.

## What it does

| Role | Main screens |
|---|---|
| **Project Manager** | Dashboard, projects (overview, backlog, board, sprints, milestones and roadmap), tasks with comments, files, links and blocker reasons, change requests, requirements with client acceptance, risks / issues / decisions, status reports and generated reports (PDF), stakeholders, people and access, Project Health for the projects they lead |
| **Developer** | My Work (focus list, due this week), the boards and tasks of their projects, notifications |
| **Manager** | Dashboard across all projects, read-only project view (overview, board, reports, stakeholders), Project Health with PDF, all change requests, Team (workload and capacity planned from active tasks) |
| **Account Manager** | Dashboard of their clients' projects, read access to every internal project, reports, stakeholders, change requests, Project Health |
| **Client** | Client Portal: their projects, milestones, shared reports, change requests, requirements to accept, contacts |
| **Administrator** | Users and invites, client organisations and contacts, role permissions and per-project switches, dropdown values, audit log |

Also: in-app notifications (with settings per person), Microsoft sign-in for staff, email + password
for clients, task import from CSV (Jira) and export (CSV, Excel, PDF).

The server enforces every permission (one rule book, `can()` in `backend/app/auth/permissions.py`);
hiding something in the UI is never the protection. Nothing is physically deleted (`archived_at`).

## Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy (async), Alembic, PostgreSQL 16, pytest.
- **Frontend:** React 19, TypeScript, Vite, TanStack Query, React Router.
- **Hosting:** Azure. Dev site on a VM (Docker Compose + Caddy), live on Azure Container Apps with
  PostgreSQL Flexible Server.

## Repository structure

```
borek-pm-hub/
├── backend/            FastAPI service: app/ (one folder per module), alembic/ migrations, tests/
├── frontend/           Web app: src/features/ (one folder per area), src/shared/
├── docs/
│   ├── api/openapi.json    The API contract (a test fails when it is out of date)
│   ├── architecture/       Architecture documents
│   ├── decisions/          Short decision records
│   └── diagrams/           Architecture, database schema and data flow (open in a browser)
├── deploy/azure/       Live instance on Azure Container Apps: settings script, web image, notes
├── deploy/live/        Earlier live VM setup (Caddy, setup script); not used by the current live site
├── .github/            CI, deploy workflows, PR template
├── docker-compose.yml          Local environment (API + database)
├── docker-compose.prod.yml     Production-style stack, used by the dev site
└── live.env.example            Setting names for the live instance (never commit real values)
```

More detail: [backend/README.md](backend/README.md) (module map, setup, checks, sign-in modes) and
[frontend/README.md](frontend/README.md).

## Run it locally

```bash
copy backend\.env.example backend\.env      # once; fill in the values you need
docker compose up --build                   # API on :8000 + PostgreSQL; runs migrations and creates the QA accounts on start
cd frontend && npm install && npm run dev   # http://localhost:3000, /api proxied to :8000
```

Demo data: `python -m scripts.seed` in `backend/`.

If port 5432 is taken on your machine, start the database on another port, for example
`DB_HOST_PORT=55432 docker compose up -d db`, and point `DATABASE_URL` in `backend/.env` to it.
Running the backend without Docker, the sign-in modes and the demo accounts are in
[backend/README.md](backend/README.md).

## Checks (the same as CI)

```bash
cd backend
ruff check . && ruff format --check . && mypy app
pytest -n 4                           # about 1,170 tests, one test database per worker
python -m scripts.export_openapi      # after an API change; commit docs/api/openapi.json

cd ../frontend
npm run typecheck
```

`python -m scripts.check_frontend_api` (in `backend/`) lists frontend calls that have no backend
route, and backend routes the frontend never calls.

## Branches and pull requests

- Only two long-lived branches: **`dev`** (integration, deployed to the dev site) and **`main`**
  (released code, deployed live).
- Work on a short-lived branch from `dev` (`feature/...`, `fix/...`), open a pull request into
  `dev`, and delete the branch once it is merged.
- Releases are pull requests from `dev` into `main`. A hotfix goes into `main`, then `main` is
  merged back into `dev`.
- CI (`.github/workflows/ci.yml`) runs ruff, mypy and pytest (against a throwaway PostgreSQL) and
  the frontend typecheck. It must pass before merging.
- Every collaborator (Laida, Mayank, Jaya, Roni) may change any part of the repository, backend and
  frontend alike (since 17.12.2026). There is no file-ownership check any more; the review of a pull
  request is the safeguard. The Jira key check on commit messages is switched off.
- Never commit secrets or `.env` files; example files hold the variable names only.

## Environments

| Environment | Where | Deployed |
|---|---|---|
| Local | Your machine, Docker Compose | By hand |
| Dev site | VM `dev-borek-flow-vm`, https://dev-borek-flow.westeurope.cloudapp.azure.com | Every push to `dev` (`deploy-dev.yml`) |
| Live | Azure Container Apps `borek-pm-hub` (resource group `borek-pm-hub`) | After CI passes on `main` (`deploy-main.yml`): build images, run the migration job, roll out, check the site |

Live settings are environment variables of the container app, with secrets in Key Vault. How to
change them, and every Azure resource of the live instance: [deploy/azure/README.md](deploy/azure/README.md).
Staff sign in with Microsoft on the live site; clients with email + password through an invite.
