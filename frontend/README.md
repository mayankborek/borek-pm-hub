# Borek Flow – Frontend

React 19 + TypeScript + Vite, with TanStack Query for server data and React Router for pages.

```bash
npm install
npm run dev         # http://localhost:3000, /api proxied to the backend on :8000
npm run typecheck   # the check CI runs
npm run build       # typecheck + production bundle in dist/
npm run test:offer-upload  # uploading, checking, editing and sending an offer, in headless Edge/Chrome with a mocked API
```

The backend must be running (see the root [README](../README.md)). `VITE_API_BASE_URL` points the
bundle at another API; the default is `/api/v1` on the same origin (nginx proxies it in Docker and
on the servers).

## Structure

```
src/
├── app/          Router (router.tsx), every URL (routes.ts), route guards, providers
├── layouts/      PM and Developer shell (sidebar + top bar)
├── features/     One folder per area (see below)
├── shared/
│   ├── api/      client.ts: every API call goes through it (token, refresh, error shape)
│   ├── prefs/    Language and theme; de.ts = German texts, t() translates
│   ├── ui/       Shared pieces: loading / empty / error states, pills, toasts, badges
│   ├── config/   env.ts
│   └── styles/   Global styles and colour variables (light + dark)
├── main.tsx
└── redirect.ts   Microsoft sign-in redirect page
templates/        Static HTML design references. Do not import.
```

| Feature folder | What it holds |
|---|---|
| `auth` | Sign-in (Microsoft for staff, email + password), set / forgot password, current user |
| `dashboard`, `projects`, `tasks` | PM dashboard, projects (overview, backlog, board, sprints, settings, people), task list and task detail |
| `developer` | My Work and developer notifications |
| `milestones`, `changeRequests`, `requirements`, `reports` | Roadmap, change requests, requirements and acceptance, status and generated reports |
| `portfolioHealth` | Project Health, shared by PM, Manager and Account Manager |
| `manager` | Manager shell: dashboard, project overview and board, team (workload, capacity) |
| `accountManager` | Account Manager shell: dashboard, projects, reports, stakeholders |
| `client` | Client Portal, plus the shared portal screens Managers and Account Managers reuse (`staffPortalMapper.ts` builds them from the staff API) |
| `admin` | Administrator console: users, organisations, role permissions, picklists, audit log |
| `profile`, `errors` | Own profile and settings, error pages |

## Roles and where they land

| Role | Home | Area |
|---|---|---|
| PM | `/dashboard` | `/projects`, `/tasks`, `/portfolio-health` |
| Developer | `/my-work` | `/projects`, `/tasks` |
| Manager | `/manager` | `/manager/...` |
| Account Manager | `/account-manager` | `/account-manager/...` |
| Client | `/client` | `/client/...` (own sign-in at `/client/login`) |
| Administrator | `/admin/users` | `/admin/...` |

## Rules

- Add URLs only in `app/routes.ts` (`paths`); sidebar entries of the PM shell go in `navItems`, the Dashboard tabs of the PM, Manager and Account Manager in `features/dashboard/DashboardTabs.tsx`.
- Route guards and hidden buttons are for a tidy screen only: the backend enforces every permission.
- All API calls go through `shared/api/client.ts`; read errors with `parseApiError`
  (`features/projects/projectsApi.ts`) or `describeApiError` (`shared/api/client.ts`).
- Every visible text goes through `t()`; add the German text to `shared/prefs/de.ts`.
- Show the shared loading, empty and error states (`shared/ui/States.tsx`) instead of blank screens.
- The API contract is `docs/api/openapi.json`. `python -m scripts.check_frontend_api` (in
  `backend/`) lists frontend calls without a backend route.
