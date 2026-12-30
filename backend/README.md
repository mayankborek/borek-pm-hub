# Backend

FastAPI service for Borek PM Hub. Python **3.12** (same version as the Docker image and CI).

## How the backend fits together

Read this first if you change anything in `backend/`. Rules that hold everywhere:

- Routers check **permissions** (through `can()`), services check **data and business rules** and talk to the database.
- The server enforces every permission. Hiding a button in the UI is not security.
- Nothing is physically deleted; rows get `archived_at`.
- Every error has the same shape: `{"error": {"code", "message", "details"}, "request_id": "..."}`.

Polished standalone versions (open in a browser after cloning; GitHub only shows their source):
[architecture](../docs/diagrams/architecture.html), [database schema](../docs/diagrams/database-schema.html), [data flow](../docs/diagrams/data-flow.html).

### Architecture

```mermaid
flowchart LR
    FE["Frontend<br/>/api/v1"] -- "HTTP, JSON" --> MW

    subgraph API ["Backend API (FastAPI)"]
        MW["Middleware<br/>request ID, CORS"] --> RT["Routers<br/>auth, projects"]
        RT -- "who?" --> AU["Auth provider<br/>X-Dev-User-Id"]
        RT -- "may?" --> CAN["can()<br/>single rule book"]
        RT --> SV["Service layer<br/>business rules"]
    end

    ENTRA["Microsoft Entra ID<br/>staff sign-in"] -.-> AU
    SV -- "SQL" --> PG[("PostgreSQL 16<br/>constraints")]

    style CAN fill:#f6e3dc,stroke:#bf4520
    style ENTRA stroke-dasharray: 4 3
```

| Folder | Role |
|---|---|
| `app/main.py`, `app/api.py` | Create the app; mount routers under `/api/v1` |
| `app/auth/` | `dependencies.py` (current user), `providers/dev.py` (Phase 1 login), `providers/entra.py` (Microsoft sign-in, staff), `permissions.py` (`can()`) |
| `app/projects/` | `router.py` (HTTP + permission checks), `service.py` (rules), `models.py`, `schemas.py` |
| `app/tasks/` | `router.py` (statuses, tasks, assignment, `/me/tasks`), `service.py` (task rules, filters, board, assignment), `statuses.py` (per-project statuses), `models.py`, `schemas.py` |
| `app/tasks/details*.py` | Task history, comments (with @mentions), attachments and links |
| `app/task_links/` | Links between tasks: blocks / is blocked by, relates to, duplicates, clones |
| `app/sprints/` | Sprints (planned, active, completed), spillover, sprint history, backlog filter |
| `app/milestones/` | Phases, milestones and the roadmap (staff and client views) |
| `app/change_requests/` | Change requests: raise, review, impact, decision (internal: the lead; client projects: the Account Manager assesses, the client approves), comments, internal notes, files |
| `app/requirements/` | Requirements with versions, publishing for client acceptance, the client's answer |
| `app/data_center/` | Data Management Center of client projects: documents and one conversation (clients, lead PM, Account Manager, Manager). Routes for staff (`/projects/{id}/documents`, `/projects/{id}/messages`) and the same under `/client` for clients |
| `app/registers/` | Risks, issues and decisions (`/risks`, `/issues`, `/decisions` per project) |
| `app/project_reports/` | Generated reports: generate, preview, share in the app, PDF (`/projects/{id}/reports`, client `/client/projects/{id}/shared-reports`); clients make and send their own (`/client/projects/{id}/own-reports`) |
| `app/reporting/` | Status reports (draft, published, PDF) and stakeholders (incl. RACI) |
| `app/client/` | The client portal (`/client/...`): published data of the client's own projects only |
| `app/manager/`, `app/portfolio/`, `app/capacity/` | Manager dashboard, project overview, delivery cards (next action), workload, capacity (planned from active tasks; reservations are stored but not counted) |
| `app/portfolio_health/`, `app/attention/` | Project Health: per-project verdict, status board (client status, team and blockers), roadmap, blocked tasks, PDF; attention items for management |
| `app/access_policy/` | Role permission matrix and per-person project switches (administrator) |
| `app/health/` | `/health` (liveness) and `/ready` (database probe) |
| `app/notifications/` | In-app notifications, settings, 90-day cleanup |
| `app/picklists/` | Dropdown values the administrator edits; workflow values shown as protected |
| `app/admin/`, `app/organisations/`, `app/audit/`, `app/finance/`, `app/dashboard/` | Users and invites, client organisations and contacts, audit log, budget, PM dashboard |
| `app/users/` | User model, own profile (`/me/profile`) |
| `app/core/` | Config, async DB session, errors, logging, request-ID middleware |
| `alembic/`, `scripts/seed.py`, `tests/` | Migrations, demo data, pytest |

### Database schema

Five tables, integrity enforced by the database. All foreign keys use PostgreSQL's default `ON DELETE NO ACTION`.
Subsystem view: `created_by` / `granted_by` foreign keys, dates and other columns are omitted. Full DDL: `alembic/versions/0001_initial_schema.py` and `0002_custom_statuses.py`.

```mermaid
erDiagram
    users ||--o{ project_members : "user_id"
    projects ||--o{ project_members : "project_id"
    projects ||--o{ tasks : "project_id"
    projects ||--o{ project_statuses : "project_id"
    project_statuses ||--o{ tasks : "status_id"
    users |o--o{ tasks : "assignee_id"

    users {
        uuid id PK
        varchar_200 name
        varchar_320 email UK
        varchar_20 global_role "pm or developer"
        varchar_128 external_id UK "Microsoft object ID"
        boolean is_active
    }
    projects {
        uuid id PK
        varchar_20 code UK "task keys keep the code they were made with"
        varchar_200 name
        varchar_20 status
        integer task_counter "last task number"
        integer version "optimistic lock"
        timestamptz archived_at "soft delete"
    }
    project_members {
        uuid id PK
        uuid project_id FK
        uuid user_id FK
        varchar_20 project_role "project_lead or developer"
        varchar_20 source
    }
    project_statuses {
        uuid id PK
        uuid project_id FK
        varchar_50 name "unique per project"
        varchar_20 category "backlog todo in_progress blocked done"
        integer position
    }
    tasks {
        uuid id PK
        uuid project_id FK
        varchar_32 key "CODE-n per project"
        varchar_300 title
        uuid status_id FK "a status of the same project"
        text_array labels
        uuid assignee_id FK "nullable"
        integer version "optimistic lock"
    }
```

Key constraints: unique `projects.code`, unique `(project_id, user_id)` per membership, unique `(project_id, key)` per task, an estimate needs both amount and unit (amount above 0), a task can only use a status of its own project, unique status name per project. A task in a blocked-category status needs a reason (checked in the service).
A `version` column on projects and tasks gives optimistic locking: a stale update gets `409`.

### Data flow of one request

Same path for every endpoint (the example is any call that reads or writes a project).

```mermaid
sequenceDiagram
    autonumber
    actor U as PM or Developer
    participant F as Frontend
    participant A as Backend API
    participant D as PostgreSQL

    U->>F: pick a user (dev picker)
    F->>A: request + X-Dev-User-Id header
    Note over A: middleware adds X-Request-ID
    A->>D: authenticate: load user (active?)
    D-->>A: user
    A->>D: load membership facts
    D-->>A: member? assignee?
    Note over A: can(user, action, resource)<br/>deny gives 403, or 404 for non-members
    A->>D: service does the work (constraints, version check)
    D-->>A: rows
    A-->>F: JSON, or the one error shape
    F-->>U: list, form or error
```

## Run locally with a virtual environment (Windows, Command Prompt)

```
cd backend
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
copy .env.example .env
uvicorn app.main:app --reload
```

Open http://localhost:8000/docs and http://localhost:8000/health.

## Run everything with Docker (API + database)

From the repository root:

```
copy backend\.env.example backend\.env
docker compose up --build
```

## Database migrations

Alembic ends at `0054`. Every later schema change is a SQL file in `supabase/migrations/`
(`<YYYYMMDDHHMMSS>_<name>.sql`), with a rollback of the same name in `supabase/rollbacks/`. A
database is built by both, in this order (Docker and the tests do it themselves):

```
alembic upgrade head
python -m scripts.apply_sql_migrations
```

The script skips the hosted Supabase database: apply the files there by hand, after approval.

## Sign-in modes and accounts

`AUTH_MODE` in `backend/.env`:

| Mode | What it is | Where |
|---|---|---|
| `dev` | Pick a seeded user; no password (header `X-Dev-User-Id`). | Local only. The app refuses to start with it when `ENVIRONMENT=production`. |
| `local` | Email + password. `POST /auth/login` returns a bearer token (Argon2 hashes, 15 wrong passwords in a row lock the account for 15 minutes). Needs `SECRET_KEY` (32+ characters). | Staging, pilot, and for people outside the Microsoft tenant. |
| `entra` | Microsoft sign-in for Borek staff plus email + password for everyone else (clients, outside people, break-glass admin). Needs `ENTRA_TENANT_ID`, `ENTRA_API_CLIENT_ID`, `ENTRA_SPA_CLIENT_ID` and `SECRET_KEY`; see architecture doc 6.2. | Dev site, then live. |

**QA accounts (one Manager, one PM, one developer).** Set `BOOTSTRAP_MANAGER_PASSWORD`,
`BOOTSTRAP_PM_PASSWORD` and `BOOTSTRAP_DEV_PASSWORD` (12+ characters, your own choice) in
`backend/.env`. `docker compose up` then creates `qa.manager@borek.test`, `qa.pm@borek.test` and
`qa.dev@borek.test` on every start if they are missing
(`python -m scripts.bootstrap_users`; add `--reset-passwords` to overwrite). On a server run the same
command after the migrations (above), with the variables set in that environment.

**Before releasing the client approval of change requests**, run `python -m scripts.check_account_managers`.
It only reads: it lists clients with a live project and no active Account Manager. Their change requests
cannot be assessed until a Manager assigns one.

**Any other account** is created with plain SQL. Get a hash with `python -m scripts.hash_password`, then:

```sql
INSERT INTO users (name, email, global_role, password_hash)
VALUES ('Full Name', 'name@example.com', 'developer', '<hash>');
-- later password change:
UPDATE users SET password_hash = '<hash>', failed_login_count = 0, locked_until = NULL
WHERE email = 'name@example.com';
```

`global_role` is `pm` or `developer`. To switch someone off: `UPDATE users SET is_active = false ...`.

## Reading Project Offers with AI

`app/preprojects/ai_extract.py` reads the PDF of an offer on a Pre-Project: `read_offer(data)` sends
its text, page by page, to the OpenAI Responses API and returns an `OfferExtraction`. Off until
`OPENAI_API_KEY` is set; `OFFER_EXTRACTION_MODEL` picks the model (default `gpt-6-luna`). These
settings are separate from the ones of the reports below.

`POST /pre-projects/from-offer` (Account Manager, Manager) saves the PDF, a Pre-Project and its
offer, answers with the status `reading`, and reads the file in the background
(`app/preprojects/offer_reading.py`). The offer then becomes `draft` or `failed`; the record and the
file stay either way. Uploading the same file again gives the same record, and after a failure it is
read again. A reading that was interrupted, e.g. by a restart, becomes `failed` after 5 minutes.

`POST /pre-projects/{id}/offer/from-file` does the same for a Pre-Project that is there already, made by
hand or by Borek Pitch. Only the offer is added: the client, the people, the details and the documents
stay, and a different client name in the offer is a warning (`client_differs`). A failed offer is read
again from the same file, or gets another file as its next version; any other offer is never replaced.
`…/offer/read-file` and `…/offer/upload` with the form stay for offers with the status `incomplete`, and
unchanged for delivery projects.

`PATCH /pre-projects/{id}/offer` edits the draft (`app/preprojects/offer_editing.py`). What AI
read may have gaps, but an edit is only saved when the whole draft has a project name, both dates of
every phase and the due date of every milestone: otherwise 422 with one entry per field, and nothing
is saved. `send_check` in the answer lists what is missing before it can be sent, and warnings that
do not stop it. The same request selects an existing client (`client_organisation_id`) and, for a Manager,
the Account Manager. It never creates a client and never changes who follows one.

`POST /pre-projects/{id}/offer/send` sends a complete draft, or an offer locked with the form, to the
Project Manager in `project_manager_id`. While it waits for that PM, the record's PM can't be changed.

`POST /pre-projects/{id}/offer/accept` makes the project from the edited offer in one transaction, with
its client, phases, milestones and, from the client contacts, stakeholders. The code of an offer read
by AI is the first letters of the project name, with a number when it is taken.

What the frontend uses for the Project Manager:

- Sidebar badge: `GET /pre-projects/waiting-offers` → `{"waiting": 2}`, the offers sent to the
  signed-in PM and not accepted yet (0 for other roles with the tab, 403 without it). It does not
  depend on read notifications. Load it with the page, every 30-60 seconds, and again after
  `offer/accept` answers 201 or 409 `ALREADY_CREATED`. Sending changes the count of the PM, not of the
  sender, so the PM sees it with the next poll.
- Offer cards: `GET /pre-projects?offer_status=sent` (for a PM only the offers sent to them, the last
  one first, `total` counts all of them). Each item has `offer` with what a card shows: client, project
  name, the beginning of the summary, dates, number of phases and milestones, sender and sending date,
  and for the lists of the Manager and the Account Manager the file, who uploaded it and when. One
  audit entry per request (`pre_project.listed`) and no `offer.viewed`; that one is for opening
  `GET /pre-projects/{id}/offer`, which also has `can_accept` and `accept_issues` for the button.
  While AI reads, the page asks with `?poll=true`: the same answer and access, but no `offer.viewed` as
  long as the offer is `reading` or `failed`. The answer that brings the content is logged as a view.
- One status per record: `offer_status`, and `status` (the picklist) only when that is null. The filter
  follows it: `offer_status=…` for records with an offer, `without_offer=true` for the others, with
  `status=…` for one of the picklist. For a PM an offer that was not sent yet counts as none.
- Notifications: `offer.sent` (the PM; `actor` is who sent it) and `offer.accepted` (who sent it, the
  Account Manager, the Managers) have `entity_type` `pre_project` and `entity_id`, the Pre-Project to
  open. After accepting, its `project_id` is the delivery project; `params` has its `project` (code)
  and `name`, and `sent_by`, the id of who sent the offer: that person reads "Your project offer was
  accepted", the others which offer it was.

## AI-written reports

A report of type `other` with a `prompt` (instead of a `summary`) is written by an AI model:
`POST` / `PUT /projects/{id}/reports` for the people who may generate reports, and
`POST /client/projects/{id}/shared-reports` for clients. Off until `AI_PROVIDER`, `AI_API_KEY` and
`AI_MODEL` are set (`backend/.env`; all settings with explanations are in `live.env.example`).

- `app/project_reports/ai_context.py` reads and filters the project data **before** anything is
  sent. Clients (and staff with `for_client: true`) get only what the client portal shows. Not put
  in for anyone: names of people, effort, money, comments, files, chat.
- `app/project_reports/ai_writer.py` holds the instructions, the check of the answer and the limits.
- `app/core/ai.py` calls the provider. Tests replace `ai.deliver`; no test needs a key.
- The text is saved as the report's `summary`, a draft like any other. A staff report written from
  internal data can not be shared with the client (409 `AI_REPORT_INTERNAL`).
- Both report lists answer `ai_available`, so the screens say so up front while no provider is set up.
- Errors by code: `AI_NOT_CONFIGURED`, `AI_UNAVAILABLE`, `AI_OVERLOADED`, `AI_BUSY` (503),
  `AI_TIMEOUT` (504), `AI_INVALID_RESPONSE` (502), `AI_REPORT_IN_PROGRESS`,
  `REPORT_DATA_INSUFFICIENT` (409), `RATE_LIMITED` (429). Nothing is saved in any of these cases.

Clients can also generate every report type under `/client/projects/{id}/own-reports`,
then send their reports to the project team. Only their author can edit a client report.

### The Borek report (project team)

Pages, sentences and AI contract follow the reports spec and example of 29.12.2026 (Borek CI, White
Paper Master 2.1): cover, contents, one content page per chapter, closing page.

- Main types: `project_status`, `milestones`, `steering` (one content page, never for the client)
  and `ai`. `tasks`, `change_requests` and `other` use the same pages. Clients keep their own
  screens.
- `app/project_reports/document.py` composes a report when it is generated (In short, chapters,
  conclusion) from fixed sentences and stores it in `content.document`; `texts.py` holds the
  wording in English and German. Progress in a report is done tasks of all tasks, not the
  milestone progress of the roadmap.
- `app/common/borek_page.py` places every line on A4 pages. `GET .../reports/{id}/pages` gives these
  positions to the app and `GET .../reports/{id}/pdf` paints the same ones, so both are identical.
- Type `ai` is written by Claude when `ANTHROPIC_API_KEY` is set, else by the provider of
  `AI_PROVIDER` (OpenAI: `AI_PROVIDER=openai`, `AI_API_KEY`, `AI_MODEL`), with the same prompt. `ai_report.project_facts` is all
  that is sent; `ai.write_report` holds the prompt. Too long is cut, missing parts and figures that
  are not in the data are dropped. Without 2 chapters or with a banned word it goes back once; then
  503 and nothing is saved.
- `POST .../reports/{id}/review` puts the signed-in person's name on an AI report; editing clears it.

The structured report writer (`app/project_reports/ai.py`) remains available when
`ANTHROPIC_API_KEY` is set and `AI_PROVIDER` is off. It saves sections in `content.written`,
uses `client_data` to select the client-safe view, and enforces `AI_REPORTS_PER_DAY`.
An explicit `AI_PROVIDER` selects the summary writer described above instead. Neither writer
runs without its configured credentials; all provider calls in the tests are mocked.

The Alembic chain ends with 0049 (locked offers), 0050 (client reports), 0051 (structured AI
metadata), 0052 (Data Management Center) and 0053–0054 (client answers to change requests). CR2 is
the SQL file `20261229224500_borek_reports.sql`: Steering summary and AI report as types, and the
reviewer of an AI report.

## Checks (the same ones CI runs)

```
ruff check .
ruff format --check .
mypy app
pytest -n 4
```

Fix formatting automatically with `ruff check . --fix` and `ruff format .`.

Tests:
- `pytest -n 4` runs the suite on 4 workers (pytest-xdist). Each worker gets its own database
  (`<name>_test_gw0`, `_gw1`, ...), created and migrated on first use. Plain `pytest` runs in one
  process on `<name>_test`.
- While working on one area, run just that file without workers: `pytest tests/test_sprints.py`,
  or `pytest -x --lf` (stop at the first failure, re-run only the last failures).
- `tests/test_openapi_contract.py` fails when `docs/api/openapi.json` is out of date. Re-export it
  with `python -m scripts.export_openapi` after any API change and commit it with the change.

## Dependencies

Versions are pinned in `requirements.txt` (runtime) and `requirements-dev.txt` (tools).
Change a version in the file, rebuild the Docker image and reinstall in the venv together.
