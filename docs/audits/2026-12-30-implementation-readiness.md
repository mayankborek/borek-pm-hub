# Borek Flow — Phase 1 Implementation Readiness Audit

Date: 2026-12-30  
Scope: source audit only; no fixes, hosted Supabase changes, paid AI calls, commit, push, or deploy performed.

## 1. Repository state

- Branch: `dev`, tracking `origin/dev`.
- HEAD: `371eec4 update into docker compose prod`.
- Working tree was already dirty: `frontend/src/app/routes.ts` and `frontend/tsconfig.tsbuildinfo` are modified. These changes were not touched.
- Supabase migration history is SQL-based under `supabase/migrations`; no new migration was added.

## 2. Executive summary

The CR1/CR2 foundations are substantial: Pre-Projects, offer drafts/conversion, project roadmaps, portfolio health, shared PDF styling, role-aware routes, and Task 7a AI “Other” reports exist in source. They are not yet a complete implementation of this Phase 1 request.

Main blockers are: no confirmed Borek CI source-of-truth document in the repository; AI reporting is project-scoped and the existing provider configuration allows `openai` or `anthropic` even though this request requires preserving the agreed OpenAI provider/model; All Projects Status still contains headline type tabs and KPI filters; Weekly View is not a comprehensive project/period/status/team filter surface; the consolidated roadmap does not expose every requested signal; progress is calculated in multiple places; and role/navigation cleanup remains incomplete.

## 3. Requirement status

| Requirement | Status | Evidence / finding |
|---|---|---|
| Update logo | Partial | Multiple Borek/Borek Flow assets exist (`frontend/src/assets/*`); `RoleSidebar` currently imports `borek-solutions-nav-white.svg`. No verified CI source-of-truth or single approved replacement is present. |
| Pre-Projects first tab | Incorrect | `RoleSidebar.tsx` appends Pre-Projects after Projects, status, and Change Requests; authorization is permission-driven. |
| Simplify navigation | Partial | Shared `RoleSidebar` exists, but `DevProjectsNav`, project switchers, role-specific route families, and Projects/Overview overlap remain. |
| Corporate Identity for reports | Partial | `backend/app/common/borek_pdf.py` and `borek_page.py` centralize styling; client PDF (`backend/app/client/pdf.py`) is separate and simpler. CI compliance cannot be verified without the official CI document. |
| Reporting → Other to AI Reporting | Partial | `ReportKind.AI` and localized “AI report” text exist, but legacy `Other` remains in backend/config terminology and the full navigation/label migration is not demonstrated. |
| Prompt-based project AI reports | Implemented, project-scoped | `backend/app/project_reports/service.py`, `ai_context.py`, `ai_writer.py`, and report routes support prompt generation with draft/provenance and limits. |
| Cross-project AI reports | Not implemented | Existing context and report service are project-oriented; no verified cross-project prompt/context endpoint or UI. |
| Preview/edit/export AI reports | Partial | Draft/report detail and PDF/report infrastructure exist; complete AI-specific preview/edit/export workflow and supported-format matrix are not unified. |
| Rename Project Health | Partial | Route/sidebar/topbar already use “All Projects Status”, but component comments, headings, and breadcrumb fallback still say Project Health. |
| Remove headline tabs | Not implemented | `PortfolioHealthPage.tsx` renders Internal Projects and External Projects tabs and KPI filter buttons. |
| Weekly View filters | Partial | Portfolio health has roadmap-week selection; task/dashboard views have narrower filters. No single comprehensive project + period + status + team Weekly View was verified. |
| Progress calculations | Implemented incorrectly / inconsistent | `projectUi.completionOf`, dashboard `completion_percent`, milestone roadmap aggregation, health/report progress, and client/report progress are separate paths. Custom done categories and no-milestone/unphased/reopened/archived cases need one documented rule. |
| Consolidated Project Roadmap | Partial | `/portfolio-health/roadmap` and `PortfolioRoadmap` exist, with phases/milestones and progress; requested blocked tasks, team issues, declined/under-review CRs, and upcoming deliverables are not all shown as one expandable project-row workflow. |
| Developer clickable My Work cards | Partial | My Work/dashboard cards and task routes exist, but click-through coverage for every card/detail target was not established; project navigation still has duplicate/legacy paths. |
| Remove developer Projects tab | Partial | `RoleSidebar` omits Projects for developers, but `DevProjectsNav` still explicitly renders a Projects group and `DeveloperProjectsPage` remains the project catalog. |
| PM Requirements & Acceptance tab | Partial | Route redirects `requirements` to `change-requests`, but requirements models/API/components remain and the dependency/data-preservation impact has not been formally retired. |
| Role permissions/isolation | Partial | Guards, `useMyPermissions`, access policy, and project-scoped services exist. Prior audit findings identify inconsistent fact loading/list scoping and require end-to-end verification. |
| German/English, dark mode, responsive | Partial | Translation context and theme tokens/dark overrides exist. Full EN/DE + light/dark responsive rendering was not executed in this audit. |

## 4. Relevant implementation map

Frontend: `frontend/src/app/{routes,router,guards}.tsx`, `layouts/RoleSidebar.tsx`, `layouts/DevProjectsNav.tsx`, `features/portfolioHealth/*`, `features/projectReports/*`, `features/projects/*`, `features/developer/*`, `features/milestones/*`, `shared/prefs/{de,translate}.ts`.

Backend: `backend/app/portfolio_health/{router,service,overview,roadmap,report,report_pdf}.py`, `backend/app/project_reports/*`, `backend/app/common/{borek_pdf,borek_page}.py`, `backend/app/milestones/*`, `backend/app/tasks/*`, `backend/app/access_policy/*`, and role routers.

Database: `supabase/migrations/20261229122656_project_offer_draft_flow.sql` and `20261229224500_borek_reports.sql`, with matching verification/rollback scripts. Existing report, milestone, phase, task, change-request, access-policy, and status-report relationships should be reused; no schema change is justified by the audit alone.

## 5. Progress audit

Observed calculation/display locations include `projectUi.completionOf`, dashboard project cards, developer project cards, milestone `ProjectProgress`, milestone/phase roadmap rows, portfolio health/report services, client report projection, and status/report schemas. The backend roadmap comments claim a shared server value, but frontend fallbacks still independently average milestones.

Cases requiring a business decision before implementation: whether cancelled/archived tasks are excluded or frozen in historical progress; whether blocked tasks count as incomplete (recommended); whether a milestone with no tasks is explicitly marked “not measurable” or counts as zero; weighting of milestones/phases; treatment of unassigned tasks; and whether reopened tasks reduce progress immediately. Recommendation: define one backend task-based aggregate, return it from project/roadmap/health/report endpoints, and remove UI fallbacks.

## 6. AI reporting audit

The existing implementation uses configurable `AI_PROVIDER`, `AI_MODEL`, URL, limits, context size, and concurrency in `backend/app/core/{ai,config}.py`; it does not hardcode a model. However, configuration currently permits both `openai` and `anthropic`, while the request says to preserve the previously agreed OpenAI provider/model. No paid request was made. Project context is filtered through `ai_context.py`; draft/provenance, language, rate limits, and structural validation are present. Cross-project context, centralized CI template selection, and a complete edit/preview/export matrix remain open.

## 7. Dependencies and implementation order

1. Obtain/record the official Borek CI document and confirm OpenAI model/configuration.
2. Document and approve the shared progress rules; implement one backend source of truth.
3. Map existing routes/components and permissions, then consolidate navigation without deleting data or business APIs.
4. Finish All Projects Status/Weekly View filters and the consolidated roadmap from the shared aggregates.
5. Extend AI reporting to cross-project context and unified preview/edit/export, reusing the existing provider and report template.
6. Run focused role, permission, calculation, localization, theme, responsive, and report export acceptance tests.

## 8. Acceptance criteria

- Authorized users see Pre-Projects first; unauthorized users do not see or reach it.
- No duplicate developer Projects entry remains; every My Work card has a tested, permission-safe destination.
- PM navigation no longer presents a Requirements & Acceptance tab, while existing requirement/change-request data and routes remain safely preserved or deliberately redirected.
- All Projects Status has no headline tabs and supports the approved filters; Weekly View filters project, period, status, and team in URL/shareable state.
- Roadmap rows expand to phases/milestones and show the agreed progress, blocked tasks, issues, CR states, and upcoming deliverables with project isolation.
- Every displayed percentage comes from the shared backend aggregate and has explicit empty/archived/cancelled/reopened behavior.
- AI reports enforce role/project visibility, use the configured OpenAI provider/model, support project and approved cross-project prompts, and provide branded preview, edit, and documented export formats without paid calls in tests.
- EN/DE, light/dark, keyboard, 390px/768px/1440px, loading/error/empty, and long-content states pass focused acceptance checks.

## 9. Risks and unresolved decisions

- CI assets/fonts/colours are not verifiable against an official source in this repository.
- Cross-project AI raises privacy, audience, and prompt-injection/context-size decisions.
- Removing tabs can strand deep links unless redirects and business-function ownership are explicitly retained.
- Existing dirty files may contain user work and must not be overwritten.
- Separate client and Borek PDF implementations can drift unless the shared template is made authoritative.

## 10. Complexity estimate

Medium: navigation and label cleanup; Medium-high: shared progress source and All Projects Status/Weekly View/roadmap integration; High: cross-project AI reporting with permissions, branded editing/export, and acceptance coverage. No implementation should begin until CI, provider/model, and progress-rule decisions are recorded.

## Final classification

Fully implemented: foundational role-aware routing/access patterns, Pre-Projects/offer flow, project roadmap primitives, and the existing project-scoped Task 7a AI draft generation path.

Partial: branding, navigation simplification, AI report lifecycle, developer workflow, PM requirements retirement, All Projects Status, roadmap completeness, localization/theme/responsive validation, and permission consistency.

Missing or incorrectly implemented: cross-project AI reports, comprehensive Weekly View, tab removal, a single verified progress source of truth, and the full requested consolidated roadmap signal set.
