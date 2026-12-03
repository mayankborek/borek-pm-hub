# Borek PM Hub

Internal project and task management platform for Borek teams (Jira-like).
Phase 1 covered projects, tasks, assignment and status tracking for Project Managers and Developers.
Since then: sprints and backlog, task links, milestones and roadmap, change requests, requirements
with client acceptance, risks / issues / decisions, status reports, notifications, the Client
Portal, the Manager workspace (portfolio, workload, capacity) and admin picklists. The module map is
in [backend/README.md](backend/README.md); the full API is [docs/api/openapi.json](docs/api/openapi.json).

## Repository structure

```
borek-pm-hub/
├── backend/      FastAPI service, database models, migrations, tests
├── frontend/     Web application
├── docs/
│   ├── architecture/   Architecture documents
│   ├── decisions/      Short decision records (one file per decision)
│   └── api/            Exported OpenAPI spec
├── .github/      PR template, CI (ci.yml) and repo rules (repo-rules.yml)
├── docker-compose.yml       Local environment (API + database)
├── docker-compose.prod.yml  Production-style stack (see below)
└── deploy.env.example       Variable names for .env.prod (copy, fill in, never commit)
```

## Documentation

- Backend architecture: [docs/architecture/BOREK_PM_HUB_Backend_Architecture.md](docs/architecture/BOREK_PM_HUB_Backend_Architecture.md)
- Backend setup and checks: [backend/README.md](backend/README.md)

## Working on this repository

- **`dev`** is the shared integration branch for everyone. All work is merged into `dev`.
- **`main`** contains released code only. It is updated by a pull request from `dev` at the end of a sprint.
- Create **one branch per Jira ticket** from `dev`, named `<type>/<JIRA-KEY>-<short-description>`:
  - `feature/PT-13-project-skeleton`
  - `fix/PT-30-task-filter-bug`
  - `chore/PT-31-ci-pipeline`
- Include the Jira key in commit messages and the PR title, for example `PT-13: add backend skeleton`.
- Open a pull request into `dev`. CI must pass and another developer must approve.
- Two checks run on every push to `dev`/`main` and every pull request (`.github/workflows/repo-rules.yml`): **every commit message starts with `PT-<n>:`**, and **only the backend owner changes `backend/` (including its Dockerfile) and `docker-compose.yml`**. Anyone else asks first; a violation shows as a red check. Merge commits are exempt from the message check.
- `CI` (`.github/workflows/ci.yml`) runs ruff, ruff format, mypy and pytest for the backend (against a throwaway PostgreSQL container, no shared database) and the typecheck for the frontend.
- Merge ticket PRs with **squash and merge**. The branch is deleted automatically afterwards.
- Merge release PRs (`dev` into `main`) with a **merge commit**, not squash.
- Never commit secrets or `.env` files. Use `.env.example` for variable names only.

## Environments

| Environment | Purpose | Deployed from |
|---|---|---|
| Local | Development on your machine | Docker Compose |
| Dev site | Team testing, demos, acceptance (dev VM, `docker-compose.prod.yml`) | Every push to `dev` (`deploy-dev.yml`) |
| Live | Real use (own VM, own database, `docker-compose.live.yml`) | Every push/merge to `main` (`deploy-live.yml`), database backup first |

### Running the production-style stack (one Docker host)

```bash
cp deploy.env.example .env.prod        # fill in every value; .env.prod is git-ignored
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
curl http://localhost:8000/ready
# frontend: http://localhost:3000 (WEB_PORT)
```

The API runs with `ENVIRONMENT=production` and `AUTH_MODE=local` (email + password; the dev user
picker is refused in production). On start it applies migrations, loads the demo data once (only
into an empty database) and creates the QA accounts. The demo users `pm@`, `dev1@`, `dev2@`,
`dev3@borek.test` sign in with `SEED_USER_PASSWORD`. The live site does not use this stack: see
"Going live" below. The frontend is the `web` service
(`frontend/Dockerfile`): Vite builds the bundle, nginx serves it and proxies `/api` to the `api`
container, so the browser uses one origin. Set `CORS_ORIGINS` to the address users open (for example
`http://<server-host>:3000`, or the `https://` hostname if a TLS proxy sits in front; terminate TLS
there and forward to `WEB_PORT`). To point the bundle at a separately hosted API instead, build with
`--build-arg VITE_API_BASE_URL=https://api.example.com/api/v1`; `CORS_ORIGINS` must still list the
frontend address.

### Going live (`main` -> live VM)

The live site runs `docker-compose.live.yml` on its own Azure VM (`prod-borek-flow-vm`), separate
from the dev VM: own containers, own database, own volumes (project name `borek-pm-hub-live`).
Differences from the dev stack:

- `AUTH_MODE=entra`: Borek staff sign in with Microsoft (a new person becomes Developer with no
  projects until the administrator changes the role); clients and outside people sign in with
  email + password through the admin invite flow. Clients can never sign in with Microsoft.
- A fresh database: **no demo data, no QA accounts**. Only two accounts are created: the
  administrator (`BOOTSTRAP_ADMIN_EMAIL`, your Borek Microsoft email, no password, linked on the
  first Microsoft sign-in) and optionally a break-glass administrator with a password
  (`BOOTSTRAP_BREAKGLASS_*`, an address outside the Microsoft tenant).
- The API and web ports listen on `127.0.0.1` only; Caddy on the VM serves HTTPS on 80/443
  (`deploy/live/Caddyfile`, certificate from Let's Encrypt).

One-time setup of the VM:

1. Create the VM (Ubuntu 24.04, ports 80 + 443 open, no SSH from the internet) and give its public
   IP a DNS name; add `https://<live address>` as a single-page application redirect URI of the
   "Borek Flow Web" app registration.
2. Run `deploy/live/setup-vm.sh` once (Azure portal -> VM -> Run command -> RunShellScript):
   installs Docker and creates `/etc/borek-flow-live` and `/var/backups/borek-flow-live`.
3. Put the settings on the VM, readable by root only: `live.env.example` filled in as
   `/etc/borek-flow-live/env.live`, and `deploy/live/Caddyfile` with the live address as
   `/etc/borek-flow-live/Caddyfile`. Never commit either file.
4. Give GitHub Actions a deploy identity for the live resource group (OIDC federated credential
   for `refs/heads/main`) and add `.github/workflows/deploy-live.yml`.

Every push or merge to `main` then: saves a `pg_dump` backup (newest 30 kept), pulls `main`,
rebuilds and restarts the containers (migrations run on start), and checks `/ready` and the public
site. Releases are PRs from `dev` into `main` (merge commit, then a tag such as `v1.0.0`). A hotfix
goes from a `fix/...` branch into `main` and afterwards `main` is merged back into `dev`.
