# Borek Flow platform audit

24 December 2026 · Local working-tree review · No implementation changes

## 1. Executive assessment

Borek Flow has a substantial operational backend and recognizable role-specific workspaces. Its strongest areas are project/task integrity, explicit client-organisation isolation, versioned requirements, guarded change-request decisions, project-health calculations and the new Data Management Center. The main obstacle to a complete product is the distance between backend capability and the journeys users can actually finish through the interface.

The platform should not yet be considered fully production-ready on the evidence of this audit. The most urgent issue is the client reassignment boundary: its new safeguards cover Data Center content and waiting approvals, but other published project history can move into a different organisation's visible scope. This is a **Critical source-confirmed confidentiality defect**, not a claim that production data has already been disclosed (BF-001).

Other release priorities are effective access revocation, client requirement acceptance, reliable pagination, honest failure states and consistent project closure. Manager task screens still offer operations deliberately denied by the server. Several important responsibilities are implemented only as APIs: status-update publication, registers, sprint planning, audit-log inspection and working-schedule maintenance.

The backlog contains **37 findings: 1 Critical, 20 High and 16 Medium**, comprising 19 confirmed defects, 9 missing workflows, 4 UX improvements and 5 technical improvements. Priorities reflect potential user/business impact, not exploitation evidence. Missing functionality is distinguished from a broken existing action. Source-confirmed behavior is distinguished from runtime validation throughout.

Recommended direction: retain the modular FastAPI/React application, current database, shared components and Borek visual identity. Finish and reconcile existing workflows before adding new subsystems.

## 2. Scope, evidence and limitations

The reviewed baseline is the **working tree**, including extensive pre-existing modified and untracked feature work. Git HEAD was `77a74f4239d73fe87f331d2162f5edd79695a2b2`; this hash alone does not identify the reviewed feature state. None of those application changes were edited by the audit. The deliverables in this directory are new audit artifacts.

Evidence sources: root/backend/frontend READMEs, backend architecture document, current route tree, backend routers/services/models and migrations, API contract, feature hooks/components/styles, deployment configuration and focused existing tests. The [source inventory](source-inventory.md) indexes the source tree, and the [API inventory](api-inventory.csv) records 261 current HTTP operations across 181 paths, including health endpoints. Inventory coverage does **not** mean every source line was manually verified. Deep tracing concentrated on authorization, client isolation, the project lifecycle, recent changes and the role journeys described below.

The original **Borek Flow Final Changes document is not present** among repository documents or attachments supplied for this audit. Source comments and tests provide partial requirement evidence; similarly numbered `CR 4/5/7` comments cannot safely be assumed to mean `Final Changes Task 4/5/7`. Completion against the original acceptance criteria remains unverified where that source is missing.

This is a comprehensive **source-based audit**, not a rendered visual sign-off or an end-to-end execution certificate. No production or shared database was accessed; no database was started, queried, migrated or seeded. No paid AI call, external provider request, deployed-site interaction or extensive regression suite was performed. No dependency installation or architectural rewrite was undertaken.

Validation performed:

- `npm run typecheck`: passed.
- Existing `scripts.check_frontend_api`: found 193 frontend calls and 261 backend operations; exited 1 for a dynamic offer URL its parser could not resolve. Manual tracing shows `file` and `pdf` are valid routes. Its 91 allegedly uncalled operations include dynamic/helper calls, so that output is not accepted as a definitive missing-feature list.
- Two isolated, database-free policy probes: a member with project view disabled still has task view; `ensure_writable` accepts a completed project. These support BF-002 and BF-008.
- API inventory generated from the current app schema with explicit test/dev settings and an unused loopback database endpoint. App construction does not establish a database connection.
- Literal translation-key scan: 2,166 calls examined, 44 occurrences/41 unique keys absent from the German dictionary. See [localization gaps](localization-gaps.csv). This is not a complete translation audit: dynamic labels, component-translated props, backend text and PDFs need separate review.

Existing tests were inspected as evidence of intended coverage, **not reported as passing**. Examples: `test_data_center.py`, `test_change_request_approval.py`, `test_ai_reports.py`, `test_pre_projects.py`, `test_permissions.py`, `test_acceptance_defects.py`. Backend test fixtures create/drop schema on a configured PostgreSQL server; they were deliberately not invoked for this audit.

## 3. Current architecture and data assessment

The frontend uses React, TypeScript, React Router and TanStack Query, organized by feature. Separate Admin, Manager, PM, Developer and Client/AM shells reuse components but also accumulate layout scopes and role-specific mappings. The backend is a modular FastAPI application with async SQLAlchemy, PostgreSQL and Alembic; routers generally authorize, services perform business rules, and schemas define validation/contracts. Keep this structure.

The database is much richer than the old five-table README diagram. Its principal relationships are:

| Domain | Relationships and integrity | Audit assessment |
|---|---|---|
| Identity/client organisation | User has global role; client contacts belong to organisation; OrganisationAccountManager grants commercial oversight | Organisation-wide client access is an explicit current rule. Project contact rows do not define the portal boundary. |
| Project/team | Project belongs to client when external; ProjectMember assigns lead/developer project role | Global role alone is insufficient to determine edit rights. PM member and PM lead differ. |
| Work | Task references project status, milestone and sprint through project-consistent foreign keys | Composite constraints prevent cross-project task references; estimate pairs/dates and optimistic versions are useful safeguards. |
| Pre-project/offer | Assigned PM/AM, versioned offer, optional linked delivery project and imported plan | Conversion is atomic and limited to assigned PM; AM handover to organisation is missing. |
| Requirements | Requirement plus content versions and published-version client responses | Sound versioned acceptance backend, incomplete client UI. |
| Change requests | Project-scoped request, assessment and decision state, shared/internal comments and attachments | Client-only external decision boundary is strong; reassessment recovery is missing. |
| Reporting | StatusReport publication and ProjectReport generated snapshots coexist | Two different data lifecycles are presented as one report family without complete publication wiring. |
| Data Center | ProjectDocument, ProjectMessage, project-consistent attachment links, uploader/sender role snapshot | Good transactional/idempotent design; same-role removal and notification policy should be clear to users. |
| Oversight | Status board, attention items, registers, capacity schedules and historical reservations | Good calculation foundation; several input-maintenance screens are absent. |

Useful protections to preserve: server-side `can()`, inactive-user checks, separate staff/client routes, client-visible schema filtering, optimistic locking, row-locked client decisions, composite project foreign keys, soft archival, standardized errors/request IDs, authenticated downloads, bounded streamed uploads and notification writes in the initiating transaction. Local authentication checks active users and token versions; Entra uses the established JWT library to validate signature, audience, issuer, tenant, expiry and delegated scope. These implementations were inspected; live identity configuration was not verified.

Important architectural gaps: permission overrides do not consistently reach all paths; visibility is not a shared prerequisite for child actions; list scope and action authorization can disagree; offer authorization is a special bypass of normal project lifecycle checks. These need consolidation within existing helpers, not replacement of the application.

## 4. Role-by-role audit

### Administrator

**Responsibilities:** users, roles, organisation/contact onboarding, client AM assignments, access policy and configuration. The Admin is intentionally not a universal project operator. Existing pages: Users/list/detail and invitations, client organisations/list/form/contacts, Access/roles/person/project sections, Pre-Projects configuration, profile/security/notification/preferences settings. Pre-project backend reading is allowed, but UI emphasizes configuration. Audit read and schedule/configuration APIs exist beyond the visible routes.

**Daily support:** user and organisation setup is broadly covered. Role/project switches are valuable, but their apparent precision exceeds consistent enforcement. Manager overrides can be saved yet omitted from normal resolution; disabling View project leaves other data/actions available (BF-002/003). Fixed paused Manager actions should not look editable.

**Missing/improve:** audit-log screen, direct user lookup beyond first 100, discoverable configuration, effective-permission explanations and truthful client-access scope (BF-011/024/027). Keep project data restrictions. The static zero-notification Admin bell is consistent with backend Admin notification settings being empty; it should be removed or clearly unavailable rather than expanded into project alerts without a requirement.

### Manager

**Responsibilities:** cross-project oversight, escalation, staffing, pre-project assignment and approved project/report/stakeholder operations. Existing pages: dashboard, Projects, project Overview/Backlog/Board/Reports/Offer/Data Center/Stakeholders, pre-projects/detail, Project Health/detail, all change requests/detail, Team capacity/workload and account settings. Create project and My Tasks depend on role switches; My Tasks is off by default.

**Daily support:** strong visibility and a useful task-derived capacity model. The Manager may read/comment on CRs but must not assess or approve external requests. Task mutation is explicitly paused server-side, yet shared board/backlog components still show prohibited controls (BF-014). Do not “fix” this by giving Managers more power; align the controls to current policy.

**Missing/improve:** direct management decision queue, named attention owner/due date, working schedules, register maintenance where policy allows, a usable status publication flow and correctly scoped access overrides (BF-003/020/022/025/036). Consolidate project/health navigation instead of copying PM pages into more wrappers. Preserve PM ownership of status-board assessments: Manager reads, lead PM edits.

### Project Manager

**Responsibilities:** delivery setup, team, work/plan, client handovers, requirements publication, internal CR assessment/decision, reporting, project health and closeout. Existing pages: Dashboard; Projects/create/edit; project Overview/Backlog/Board/Members; Milestones/roadmap; Change Requests with embedded Requirements; requirement/CR detail; Reports/preview; Project Offer; client-project Data Center; Settings/People/member detail; pre-projects/detail, Project Health and account settings. Backend also supports sprints, registers, stakeholders, status publication and project invitations.

**Daily support:** tasks/boards/milestones are substantial. Rights depend on being lead; a PM who is merely a member follows developer-like rights. Current UI often checks only global PM role and displays editing anyway (BF-027). The external CR policy correctly moves assessment to the assigned AM and decision to the client; PM should see delivery follow-up, not an approval button.

**Missing/improve:** client acceptance completion, sprint/register editors, status-update publication, complete team/contact lifecycle, reliable 201+ task handling and closeout (BF-005/009/010/017/020/022/023). Requirements are buried under Change Requests and deserve clearer scope/acceptance navigation. Simplify multi-step acceptance review where appropriate, while keeping the client preview; the local checkbox checklist should not be described as persisted review evidence.

### Account Manager

**Responsibilities:** assigned-client relationship and commercial oversight, pre-project reading, external CR assessment/send-to-client, reports/stakeholders/status, Data Center collaboration. Reads all internal projects by explicit rule; internal projects remain read-only except separate legitimate membership rights. Existing pages: dashboard, Projects/overview/reports/stakeholders/offer/Data Center, all CRs/detail, pre-projects/detail, Project Health/detail, task list and account settings. Backlog route exists but its tab is intentionally hidden; no Board is offered.

**Daily support:** the new Offer tab naturally reuses the shared offer view and adds project facts. Assigned AM is view-only. The largest gap is the dashboard: upcoming milestones occupy “Your next actions,” while the role's essential assessment queue is not first-class (BF-036). Conversion can lose the AM's organisation assignment (BF-006).

**Missing/improve:** actionable assessment queue, recall/reassessment, clear “waiting on client,” role-appropriate commercial/report actions and accurate partial-failure states (BF-007/012/021). The read-only Reports library says “Create, review and share” despite offering no creation action; match copy to actual capabilities. Preserve restricted internal-project reading and do not add unnecessary task editing.

### Developer

**Responsibilities:** assigned delivery work, blocker reporting, comments/files/links and personal prioritization within project membership. Existing pages: My Work, project list/Overview/Backlog/Board/Members, task create/detail, notification UI and account settings. Can create tasks as member; status/priority only on assigned tasks; schedule changes require creator and assignee to be self. No client portal, Data Center, offers, CRs, finance or Project Health.

**Daily support:** focused workspace is appropriate. Task detail exposes priority editing but drops priority from the outgoing developer diff (BF-015). Scheduling uses mutable reporter identity in UI instead of creator identity (BF-016). A broad delete affordance intentionally relies on eventual backend denial and should instead use effective capability. Large-project truncation affects delivery work.

**Missing/improve:** coherent own-task edit controls, complete task lists, useful requirement-answer notification destination and role-safe closed-project navigation. Add only a scoped requirement/deliverable context link if agreed; do not grant internal CR/commercial access as a shortcut. Keep blocker reason and retry/saved-state behavior.

### Client

**Responsibilities:** review published progress/plan, accept delivered requirements, raise and discuss changes, approve AM assessment, exchange documents/messages and contact the responsible team. Existing pages: Home, Projects, project Overview/Milestones/Reports/detail/Data Center/Change Requests with request query selection/Contacts and account settings. AI Other report generation produces a private draft from portal-visible facts. Backend requirement reading/responding exists; general report generation/edit/share does not.

**Daily support:** portal isolation is intentionally **all nonarchived external projects of the user's organisation**, not individually named projects. This is not classified as a defect. The missing requirement response view is a core business blocker. Current lifecycle counts conflate task progress with project completion; clients cannot rely on Active filters (BF-005/026).

**Missing/improve:** exact approval/acceptance deep links, understandable assessed-date changes, stale-assessment recovery through AM, accessible historical reports under agreed retention policy and clearer Data Center audience/removal/draft behavior. Do not introduce task boards or internal budgets to solve these gaps.

## 5. Responsibility and permission matrix

This table describes default **server** policy, not a promise that a UI action exists. `L` means PM lead; `A` means assigned client AM; `Mbr` means project member. Role settings can remove configurable rights; project overrides may change allowed actions, subject to fixed policy. Clients always use the isolated client API. The [full computed permission matrix](permission-matrix.csv) evaluates every Action for six roles and nine resource scenarios using the current `can()` function. It is a rule-level artifact: it does not simulate service validation, valid role/scenario assignment, database overrides, publication filtering or route-specific checks.

| Responsibility/action | Admin | Manager | PM | AM | Developer | Client |
|---|---|---|---|---|---|---|
| Manage users/roles/organisations | Yes | No | No; limited project invitation paths | No | No | No |
| Configure role/project switches, audit | Yes | No | No | No | No | No |
| Read delivery projects | No general access | All | Member; some led archived | Assigned clients + all active internal + membership | Member, nonarchived | Own organisation, external, nonarchived |
| Create projects | No | Configurable | Yes | No | No | No |
| Update/archive/team management | No | Yes under policy | L | No general lead rights | No | No |
| Change project status | No | Yes | L | A, subject to settings | No | No |
| Create/edit/assign/import/archive tasks | No | Fixed paused | L; member creation separately | Member developer-like rights only | Member creation; no general edit/assign | No |
| Own task priority/status | No | Fixed paused | L or assigned member | Assigned member where applicable | Assigned member | No |
| Own task schedule | No | Fixed paused | L or creator+assignee | Creator+assignee member | Creator+assignee member | No |
| Task comment/file/link | No | Comments/files; task links paused | Authorized member/lead | Authorized member | Member | No |
| Plan milestones/sprints/registers | No | Yes in backend | L | Read through permitted project/task scope | Read through permitted scope | Published visible plan only |
| Manage requirement/publish | No | Yes in backend | L | Read under project scope | Read under project scope | Published versions/respond only |
| External CR assessment/send | No | No | No | A only | No | No |
| External CR approve/decline | No | No | No | No | No | Organisation client contact |
| Internal CR assess/decide | No | No | L | Read only | No | No |
| CR read/comment | No | Read/comment | L; external read/comment | A read/comment; internal reading | No | Own organisation shared conversation |
| Reports/stakeholders management | No | Yes | L | A; internal reading limited to permitted/shared data | No report management | Published/shared only |
| Finance | No | Yes | No | A | No | No |
| Status board edit | No | Read | Lead PM only | Read permitted projects | No | No |
| Capacity/workload | Schedule admin API | Oversight; schedules API | Project reservation backend only | No | No | No |
| Pre-project | Configuration/read backend | All, edit and assign PM/AM | Assigned PM edit; convert accepted offer | Assigned AM read | No | No |
| Delivery offer | No | View/upload | L view/upload | A view | No | No |
| Data Center | No | External projects | External L | External A | No | Own organisation external projects |

Do not infer “Admin can manage everything,” “Manager can edit tasks,” or “AM is a lead” from global role names. Those interpretations contradict explicit current policy. Some role guide comments are stale; the table follows executable policy and domain helpers. Several conflicts between that policy and UI are findings, not recommendations to widen rights.

## 6. Feature availability matrix

`UI` = routed user workflow exists in source; `RO` = read-only; `API` = backend capability but missing complete UI; `Partial` = journey incomplete/mismatched; `—` = unavailable/intentionally excluded. Scope restrictions above still apply. This matrix does not certify runtime behavior.

| Feature | Admin | Manager | PM | AM | Developer | Client |
|---|---|---|---|---|---|---|
| Relevant home/dashboard | Users landing | UI | UI | UI; weak assessment focus | My Work UI | UI |
| Users/invitations | UI | Project API | Partial | — | — | Invitation acceptance UI |
| Organisations/contacts/AM assignment | UI | Read/project API | Read/project API | Read | — | Own contact view |
| Role and person access | UI; enforcement gaps | — | Limited member settings | — | — | — |
| Pre-projects | Config UI | UI | UI assigned | RO assigned | — | — |
| Versioned offers/conversion | — | UI edit/assignment; no conversion | UI assigned/conversion | RO | — | — |
| Projects/overview | — | UI | UI | UI | UI scoped | UI scoped |
| Board/backlog/task work | — | RO intent; wrong controls | UI; capped lists | Hidden backlog route/RO; task list | UI; edit defects | — |
| Phases/milestones/roadmap | — | Health/read; backend manage | UI | Health/read | Some API/read | Visible roadmap RO |
| Sprint lifecycle | — | API | API | Read filter only | No planning UI | — |
| Requirements authoring/publication | — | API | UI embedded under CR | Read/API | Read/API | — |
| Requirement response | — | Track/API | Track UI | Read/API | Notification/API context | API; no response UI |
| External change requests | — | RO/comment | RO/comment | Assess/send UI | — | Raise/discuss/decide UI |
| Internal change requests | — | RO/comment | Review/decision UI; submit UI absent | RO | — | — |
| Data Center | — | UI external | UI external lead | UI external assigned | — | UI organisation |
| Published status update authoring | — | API | API | API | — | Read portal |
| Generated reports/preview/share/PDF | — | UI | UI | RO shared; API manage assigned | — | Read; own AI Other draft |
| Risks/issues/decisions maintenance | — | API | API | Read/API | Read/API | — |
| Project Health/status board | — | UI/read assessment | UI; lead edit | UI/read | — | Published progress only |
| Management attention | — | UI/read | UI lead add/edit/resolve | UI/read | — | — |
| Capacity/workload | Schedule API | UI read | — | — | — | — |
| Working schedule edits | API | API | — | — | — | — |
| Finance | — | API | — | API assigned | — | — |
| Audit log | API | — | — | — | — | — |
| Notifications/history | Empty Admin shell | Bell; no full history | Bell; no full history | Bell; no full history | Bell; limited destinations | Bell; no full history |
| Profile/security/theme/language | UI | UI | UI | UI | UI | UI |
| Closeout/archive | No project UI | Partial | Partial | Access lost on archive | Partial/forbidden final link | Access lost on archive |

Additional narrow UI omissions should be incorporated into their parent work rather than opened as unrelated feature projects: internal CR submission, full task-comment archive controls, person role changes, task external-link attachment and project archive discovery are examples of existing backend actions without a clear complete UI journey. Do not treat every uncalled API as a product requirement: legacy reservations are intentionally excluded from capacity and need no new primary screen.

These scope checks belong to BF-009/017/023/027/036/037. They are not additional independently scored defects beyond the 37-item backlog. The custom done-status chart correction below belongs to BF-026 metric consistency.

## 7. Page and UI/UX assessment

The route tree and shared components cover the page families below. This records source review findings for the major routed surfaces. **No screen was rendered during this audit**; pixel hierarchy, actual contrast, touch behavior and theme parity remain a defined visual-validation task rather than invented observations.

| Surface | Assessment and practical improvement |
|---|---|
| Staff/client sign-in, invite, reset/set password | Separate staff and client entry points and server-derived identity are appropriate. Retain expiry/unavailable/retry feedback. Verify invite/password/SSO return journeys in isolated acceptance testing; do not claim live email/tenant setup is ready. |
| Global shells/account settings | Role-specific language and branded shells are useful. Four styling/navigation approaches and duplicated settings wrappers make consistency expensive. Reuse shared primitives while keeping genuinely different role content. |
| Admin Users/organisations/forms | Good bounded forms and role separation; first-page-only user lookup can misidentify a valid user as missing. Make organisation-wide contact consequences explicit. |
| Admin Access/roles/person/project controls | Fine-grained switches need effective-value explanation and fixed-rule locks. Group linked controls that map to the same Action; do not imply forty independent authorization rules. |
| Pre-project list/detail/configuration | Assigned PM/AM and versioned offer support commercial preparation. Show complete handover readiness before conversion: client, PM, AM, contact, accepted version and reviewed plan. |
| Offer form/upload/history/preview | Preserve manual review of extracted milestones; parser supports constrained document patterns, not arbitrary semantic extraction. New AM view reuse is good. Explain draft/sent/accepted versions and immutable history. |
| PM dashboard | Useful blocked/overdue summaries; next actions omit some role-critical acceptance/publication work. Four initial project cards and secondary detail query can conceal stale/incomplete context; use one trusted summary source. |
| Manager dashboard/project Overview | Prioritize intervention reason, responsible owner and direct decision. Preserve assessment ownership with lead PM. Avoid loading every project submodule just to open one page. |
| AM dashboard/projects/Overview | Good relationship-oriented starting point, but “Open my task” and “Review task list” point to project lists; next actions emphasize milestones instead of assessments. Use exact links and owner-aware queues. |
| Developer My Work/task creation | Focused scope is appropriate. Show blocked reason, due work and own assignment clearly; avoid unavailable delete/edit controls rather than waiting for 403. |
| Project lists/switchers | Real pagination and lifecycle state are essential. Keep search/filter state in URL where already supported; preserve only valid context when switching project. A detail page must not depend on presence in a first-page list. |
| Project Overview | Metrics/progress/next milestone are useful. The status chart hides done by English status name instead of category, so custom done names can be treated inconsistently; include this small correction with metric/status cleanup. Link blocker summaries to the filtered board. |
| Backlog/Board | Local pagination disguises truncation. Manager edit affordances contradict policy. Retain status dropdown as keyboard alternative to drag; validate column management separately from task edits. Search must cover the full server scope. |
| Task detail/comments/files | Queued version-aware saves and failure/keep-previous states are positive. Fix developer priority/schedule rights. Distinguish unsaved local edits from acknowledged server values and guard navigation after failed saves. |
| Milestones/roadmap/dialogs | Shared roadmap rendering reduces duplication; client visibility filtering is deliberate. Provide keyboard focus containment, meaningful overdue states and direct selected-milestone links. |
| Requirements/acceptance | PM flow includes internal review/client preview/publication. Client completion is absent. Make acceptance discoverable independently of CR discussion and preserve exact published-version context. |
| Change-request queues/detail | Shared workflow steps and client-facing assessed dates improve understanding. Clarify who acts now; retain internal-note separation; add stale assessment recall rather than telling users to contact someone who cannot repair it in the UI. |
| Reports/library/preview/share | Existing report reuse is good, but status publication and generated snapshots have different consequences. Show audience, source period, generated time and draft/shared status consistently. AM library lacks loading/error handling for its separately fetched generated reports. Include that with BF-012/020/021. |
| Client Home/projects/Overview | Approval list is a useful improvement; requirement link leads to a dead end. Active counts and completion filters use the wrong concept. Published/latest report cards must clearly distinguish publication date from current calculated progress. |
| Client contacts/staff stakeholders | Contact display is appropriately narrow. Keep internal influence/notes private. Use actual responsibility, avoid duplicate lead/stakeholder entries, and clearly label who handles delivery versus commercial questions. |
| Project Health/report/PDF | Strong shared calculations and reason-based verdicts. Explain difference from published RAG and task completion. Some attention/status subcomponents issue per-project calls; batch these if performance evidence warrants it. |
| Team capacity/workload | Good distinction between planned task allocation and unplanned work. Make inputs editable and unplanned items actionable. No calendar/leave engine is proposed without actual scheduling requirements. |
| Data Center documents/chat/upload queue | Good separate document/chat states, progress, retry/idempotency, removed-file markers and older-message paging. Add clear shared audience, draft protection and searchable history; do not assume same-role notification exclusion matches every organisation's teamwork. |
| Closed-project view/error pages | Error boundaries generally distinguish loading/failure/not found. Closeout claims exceed retained access and lifecycle enforcement. Replace misleading promises before adding more archive presentation. |

### Visual identity and accessibility priorities

Keep Borek logos, navy side navigation, restrained blue primary actions, Inter typography, established cards, status vocabulary and existing theme tokens. Standardize a small type/spacing scale, button sizes, table density, form label/error placement and modal dimensions. Several status components use different tone vocabularies (`track`, `risk`, `warning`, `danger`) for similar business states; define one semantic mapping with text/icon cues and keep client language consistent with staff.

Theme and responsive support already exists: Data Center uses container-based columns and narrow document cards, reports use horizontal table scrolling, PM/Admin have breakpoints and dark overrides. That is evidence of implementation intent, not evidence of zero clipping. Validate 390px phone, 768px tablet and 1440px desktop in EN/DE and both themes; cover long names/codes, empty/loading/error, 201+ tasks, open dialogs and keyboard-only input. Measure contrast after rendering. The confirmed modal focus gap is BF-028; broader contrast/mobile concerns are recommendations pending observation (BF-030).

Avoid duplicating visual forms per role. Prefer shared accessible Dialog, Field/error, status badge, page header, table/pager, retry/empty-state and upload-policy components. Reuse existing patterns incrementally; no dependency or design-system rewrite is needed.

## 8. Cross-role lifecycle and handovers

| Journey | Current owner and implemented flow | Gap / recommended next step |
|---|---|---|
| Client setup | Admin creates organisation/contacts and assigns AM; PM project invitation can create organisation-wide client contact | State access scope before invite/removal. Use actual sign-in states and ensure active AM exists before commercial delivery (BF-017). |
| Pre-project qualification | Manager assigns PM/AM; assigned PM edits content; AM reads | Add handover readiness, not duplicate qualification forms. Current source does not prove an active external Borek Pitch integration. |
| Offer preparation | Manager/assigned PM creates/uploads versions; reviewed extraction becomes conversion preview | Preserve reviewed plan and accepted version. Acceptance is recorded by staff in offer workflow; there is no client offer-signing portal. Do not advertise electronic signature. |
| Initiation | Assigned PM converts accepted offer in one transaction, creates project/default statuses/phases/milestones | PM lead is retained by the assigned-PM conversion restriction. Organisation AM is not carried over; team/contact setup remains separate (BF-006/017). |
| Planning | Lead PM manages milestones/phases/tasks; Manager may maintain some planning data | Sprint lifecycle lacks UI; complete task lists and register maintenance before expanding planning concepts (BF-010/022/023). |
| Requirement delivery | PM defines versions, reviews, previews and publishes; client response should reach owner/PM/AM | Client sees number/notification but cannot respond through routed UI. Add exact published-version response view (BF-005). |
| External CR | Client raises → assigned AM reviews/assesses → sends client → client approves/declines → milestone change/audit/notifications atomically | Strong authority boundary and stale-date check. Add unassigned-AM visibility and recall/reassess; do not let PM/Manager bypass client decision (BF-006/007/036). |
| Internal CR | Lead PM reviews/decides; Manager/AM oversight | Submit permission exists without clear internal submission UI. Explain internal wording; remove “client raises” copy from internal queues. |
| Implementation after approval | Decision can move a milestone and retain original date; tasks are tracked separately | Approved scope/effort does not automatically create delivery work. Add a reviewed “create/link implementation tasks” handover only if needed; do not silently turn assessment text into assignments. Include under BF-036. |
| Documents/conversation | Client, lead PM, assigned AM and Manager share project files/messages; task and CR threads remain contextual | Tell users which channel is client-shared. Do not copy all task/CR attachments into Data Center automatically; link relevant records to avoid duplicate files and privacy confusion. |
| Status/reporting | Generated snapshots support share/PDF; published StatusReport drives latest client update/RAG | Complete actual publication journey and reconcile labels/source dates. Private client AI drafts are separate from shared organisational reports (BF-020/035). |
| Health/escalation | Lead PM maintains status board and attention items; Manager/AM inspect health reasons and capacity | Attention text lacks named decision owner/due date. Present actionable queue with next responsible role/person (BF-036). |
| Completion/archive | Completed/cancelled statuses and soft archive exist; closed Overview describes retained history | Writable completed state and archive visibility contradict claims. Add deliberate closeout/reopen policy, final report reference and retention access matrix (BF-008/009). |

Source-inferred action counts expose where friction matters: a CR decision normally needs queue → request → action, which is reasonable when the request explains impact; requiring users to then search another project list is not. Client requirement response has no finite UI completion path at present. AcceptanceFlow requires review → preview → publish screen → publish action; preserve review safety, but allow a concise combined preview/publish step when checklist evidence need not be captured. These are navigation/state transitions traced from code, not timed usability measurements.

Useful automation is event-specific: carry commercial owner during conversion; update role action queues on state transitions; notify the next responsible person once; offer an explicit implementation-task handover after approval; recalculate status/counts from one source; surface missing AM/contact/estimate/dates before users encounter a blocked action. Avoid generic workflow builders, automatic AI decision-making or extra notification channels without demand.

## 9. Recent changes and requirement status

| Requested task | Implementation evidence | Integration assessment |
|---|---|---|
| Task 4 — Data Management Center | `data_center/access.py`, documents/messages/services/router/models; migrations 0049; shared frontend feature; dedicated tests | Substantial frontend/backend implementation. Correct external-project role scope, role-at-upload removal, rechecked downloads, document search/page, cursor message history, retry UUID, atomic messages/files, audit and notifications. Preserve these. Open BF-001/002/008/018/031/032/033; do not claim deployed migration or live permissions tested. |
| Task 6 — Change Request Approval | Client-only decision, assigned-AM assessment/send, waiting state, version/date guards, shared/internal conversation; migrations 0050/0051; ApprovalPanel/workflow steps; approval tests | Meaningful end-to-end implementation in source. Date is moved only after client approval, in the decision transaction; PM/Manager cannot step around client. Missing recall/reassess and AM handover/queue integration are material (BF-006/007/036). |
| Task 7a — AI Other Reports | `core/ai.py`, `ai_context.py`, `ai_writer.py`, report service/routes, staff/client fields, dedicated fake-provider tests | Implemented behind configuration, filtered context before provider call, draft text/provenance, explicit language, empty-period rejection, structural validation and no automatic mutation retry. Internal-context AI reports cannot be shared with client. Cross-worker cost control/free-text/privacy/accuracy limitations remain (BF-034/035). No paid call made. |
| Task 7b — AM Project Offer tab | `AmOfferPage.tsx`, `AmProjectLayout.tsx`, shared ProjectOfferPage and backend project_access | Implemented using shared view and project facts; view-only assigned AM, no developer/client access. Hidden on internal projects as intended. Broader permission/lifecycle bypass in shared offer backend is BF-004. |
| Other Final Changes tasks | Source explicitly says broader client report types/manual text/edit/share belong to Final Changes 5 and are not available yet | **Not complete in current source** for broader client report creation; exact Task 5 acceptance scope remains unknown without original document. Do not assign same meaning to older CR 5 Health PDF comments. |

Other code-labeled work is present: CR 1 Pre-Projects, CR 2 Offer, CR 3 import defaults, CR 4 common PDF styling, CR 5 Health report, CR 7 Manager PM-screen reuse and CR 8/9 shared progress/roadmap calculations. These are **implementation landmarks, not a verified Final Changes checklist**. BF-037 requests the original document be restored to versioned traceability. No completion percentages are invented.

## 10. Technical findings and practical limits

### Authorization, isolation and privacy

Prioritize BF-001–004. `can()` is a good foundation, but “one rule book” is not sufficient when callers load different facts or enforce only the requested child action. Project overrides are loaded conditionally; Manager special handling differs between modules; SQL list scopes bypass effective per-project denies. Derive shared visibility/writability facts once and reuse them for detail, lists, exports, notifications and offer files.

Client organisation-wide access is explicitly documented and should be preserved unless product policy changes. Named contacts or project-team membership must not be portrayed as client project restrictions. Cross-client changes are therefore sensitive ownership transitions, not routine editable metadata. The Data Center guard is a good start that needs to cover all previously published material.

Current frontend stores bearer credentials in sessionStorage or localStorage for “remember me,” and identity is fetched from the server rather than trusted from stored role data. This is an exposure tradeoff requiring normal XSS prevention and safe UI rendering, not evidence of an authentication bypass. No cookie/session migration is recommended by this audit without a separate requirement. Live CSP, identity tenant policy, secret rotation and backup access were not exercised.

### Data consistency and lifecycle

Composite foreign keys, optimistic versions and locked change decisions are strong. Do not replace these with frontend-only checks. Complete project closure policy, historical access, consistent file rollback and transactional publication/reassignment guards are needed. Existing schema migrations for new work were read but not executed. Migration/rollback/recovery verification belongs to an isolated release rehearsal after changes are selected.

Several unsupported responsibilities surface in reports because the backend exists while the input UI does not: sprint filters, register-based risk summaries, published status update readers and capacity schedules. This is functional incompleteness, not a reason to duplicate services or add another datastore.

### State, caching and performance

TanStack Query reuse, task version-aware cache updates and Data Center cancellation/polling provide useful infrastructure. The biggest source-visible performance issue is portfolio fan-out: six or eight calls per staff project, followed by periodic whole-portfolio refresh. At 100 projects that is roughly 601/801 requests for an initial complete staff portal load, before other page-specific calls; this is arithmetic from the mapper, **not a measured load test**. Manager refresh can repeat its subscribed portal work every ten seconds. Prefer existing batched dashboard/health/overview services and selected-project queries.

Pagination is an immediate correctness defect, not merely performance tuning. Board/list local pagination and report/user caps conceal data. Query keys generally include resource/filter context, but capabilities and local form state also need reliable project/user boundaries. Logout clears the query cache; avoid adding persistent private data caches as an audit shortcut.

### Errors and observability

Standardized backend errors/request IDs, explicit retries and nonretryable 4xx handling are positive. Eliminate catch-all silent empty fallbacks, display notification-feed failure, and make separate report queries show loading/error states. Known absence, lack of permission, temporary failure and genuinely empty data must remain distinct. Use structured error-code translations while keeping request IDs for support.

### Uploads, retention and deployment

Random storage keys, filename cleaning, streamed limits, extension allowlists and authenticated attachment downloads are useful. Extension-based filtering is not malware scanning; no malware scanner or compliance certification was verified. Keep downloads safe and agree scanning/retention requirements with the actual threat model before adding infrastructure.

Do not claim current Azure storage is ephemeral: deployment documentation explicitly describes an Azure Files share mounted at `/app/uploads`. The source-visible problem is inconsistent cleanup of failed database writes in older upload modules, plus unverified coordinated retention/restore behavior. Data Center's staged-file cleanup is a reusable local pattern (BF-033).

### AI reports

Client-visible context is filtered before delivery and the model has no tools; internal-context output is blocked from client sharing. Preserve these protections. Generation quotas/in-flight sets are process-local, and persisted-report deduplication happens **after** provider delivery, so multiple replicas may make duplicate paid calls. Coordinate before delivery (BF-034).

Data minimization excludes structured names/money/effort, but free text can contain them. Structural/reference validation cannot prove numeric accuracy or absence of invented narrative. User text and project data are treated as untrusted model data; this reduces risk but is not a guarantee against prompt-driven inaccuracies. Keep draft review and provenance, describe actual provider data scope and test with fake providers (BF-035).

### Maintainability and tests

Good modular services and shared report/roadmap components should stay. The priority is capability consistency, typed partial states, small shared UI primitives and requirement traceability. Avoid a frontend RBAC rule engine mirroring backend policy. Fix API checker dynamic-path false positives before treating it as a CI gate. Add focused interaction tests for selected fixes; frontend typecheck cannot detect missing acceptance routes, wrong links or visible forbidden actions. No broad regression campaign is recommended at this stage.

## 11. Missing functionality and consolidation by role

| Role | Add/complete for a real responsibility | Simplify/consolidate | Automation with clear value |
|---|---|---|---|
| Admin | Audit screen, reliable user detail, effective access explanation, working-schedule/configuration entry | Group linked controls; retire misleading empty bell; use one configuration index | Readiness flags for missing active AM/contact; audit links from changed access |
| Manager | Actionable decision queue, schedule inputs, permitted register/status operations | Read-only task actions, one project/health summary source | Owner-aware escalation and unplanned-work drill-down |
| PM | Client acceptance completion, status publication, registers/sprints where retained in scope, actual contact invitation lifecycle, closeout | Separate Scope & acceptance from CR discussion; use rich people endpoint; consistent closed state | Complete owner handover on conversion, reviewed post-approval task links, missing-data readiness |
| AM | Assessment-first queue, recall/reassess, commercial reporting actions agreed with product | Shared offer viewer, truthful Reports copy, direct links instead of task/project-list detours | Automatically retain assigned AM and next responsible role |
| Developer | Correct own-task editing, complete task lists, safe archive navigation | Server capabilities instead of trial-and-403; consistent task picker behavior | Preserve saved/failed edits and directly open relevant feedback |
| Client | Published requirement response, accurate lifecycle filters, exact approval links and agreed historical access | One actionable approval/acceptance list; clear report source and shared audience | Surface next approval once, retain unsent conversation drafts, notify on revised assessment |

Remove or consolidate **unsupported affordances**, not working domain services. Specifically: stop showing Manager task-write controls, role-forbidden archive links, status-report authoring promises on read-only pages and editable fixed-policy switches. Keep reservations as historical backend material if needed, but do not reintroduce them as a competing capacity source. Shared contextual discussions should stay contextual; a giant combined chat is not proposed.

Optional future enhancements are **deferred, not release requirements**: live push instead of polling only if measured load/latency justifies it; saved views only if observed users repeatedly rebuild filters; calendar/leave integration only if task-based capacity proves insufficient. No new AI agents, accounting system, workflow builder or architectural migration is recommended.

## 12. Prioritized backlog and quick wins

The [detailed backlog](improvement-backlog.md) provides every requested field for all 37 findings: ID, category, priority, roles, module, current behavior, problem, recommendation, value, frontend/backend requirements, code references, dependencies, relative complexity and acceptance criteria. Download [CSV](improvement-backlog.csv) or [JSON](improvement-backlog.json) for planning. References point to this working tree and line numbers will move after implementation.

| Order | Workstream | Findings | Expected outcome |
|---|---|---|---|
| 1 | Confidentiality and effective access | BF-001–004 | Client history cannot cross organisations; project denies work consistently; offer paths honor lifecycle. |
| 2 | Finish core business work | BF-005–010, BF-014, BF-017, BF-020 | Clients can accept, AMs retain ownership/reassess, closeout is truthful and delivery work is complete. |
| 3 | Trustworthy data/navigation | BF-011–013, BF-015/016, BF-018/019, BF-026/027/036 | Complete lists, honest availability, correct edits and owner-specific next actions. |
| 4 | Expose justified existing services | BF-021–025 | Commercial work, registers, sprints, audit and schedules become usable under agreed responsibilities. |
| 5 | Consistency and operational resilience | BF-028–035, BF-037 | Accessible/localized UI, stable uploads, controlled AI spending and reviewable requirements. |

Quick wins with high practical value, each requiring targeted verification rather than a broad regression run:

1. BF-015/016: fix developer priority diff and creator-versus-reporter permission mismatch. Small, directly visible improvements.
2. BF-014: hide prohibited Manager task operations while preserving permitted column/comment/file actions.
3. BF-018: handle generated-report notification destinations explicitly; use correct selected entity for existing routes.
4. BF-026: use lifecycle status for project filters and Active counts, retaining progress as a different metric.
5. BF-029: fill the 41 identified literal-key gaps and translate the most common structured error codes.
6. BF-009/021: correct misleading final-report/retained-access and create/share copy while deeper lifecycle work is planned.
7. BF-037: correct stale README facts and checker false positive; create requirement trace table when original document is available.

BF-001 is urgent but is **not estimated as a quick fix**: it touches publication/transfer transactions and every client-visible data family. Do not ship a narrow Data Center-only patch as a complete isolation solution.

## 13. Proposed navigation and dashboards

Retain role-specific homes but standardize the project header, section names and resource capabilities. Put global oversight in side navigation and project execution in project tabs; avoid hidden routes with misleading links. On narrow screens use a discoverable section selector/scrolling tab treatment rather than shrinking all labels.

| Role | Proposed primary navigation | First dashboard content |
|---|---|---|
| Admin | Users; Organisations; Access; Audit; Configuration | Administrative health only: pending/expired invites, missing AM assignments, recent access changes, configuration issues. No project delivery metrics. |
| Manager | Overview; Projects; Project Health; Decisions; Team; Pre-Projects | Intervention reason, decision owner/due date, client waiting items, staffing/unplanned work. Distinguish action from oversight. |
| PM | Delivery priorities; Projects; Pre-Projects; Project Health | Blockers/overdue work, acceptance follow-up, upcoming commitments, unpublished/stale status and owner readiness. |
| AM | Client portfolio; Assessments; Projects; Pre-Projects; Project Health | Requests needing assessment, stale assessments, waiting-on-client approvals, missing owner/contact, client relationship issues. |
| Developer | My Work; My Projects | Assigned work, blockers, due commitments and recent relevant replies; one-click task open/status. |
| Client | Home; Projects; My decisions | Published requirements/CRs awaiting response with exact version, due/age and team contact; recent shared updates. |

Project navigation proposal:

- **PM lead:** Overview; Work (Backlog/Board/Sprints); Scope & acceptance (Requirements/Changes); Plan (Phases/Milestones/Roadmap); Reports; Collaboration (Data Center for external projects); People; Settings. Keep registers discoverable under Overview/Plan or a single Risks & decisions section after user review.
- **Developer:** Overview; Work; Team. Scope/acceptance context only if explicitly permitted and useful; no commercial/internal-change workspace.
- **AM:** Overview; Change assessments; Reports; Data Center; Offer; Stakeholders, with commercial view only for assigned clients where agreed.
- **Manager:** Overview; Work read-only; Reports; Risks & decisions; Data Center; Offer; Stakeholders, with global Decisions/Team for oversight.
- **Client:** Overview; Plan; Requirements & approvals; Reports; Documents & conversation; Contacts. Grouping requirements and changes must preserve their distinct meaning and version/decision evidence.

These are proposals to reduce tab density and clarify ownership, not instructions to rename all URLs. Preserve existing deep links with redirects, keep useful URL filters and avoid extra menu depth for daily actions.

Every role's queue should show **what happened, who acts next, the age/due date, why it matters and the exact action**. A count without a route to the relevant record is incomplete UX. Do not call oversight work “my task” when the actor cannot edit it.

## 14. Implementation roadmap and release gates

Complexity is relative: S is localized; M coordinates several components/services; L crosses authorization/data policy. No calendar promise is made without owner capacity and acceptance-policy decisions. Implementation is **not started**.

| Phase | Manageable delivery slices | Dependencies and exit evidence |
|---|---|---|
| A — Contain confidentiality and access inconsistency | A1 cross-client history guard; A2 shared visibility/override resolution; A3 offer permission/lifecycle alignment | Agree immutable-client/transfer policy. Isolated tests cover each client-visible data family, concurrent publish/transfer, Manager nonmembership and offer versions. Critical BF-001 addressed before normal release. |
| B — Complete client-to-delivery decisions | B1 client requirement response; B2 carry AM handover; B3 recall/reassess; B4 effective capability contract and wrong Manager/developer controls | Phase A semantics stable. Focused role journeys prove client response, stale decision rejection, AM ownership and no forbidden actions. No paid AI calls needed. |
| C — Make work/data complete and reliable | C1 task pagination; C2 project/user/report pagination and direct lookup; C3 typed partial states/summary queries; C4 direct notification links/inbox | Capability contract reused. Fixtures exceed page limits. No false empty metrics; selected project loads independently; APIs remain scoped. |
| D — Finish existing operational responsibilities | D1 status publication/report relationship; D2 rich People & access; D3 registers; D4 sprint planning/commercial actions only where original scope supports them; D5 audit/schedule input screens | Restore Final Changes requirements and confirm role responsibility choices. Each slice has one end-to-end acceptance journey and reuses existing domain services. |
| E — Closeout and consistency | E1 completed/reopen/archive retention; E2 accessible modal/keyboard behavior; E3 EN/DE/light/dark/responsive pass; E4 upload policy/rollback and AI shared quotas/data notices | Closeout policy agreed; representative visual checks performed locally. Fake-provider cross-worker tests and isolated upload/restore tests. No broad rewrite or new service unless evidence requires it. |

Some work crosses phases: capability contract BF-027 begins with access fixes and is applied incrementally; closeout BF-008 requires early policy resolution even if archive presentation follows later. Quota work BF-034 should precede expanding paid AI use across replicas, regardless of visual-polish scheduling.

Suggested acceptance measures to collect after implementation, without inventing baseline results: fraction of permission-denied actions exposed by UI, percentage of waiting approvals reachable directly, successful client acceptance completion, records reachable beyond first page, section errors correctly surfaced, request count to open selected project, time spent locating responsible next actor, and keyboard completion of critical dialogs.

The next review should select the confidentiality/access and core-workflow slices first, resolve client-transfer and closeout policy, and restore the original Final Changes acceptance document. Keep all currently working isolation, concurrency, shared report/roadmap and Data Center behaviors as explicit regression expectations. This audit changes no application functionality.

## Deliverable index

- [Detailed backlog with code links](improvement-backlog.md)
- [Planning CSV](improvement-backlog.csv) and [JSON](improvement-backlog.json)
- [Computed server permission matrix](permission-matrix.csv)
- [Current API inventory](api-inventory.csv)
- [Source/module/component inventory](source-inventory.md)
- [German translation-key gaps](localization-gaps.csv)
- [Reviewed-source hashes](reviewed-source-hashes.csv) identify the exact referenced working-tree contents independently of the Git commit.
