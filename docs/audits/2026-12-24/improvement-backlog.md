# Borek Flow improvement backlog
Audit of local working tree, 24 December 2026. No implementation changes. See [platform audit](platform-audit.md) for scope and matrices.
Complexity S = localized, M = coordinated components/services, L = cross-cutting policy/data work. Relative estimates, not commitments. Critical = credible confidentiality/data-integrity exposure; High = core workflow blocked or essential data misleading; Medium = material friction/reliability. No Low or optional enhancement is required for the proposed roadmap.

## BF-001 — Client reassignment

**Critical · Confirmed defect · Complexity L**

Roles: Client, PM, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Client-change guards check Data Center content and waiting approvals; portal uses current organisation.

**Problem:** Other client-visible history does not itself block a transfer and can become readable by the new organisation.

**Recommendation:** Refuse reassignment after any client-visible publication, or implement an explicit reviewed transfer preserving historical audiences.

**User/business value:** Prevents cross-client disclosure.

**Frontend:** Explain locked client and affected content.

**Backend:** Transactional guard across published reports, shared reports, plans, requirements and CR history; protect concurrent publication.

**Dependencies:** None

**Acceptance criteria:** With each client-visible content type present separately, changing client cannot reveal the previous client history; concurrent publication cannot bypass guard.

**Code:** [backend/app/projects/service.py:479](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/service.py:479>), [backend/app/projects/service.py:518](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/service.py:518>), [backend/app/client/service.py:87](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/client/service.py:87>), [backend/app/project_reports/service.py:627](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/service.py:627>).

## BF-002 — Parent project permission

**High · Confirmed defect · Complexity L**

Roles: Admin, all staff. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** authorize and task helpers check individual actions; list scope uses membership.

**Problem:** view_project=false does not deny task:view or remove list summaries. Pure can probe returned False/True for these actions.

**Recommendation:** Make project visibility a prerequisite across children, exports, aggregate scopes and notifications.

**User/business value:** Reliable access revocation.

**Frontend:** Remove inaccessible entries and actions.

**Backend:** Central parent check plus SQL scope filtering; retain explicit fixed exceptions.

**Dependencies:** None

**Acceptance criteria:** After project-view denial every child endpoint/export refuses access and all relevant summaries and notifications omit project data.

**Code:** [backend/app/projects/service.py:141](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/service.py:141>), [backend/app/projects/service.py:260](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/service.py:260>), [backend/app/tasks/router.py:58](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/tasks/router.py:58>), [backend/app/auth/permissions.py:375](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/auth/permissions.py:375>).

## BF-003 — Manager overrides

**High · Confirmed defect · Complexity M**

Roles: Admin, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Admin can save controls for a Manager; project_access loads overrides only for members/assigned AMs.

**Problem:** Nonmember Manager overrides are omitted by common authorization. Data Center adds a separate special deny check.

**Recommendation:** Load all supported subject overrides centrally and identify fixed controls.

**User/business value:** Trustworthy access administration.

**Frontend:** Show effective value and policy source; lock immutable rules.

**Backend:** Resolve Manager overrides without requiring membership; preserve fixed task restrictions.

**Dependencies:** BF-002

**Acceptance criteria:** A saved Manager deny works without membership; fixed-denied task actions cannot appear editable or become granted.

**Code:** [backend/app/projects/membership.py:128](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/membership.py:128>), [backend/app/access_policy/service.py:277](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/access_policy/service.py:277>), [backend/app/data_center/access.py:50](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/data_center/access.py:50>).

## BF-004 — Delivery offers

**High · Confirmed defect · Complexity M**

Roles: PM, Manager, AM, Admin. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Offer helpers use Pre-Projects role rules and lead/AM facts; upload omits normal lifecycle guard.

**Problem:** Project-specific visibility deny is not checked and archived/cancelled offer uploads can bypass the standard write rule.

**Recommendation:** Use shared project visibility and writable checks in every offer/version path.

**User/business value:** Protects offers and closed records.

**Frontend:** Render server can_upload and denial reason.

**Backend:** Check project:view and ensure_writable before storage/version creation.

**Dependencies:** BF-002, BF-008

**Acceptance criteria:** Denied project view blocks offer/version downloads; archived and cancelled uploads save no file/version.

**Code:** [backend/app/preprojects/project_access.py:37](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/preprojects/project_access.py:37>), [backend/app/preprojects/project_access.py:48](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/preprojects/project_access.py:48>), [backend/app/preprojects/service.py:750](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/preprojects/service.py:750>).

## BF-005 — Client acceptance

**High · Missing functionality · Complexity M**

Roles: Client, PM, Developer owner. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Requirement response hooks and backend exist; dashboard points requirement work to overview.

**Problem:** No routed client component consumes the hooks or presents a response form.

**Recommendation:** Build published requirement list/detail and versioned accept/request-changes/reject journey.

**User/business value:** Unblocks acceptance and delivery evidence.

**Frontend:** Wire existing hooks, criteria, version history, direct links and stale/error/success states.

**Backend:** Reuse existing published-version filtering and respond concurrency protection.

**Dependencies:** BF-018, BF-027

**Acceptance criteria:** Client follows dashboard/notification to exact published version and submits all decisions; stale versions fail; drafts stay private.

**Code:** [frontend/src/features/requirements/requirementsApi.ts:170](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/requirements/requirementsApi.ts:170>), [frontend/src/features/client/ClientHomePage.tsx:97](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/ClientHomePage.tsx:97>), [frontend/src/app/router.tsx:103](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/app/router.tsx:103>), [backend/app/requirements/service.py:561](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/requirements/service.py:561>).

## BF-006 — Offer handover

**High · Confirmed defect · Complexity M**

Roles: AM, PM, Admin. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Assigned PM alone converts accepted offer; project/plan/offer links are atomic.

**Problem:** Pre-project AM is not copied to OrganisationAccountManager. A new client has no delivery AM, blocking assessment and AM access.

**Recommendation:** Preview and carry agreed AM assignment into conversion without silently replacing existing client assignments.

**User/business value:** Prevents lost commercial ownership.

**Frontend:** Show PM, AM, organisation and missing contact in conversion preview.

**Backend:** Validate AM and transactionally create agreed organisation assignment; notify owners.

**Dependencies:** None

**Acceptance criteria:** Converting a new client with assigned AM preserves AM delivery/offer/Data Center/assessment access; existing client assignments are handled explicitly.

**Code:** [backend/app/preprojects/access.py:74](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/preprojects/access.py:74>), [backend/app/preprojects/service.py:896](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/preprojects/service.py:896>), [backend/app/organisations/service.py:225](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/organisations/service.py:225>), [backend/app/projects/membership.py:55](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/membership.py:55>).

## BF-007 — Assessment recovery

**High · Missing functionality · Complexity M**

Roles: Client, AM, PM. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Approval rejects MILESTONE_CHANGED; waiting CR cannot be edited or restarted.

**Problem:** Contact-your-AM error offers no in-app recall/reassessment path; decline-and-recreate splits history.

**Recommendation:** Add versioned recall/reassess/resend preserving old assessment history.

**User/business value:** Avoids stalled approvals.

**Frontend:** AM recovery action and client superseded-assessment feedback.

**Backend:** Locked waiting-to-review transition, reason, revision history and notifications.

**Dependencies:** None

**Acceptance criteria:** After milestone changes AM can recall/reassess/resend same CR; previous approval becomes invalid; only latest approval moves date.

**Code:** [backend/app/change_requests/service.py:413](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/change_requests/service.py:413>), [backend/app/change_requests/service.py:470](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/change_requests/service.py:470>), [backend/app/change_requests/service.py:604](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/change_requests/service.py:604>).

## BF-008 — Completed lifecycle

**High · Confirmed defect · Complexity M**

Roles: All delivery roles. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** ClosedProject calls completed history read-only; ensure_writable refuses only archive/cancelled.

**Problem:** Completed projects remain mutable through normally writable endpoints; pure guard probe confirmed this.

**Recommendation:** Agree completed policy and enforce centrally with explicit authorized reopen.

**User/business value:** Stable final records.

**Frontend:** Disable writes consistently and explain reopen.

**Backend:** Apply common completed-state policy to all modules; audit reopen.

**Dependencies:** None

**Acceptance criteria:** Tasks, plan, reports, requirements, files, messages and offers follow same completed-state policy; authorized reopening is explicit.

**Code:** [frontend/src/features/projects/ProjectLayout.tsx:21](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/ProjectLayout.tsx:21>), [backend/app/projects/service.py:122](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/service.py:122>), [backend/app/data_center/access.py:42](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/data_center/access.py:42>).

## BF-009 — Archive and closeout

**High · Confirmed defect · Complexity M**

Roles: Client, AM, PM, Developer. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Closed view promises retained history and links final Reports; archive hides client/AM/most developer access.

**Problem:** Copy overstates retained access; developer final-report link is PM-gated; no archive discovery; button opens library instead of identified final report.

**Recommendation:** Define role retention/access matrix and truthful closeout navigation.

**User/business value:** Accessible handover evidence.

**Frontend:** Role-safe links, archive filter and identified final report/empty state.

**Backend:** Implement approved historical read scopes and final-report reference.

**Dependencies:** BF-008, BF-027

**Acceptance criteria:** Every promised historical record is discoverable for authorized role; developer sees no forbidden report action; final report opens actual artifact.

**Code:** [frontend/src/features/projects/ProjectLayout.tsx:21](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/ProjectLayout.tsx:21>), [backend/app/projects/membership.py:149](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/membership.py:149>), [backend/app/client/service.py:87](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/client/service.py:87>), [frontend/src/features/projects/projectsApi.ts:20](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/projectsApi.ts:20>).

## BF-010 — Board/backlog pagination

**High · Confirmed defect · Complexity M**

Roles: PM, Developer, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** useProjectTasks requests one 200-row page; backlog paginates local arrays and board renders them.

**Problem:** Tasks beyond server page one disappear while local totals look complete.

**Recommendation:** Server pagination for table and explicit incremental/full-scope board loading.

**User/business value:** Prevents invisible work.

**Frontend:** Use server totals and page/filter state; disclose loaded counts.

**Backend:** Reuse task pagination/board endpoint; add per-column cursor only if necessary.

**Dependencies:** None

**Acceptance criteria:** At 201+ mixed tasks every task is reachable; totals match API scope; filtering and movement preserve completeness.

**Code:** [frontend/src/features/tasks/tasksApi.ts:100](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/tasks/tasksApi.ts:100>), [frontend/src/features/projects/ProjectViews.tsx:115](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/ProjectViews.tsx:115>), [frontend/src/features/projects/ProjectBoardPage.tsx:70](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/ProjectBoardPage.tsx:70>).

## BF-011 — Library pagination

**High · Confirmed defect · Complexity M**

Roles: Admin, PM, AM, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Projects stop at 200, admin users at 100, staff reports at 100; access detail searches loaded users.

**Problem:** Later records disappear or produce false Not found; portal layout only finds projects in first list page.

**Recommendation:** Server-backed lists and direct detail queries.

**User/business value:** Supports growth and reliable direct links.

**Frontend:** Pagers/search and direct ID detail fetch; use server total.

**Backend:** Reuse existing detail/pagination contracts.

**Dependencies:** None

**Acceptance criteria:** Project 201, user 101 and report 101 are reachable and directly linkable; totals and searches cover complete scope.

**Code:** [frontend/src/features/projects/projectsApi.ts:20](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/projectsApi.ts:20>), [frontend/src/features/admin/adminApi.ts:73](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/admin/adminApi.ts:73>), [frontend/src/features/admin/AdminAccessPages.tsx:323](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/admin/AdminAccessPages.tsx:323>), [frontend/src/features/client/staffPortalMapper.ts:218](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/staffPortalMapper.ts:218>), [frontend/src/features/reports/reportsStaffApi.ts:94](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/reports/reportsStaffApi.ts:94>).

## BF-012 — Silent partial failures

**High · Confirmed defect · Complexity M**

Roles: AM, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** softly catches all errors and returns empty arrays/null metrics.

**Problem:** Outages/403 are indistinguishable from no work, no people or no approvals; false zero attention is possible.

**Recommendation:** Typed unavailable/forbidden/empty section states and last-known timestamps.

**User/business value:** Prevents decisions based on false empty data.

**Frontend:** Section errors/retry and stale labels; unknown counts never read zero.

**Backend:** Preserve structured errors; no new architecture needed.

**Dependencies:** None

**Acceptance criteria:** 403, 500 and network failures yield distinct section states; healthy sections work; unavailable counts are never zero.

**Code:** [frontend/src/features/client/staffPortalMapper.ts:110](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/staffPortalMapper.ts:110>).

## BF-013 — Portal fan-out

**High · Technical improvement · Complexity M**

Roles: Client, AM, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Staff launches six subrequests per Manager project/eight per AM project; client loads all details. Manager portal polls at ten seconds while subscribed.

**Problem:** Request load grows with portfolio; unrelated projects delay selected page; one client detail failure rejects Promise.all.

**Recommendation:** Use existing aggregates for summaries and fetch selected detail on demand.

**User/business value:** Faster pages and lower API/DB load.

**Frontend:** Split summary/detail queries; cancellation and view-aware polling.

**Backend:** Reuse manager/portfolio aggregate services, batch missing fields.

**Dependencies:** BF-011, BF-012

**Acceptance criteria:** Selected project does not fetch unrelated details; summary request count stays bounded as portfolio grows; one failed project cannot blank portal.

**Code:** [frontend/src/features/client/staffPortalMapper.ts:120](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/staffPortalMapper.ts:120>), [frontend/src/features/client/portalMapper.ts:138](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/portalMapper.ts:138>), [frontend/src/features/client/clientPortalApi.ts:57](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/clientPortalApi.ts:57>).

## BF-014 — Read-only task actions

**High · Confirmed defect · Complexity S**

Roles: Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** usesPmScreens includes Manager; board permits task drag/priority/assignee and backlog create/import/delete/move. Backend pauses those actions.

**Problem:** UI invites deterministic 403 failures; detail screen already uses a different rule.

**Recommendation:** Separate component reuse from action capabilities.

**User/business value:** Avoids failed work and responsibility confusion.

**Frontend:** Capability-driven board/backlog controls; retain permitted comments/files/columns.

**Backend:** Keep fixed paused policy and expose effective capabilities.

**Dependencies:** BF-027

**Acceptance criteria:** Manager cannot initiate denied task writes anywhere; allowed comments/files/status-column management remain available.

**Code:** [frontend/src/features/auth/roles.ts:7](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/auth/roles.ts:7>), [frontend/src/features/projects/ProjectBoardPage.tsx:61](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/ProjectBoardPage.tsx:61>), [frontend/src/features/projects/ProjectViews.tsx:229](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/ProjectViews.tsx:229>), [backend/app/auth/permissions.py:260](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/auth/permissions.py:260>).

## BF-015 — Task priority save

**Medium · Confirmed defect · Complexity S**

Roles: Developer. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Assigned developer sees priority editor; task detail diff omits priority for every non-PM.

**Problem:** Visible change is staged but never sent, unlike board priority editing.

**Recommendation:** Include permitted priority field in diff and use shared task capability.

**User/business value:** Restores daily edit and saved-state trust.

**Frontend:** Correct whitelist and acknowledge only persisted edits.

**Backend:** Reuse TASK_EDIT_PRIORITY/version rules.

**Dependencies:** BF-027

**Acceptance criteria:** Assigned developer priority persists on reload; another developer remains denied; save state reflects acknowledgement.

**Code:** [frontend/src/features/tasks/TaskDetailPage.tsx:167](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/tasks/TaskDetailPage.tsx:167>), [frontend/src/features/tasks/TaskDetailPage.tsx:258](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/tasks/TaskDetailPage.tsx:258>), [frontend/src/features/tasks/TaskDetailPage.tsx:638](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/tasks/TaskDetailPage.tsx:638>), [backend/app/auth/permissions.py:468](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/auth/permissions.py:468>).

## BF-016 — Creator/reporter schedule rights

**Medium · Confirmed defect · Complexity S**

Roles: Developer, PM. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** UI tests reporter ID for date editing; backend uses immutable creator ID; reporter is independently changeable.

**Problem:** Reporter change incorrectly exposes or removes date controls.

**Recommendation:** Use server can_edit_schedule and distinguish creator/reporter.

**User/business value:** Predictable rights and fewer avoidable 403s.

**Frontend:** Use schedule capability, not reporter identity.

**Backend:** Expose capability/creator identity; preserve creator-and-assignee rule.

**Dependencies:** BF-027

**Acceptance criteria:** Reporter changes never change scheduling rights; all creator/assignee combinations match backend.

**Code:** [frontend/src/features/tasks/TaskDetailPage.tsx:165](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/tasks/TaskDetailPage.tsx:165>), [backend/app/auth/permissions.py:474](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/auth/permissions.py:474>), [backend/app/tasks/models.py:138](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/tasks/models.py:138>).

## BF-017 — People and access accuracy

**High · Confirmed defect · Complexity M**

Roles: PM, Manager, Client contacts. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** PM page uses member list, identifies current viewer PM and labels rows Active; richer people API includes AMs/contacts/invite status.

**Problem:** Ownership/account states are inaccurate and client invitation lifecycle is unavailable. Client removal through project service deactivates account organisation-wide.

**Recommendation:** Use ProjectPeopleOut and distinguish team membership from organisation client access.

**User/business value:** Accurate ownership and safer onboarding.

**Frontend:** Show actual roles/status; invite/resend/revoke and explicit cross-project deactivation consequences.

**Backend:** Reuse people/invitations can flags and lifecycle validation.

**Dependencies:** BF-027

**Acceptance criteria:** Team, AMs and contacts show real status; nonlead never appears lead; client deactivation explains all organisation projects are affected.

**Code:** [frontend/src/features/projects/ProjectSettingsPages.tsx:218](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/ProjectSettingsPages.tsx:218>), [backend/app/projects/people.py:65](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/people.py:65>), [backend/app/projects/invitations.py:1](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/invitations.py:1>).

## BF-018 — Notification routes

**Medium · Confirmed defect · Complexity S**

Roles: Client, PM, AM, Manager, Developer. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** target handles status_report but not project_report; requirement links overview; attention item falls through.

**Problem:** Alert loses entity context and requires another search; generated report does not open from its notification.

**Recommendation:** One exhaustive entity-to-role destination mapping with selection anchors.

**User/business value:** Fewer steps from notification to work.

**Frontend:** Handle generated reports, requirements, attention and Data Center message/file selection.

**Backend:** Retain stable entity/project IDs and add destination metadata only if needed.

**Dependencies:** BF-005

**Acceptance criteria:** Every emitted type selects an authorized entity; generated report opens directly; requirement link opens response view.

**Code:** [frontend/src/features/client/notificationsApi.ts:138](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/notificationsApi.ts:138>), [backend/app/project_reports/service.py:415](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/service.py:415>), [frontend/src/features/developer/devNotifications.ts:1](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/developer/devNotifications.ts:1>).

## BF-019 — Notification inbox

**Medium · Missing functionality · Complexity S**

Roles: All notification recipients. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Bell requests latest ten; no history/load-more/unread filter/error display; backend supports cursor/filter.

**Problem:** Older unread work is counted but not reachable in feed; outage looks empty.

**Recommendation:** Simple paginated notification inbox.

**User/business value:** Reliable follow-through.

**Frontend:** View all, unread filter, cursor loading and mark-read error feedback.

**Backend:** Reuse current cursor/read endpoints.

**Dependencies:** BF-018

**Acceptance criteria:** More than ten unread notifications are reachable; failures are shown and never presented as all caught up.

**Code:** [frontend/src/features/client/Notifications.tsx:21](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/Notifications.tsx:21>), [frontend/src/features/client/notificationsApi.ts:181](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/notificationsApi.ts:181>), [backend/app/notifications/service.py:266](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/notifications/service.py:266>).

## BF-020 — Status publication

**High · Missing functionality · Complexity M**

Roles: PM, AM, Manager, Client. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Portal RAG/latest update reads published StatusReport; Reports UI writes ProjectReport snapshots.

**Problem:** No status-update authoring/publish consumer found. Sharing generated status snapshot does not update portal status source.

**Recommendation:** One explicit status-update publication journey linked coherently to snapshot reporting.

**User/business value:** Keeps client status current without duplicate reporting.

**Frontend:** Write status update, preview/publish and clear snapshot relationship.

**Backend:** Reuse StatusReport lifecycle; agree whether snapshot can publish or stays separate.

**Dependencies:** BF-027

**Acceptance criteria:** PM publishes through UI; client update, RAG and library agree on source/date; snapshot sharing cannot imply status publication silently.

**Code:** [backend/app/reporting/router.py:1](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/reporting/router.py:1>), [frontend/src/features/reports/ProjectReportsPages.tsx:83](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/reports/ProjectReportsPages.tsx:83>), [frontend/src/features/client/staffPortalMapper.ts:122](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/staffPortalMapper.ts:122>), [backend/app/client/service.py:120](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/client/service.py:120>).

## BF-021 — Commercial workspace

**Medium · Missing functionality · Complexity M**

Roles: AM, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** AM backend allows report management and finance; AM Reports is shared-report reading; finance has no frontend consumer.

**Problem:** Commercial responsibilities lack actionable screens.

**Recommendation:** Expose agreed report/commercial actions or narrow product responsibilities; avoid full accounting expansion.

**User/business value:** Reduces spreadsheet handoffs.

**Frontend:** Scoped report actions and compact budget/payment/spend view; internal-project read-only behavior.

**Backend:** Reuse finance/report services and AM client assignment.

**Dependencies:** BF-020, BF-027

**Acceptance criteria:** Assigned AM completes approved commercial work through UI; unassigned/internal scope stays protected; finance totals match service.

**Code:** [backend/app/finance/router.py:1](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/finance/router.py:1>), [backend/app/auth/permissions.py:205](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/auth/permissions.py:205>), [frontend/src/features/accountManager/AmReportsPage.tsx:30](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/accountManager/AmReportsPage.tsx:30>).

## BF-022 — Risks/issues/decisions

**High · Missing functionality · Complexity M**

Roles: PM, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Register CRUD and report readers exist; no frontend register editor/route found.

**Problem:** Project Health can summarize records users cannot maintain in app.

**Recommendation:** Compact project register with type tabs, owner and due date.

**User/business value:** Maintained risk reporting and accountable decisions.

**Frontend:** Shared table/form patterns and report-to-record links.

**Backend:** Reuse register rules/versioning and client exclusion.

**Dependencies:** BF-027

**Acceptance criteria:** Lead PM creates/updates/resolves each register type; reports reflect updates; clients never receive internal register details.

**Code:** [backend/app/registers/router.py:1](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/registers/router.py:1>), [backend/app/portfolio_health/report.py:62](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/portfolio_health/report.py:62>), [frontend/src/app/router.tsx:80](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/app/router.tsx:80>).

## BF-023 — Sprint planning

**Medium · Missing functionality · Complexity M**

Roles: PM, Developer, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Sprint lifecycle APIs exist; reports offer sprint filter; no planning mutation consumer.

**Problem:** Teams cannot plan/start/complete documented sprints in UI.

**Recommendation:** Integrate planning into Backlog if supported; otherwise remove unsupported promises/filter emphasis.

**User/business value:** Makes existing planning usable.

**Frontend:** Sprint groups, task selection and completion/spillover summary.

**Backend:** Reuse single-active sprint and completion rules.

**Dependencies:** BF-010, BF-027

**Acceptance criteria:** PM plans/starts/completes sprint with spillover; Developer sees active scope; Manager task-write restriction stays effective.

**Code:** [backend/app/sprints/router.py:1](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/sprints/router.py:1>), [frontend/src/features/reports/reportsStaffApi.ts:101](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/reports/reportsStaffApi.ts:101>), [frontend/src/app/router.tsx:80](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/app/router.tsx:80>).

## BF-024 — Audit/configuration

**High · Missing functionality · Complexity M**

Roles: Admin. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Audit endpoint exists with no console consumer; admin nav has Users/Access/Pre-Projects; picklists live under Pre-Projects.

**Problem:** Admin cannot inspect audit through UI and configuration is hard to discover.

**Recommendation:** Read-only Audit log plus discoverable Configuration using existing components.

**User/business value:** Support and accountability.

**Frontend:** Actor/entity/action/date filters with pagination; move/link relevant picklists.

**Backend:** Reuse immutable audit API and protected picklists; no blanket project access.

**Dependencies:** None

**Acceptance criteria:** Admin finds access changes in audit console; pagination/filtering work; nonadmin denied; workflow picklists stay protected.

**Code:** [backend/app/audit/router.py:1](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/audit/router.py:1>), [frontend/src/features/admin/AdminLayout.tsx:11](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/admin/AdminLayout.tsx:11>), [frontend/src/features/preProjects/PreProjectsPages.tsx:265](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/preProjects/PreProjectsPages.tsx:265>).

## BF-025 — Working schedules

**Medium · Missing functionality · Complexity M**

Roles: Manager, Admin. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Capacity uses workspace/personal schedules; APIs exist; Manager Team is read-only and no editor was found.

**Problem:** Working-day/hour changes require manual API action, undermining staffing assumptions.

**Recommendation:** Expose schedules and unplanned-task links; keep legacy reservations out of primary UI because they no longer count.

**User/business value:** Trustworthy staffing data.

**Frontend:** Schedule editor, formula explanation and unplanned-task drill-down.

**Backend:** Reuse schedule validation and task-based capacity.

**Dependencies:** BF-010, BF-027

**Acceptance criteria:** Authorized schedule changes recalculate capacity; unplanned work is reachable; legacy reservations cannot alter task-derived totals.

**Code:** [backend/app/capacity/service.py:140](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/capacity/service.py:140>), [backend/app/capacity/service.py:174](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/capacity/service.py:174>), [frontend/src/features/manager/ManagerTeamPage.tsx:37](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/manager/ManagerTeamPage.tsx:37>).

## BF-026 — Lifecycle counts/filters

**Medium · Confirmed defect · Complexity S**

Roles: Client, Manager. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Client Home uses projects.length for Active; list infers completed from progress>=100; client mapper omits lifecycle status.

**Problem:** Completed at 80% appears active; active at 100% appears completed; cancelled/planned can inflate Active.

**Recommendation:** Carry project.status and use it for lifecycle filters/counts.

**User/business value:** Trustworthy lists and consistent language.

**Frontend:** Separate lifecycle badge from delivery progress.

**Backend:** Expose/use existing portal status contract; avoid local status inference.

**Dependencies:** BF-008

**Acceptance criteria:** Completed at 80% remains completed; active at 100% remains active; Active total excludes other lifecycle states.

**Code:** [frontend/src/features/client/ClientProjectsPage.tsx:26](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/ClientProjectsPage.tsx:26>), [frontend/src/features/client/ClientHomePage.tsx:52](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/ClientHomePage.tsx:52>), [frontend/src/features/client/portalMapper.ts:23](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/portalMapper.ts:23>), [backend/app/client/service.py:87](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/client/service.py:87>).

## BF-027 — Effective capabilities

**High · UX improvement · Complexity M**

Roles: All staff, Admin. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Routes/actions often test global role while backend considers membership, overrides and fixed rules.

**Problem:** PM nonleads get edit affordances; delegated rights may be role-gated; disabled features remain in tabs.

**Recommendation:** Small server capability objects reused by navigation/actions, keeping backend authoritative.

**User/business value:** One understandable permission experience.

**Frontend:** Drive actions/tabs from effective resource capabilities with readable reasons.

**Backend:** Serialize can() results using current project/task facts; no second frontend rule engine.

**Dependencies:** BF-002, BF-003

**Acceptance criteria:** PM lead/member, developer own/other, Manager and assigned AM actions agree with backend including overrides.

**Code:** [frontend/src/features/projects/ProjectLayout.tsx:104](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/projects/ProjectLayout.tsx:104>), [frontend/src/app/guards.tsx:46](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/app/guards.tsx:46>), [backend/app/auth/permissions.py:375](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/auth/permissions.py:375>), [backend/app/projects/people.py:54](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/projects/people.py:54>).

## BF-028 — Modal focus

**Medium · Confirmed defect · Complexity M**

Roles: Keyboard/assistive technology users. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Admin Dialog sets initial focus/Escape but lacks focus trap/inert background; milestone modal also lacks containment.

**Problem:** Keyboard reaches obscured background despite aria-modal.

**Recommendation:** Shared accessible dialog behavior using existing native pattern where feasible.

**User/business value:** Accessible and safer forms.

**Frontend:** Tab/Shift-Tab containment, focus restoration, naming and busy/dirty close policy.

**Backend:** None.

**Dependencies:** None

**Acceptance criteria:** Keyboard cannot operate background while open; close restores trigger; accessible name and errors work; nested behavior verified.

**Code:** [frontend/src/features/admin/Dialog.tsx:15](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/admin/Dialog.tsx:15>), [frontend/src/features/client/ClientMilestonesPage.tsx:113](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/client/ClientMilestonesPage.tsx:113>).

## BF-029 — Localization

**Medium · Confirmed defect · Complexity S**

Roles: German users. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** DE fallback returns English; literal scan found 41 unique missing keys/44 occurrences; generic backend prose passes through.

**Problem:** Mixed-language workflows; dynamic labels/PDF language not proven by scan.

**Recommendation:** Fill gaps, translate stable error codes and standardize locale formatting.

**User/business value:** Clearer daily decisions.

**Frontend:** Use localization-gaps.csv then audit dynamic labels/errors/PDFs and long German text.

**Backend:** Stable codes/structured values; retain request IDs.

**Dependencies:** None

**Acceptance criteria:** All listed gaps translated; representative status/error/date strings use selected language; unknown failures keep trace IDs.

**Code:** [frontend/src/shared/prefs/PrefsContext.tsx:61](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/shared/prefs/PrefsContext.tsx:61>), [frontend/src/shared/api/client.ts:26](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/shared/api/client.ts:26>), [frontend/src/features/portfolioHealth/AttentionSection.tsx:86](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/portfolioHealth/AttentionSection.tsx:86>).

## BF-030 — Visual consistency/responsiveness

**Medium · UX improvement · Complexity M**

Roles: All roles. Evidence: Source-backed recommendation; runtime outcome not validated.

**Current behavior:** Several shell scopes and Manager overrides coexist; tokens/themes/breakpoints already exist.

**Problem:** Cross-shell style maintenance is fragile; actual contrast/overflow requires rendering and is not certified here.

**Recommendation:** Preserve Borek navy/blue, Inter and logos; converge primitives gradually and validate representative screens.

**User/business value:** Consistent professional UI with lower maintenance.

**Frontend:** Shared spacing/type/button/status primitives; phone task/approval actions; tablet tabs; focus/noncolor cues.

**Backend:** No new backend except other capability/state work.

**Dependencies:** BF-027, BF-028, BF-029

**Acceptance criteria:** At 390/768/1440 widths in EN/DE/light/dark primary actions/dialogs stay usable; accessible scrolling remains; record measured contrast/keyboard results.

**Code:** [frontend/src/features/manager/manager.css:101](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/manager/manager.css:101>), [frontend/src/layouts/pmShell.css:12](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/layouts/pmShell.css:12>), [frontend/src/features/admin/admin.css:1](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/admin/admin.css:1>), [frontend/src/features/dataCenter/dataCenter.css:5](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/dataCenter/dataCenter.css:5>).

## BF-031 — Data Center follow-through

**Medium · UX improvement · Complexity M**

Roles: Client, PM, AM, Manager. Evidence: Source-backed recommendation; runtime outcome not validated.

**Current behavior:** Draft text/files are component state reset on project navigation; no message search/read cursor; recipient rule excludes actor entire role.

**Problem:** Unsent message can be lost; same-role teammate may miss activity; old discussion is hard to find. Notification behavior is intentional, so change needs policy agreement.

**Recommendation:** Add audience notice, draft protection/search and explicit recipient policy before live-chat expansion.

**User/business value:** Fewer lost messages and clearer handovers.

**Frontend:** Dirty guard or scoped draft; search and selected-message links; explain role-based removal.

**Backend:** Optional paginated text search/read cursor; adjust same-role notifications only if agreed.

**Dependencies:** BF-018

**Acceptance criteria:** Navigation preserves draft or asks before loss; old message is findable; notification/removal policy is explicit and history remains intact.

**Code:** [frontend/src/features/dataCenter/Composer.tsx:25](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/dataCenter/Composer.tsx:25>), [frontend/src/features/dataCenter/DataCenterPage.tsx:17](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/dataCenter/DataCenterPage.tsx:17>), [backend/app/notifications/events.py:584](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/notifications/events.py:584>), [backend/app/data_center/access.py:37](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/data_center/access.py:37>).

## BF-032 — Upload policy contract

**Medium · Confirmed defect · Complexity S**

Roles: All uploaders. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Data Center hardcodes 25MB/file and 45MB/message; server limits configurable; frontend precheck ignores extensions.

**Problem:** Changed server policy yields premature refusal or wasted uploads; multipart overhead also consumes body budget.

**Recommendation:** Expose effective upload policy and reuse it across pickers.

**User/business value:** Faster consistent feedback.

**Frontend:** Type accept filters, size/count precheck, named errors and configured limits.

**Backend:** Policy contract plus authoritative streaming checks and body-overhead allowance.

**Dependencies:** None

**Acceptance criteria:** Nondefault limits agree front/back; identifiable forbidden extensions rejected before upload; documented maximum behaves predictably.

**Code:** [frontend/src/features/dataCenter/format.ts:19](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/dataCenter/format.ts:19>), [frontend/src/features/dataCenter/Composer.tsx:12](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/dataCenter/Composer.tsx:12>), [backend/app/tasks/details.py:340](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/tasks/details.py:340>), [backend/app/main.py:22](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/main.py:22>).

## BF-033 — File rollback/retention

**Medium · Technical improvement · Complexity M**

Roles: Operators, uploaders. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Data Center cleans files on failed DB save; task/pre-project upload paths lack same cleanup wrapper; archived bytes retained.

**Problem:** Failure can leave orphan files; production occurrence unverified; retention/restore practices not verified.

**Recommendation:** Reuse small staged-file cleanup helper and define dry-run reconciliation/restore policy.

**User/business value:** Less storage drift and predictable recovery.

**Frontend:** Consistent failed upload/retry feedback.

**Backend:** Rollback/cancellation cleanup across modules; retention and isolated coordinated DB/file restore checks.

**Dependencies:** BF-032

**Acceptance criteria:** Injected DB failure leaves no new orphan in each module; archived legitimate files retained per policy; restore verified with isolated data.

**Code:** [backend/app/data_center/documents.py:107](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/data_center/documents.py:107>), [backend/app/tasks/details.py:374](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/tasks/details.py:374>), [backend/app/preprojects/documents.py:80](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/preprojects/documents.py:80>), [deploy/azure/README.md:13](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/deploy/azure/README.md:13>).

## BF-034 — AI cross-worker quota

**High · Technical improvement · Complexity M**

Roles: AI report authors, operators. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Generation gate/hourly count are process-local; advisory save dedup lock occurs after provider call; deployment can scale replicas.

**Problem:** Same request can incur multiple paid calls and limits multiply across workers even if one report row is saved.

**Recommendation:** Acquire generation claim/quota before provider delivery using existing DB or established infrastructure.

**User/business value:** Predictable AI cost.

**Frontend:** In-progress state, stable request identity and retry-after feedback.

**Backend:** Atomic cross-worker claim/quota with expiry and abandoned-worker recovery.

**Dependencies:** None

**Acceptance criteria:** Two simulated workers/fake provider invoke generation once for same request; shared limits hold and recover after worker loss; no paid validation calls.

**Code:** [backend/app/project_reports/ai_writer.py:110](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/ai_writer.py:110>), [backend/app/project_reports/service.py:272](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/service.py:272>), [backend/app/project_reports/service.py:198](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/service.py:198>), [deploy/azure/README.md:8](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/deploy/azure/README.md:8>).

## BF-035 — AI free-text scope/accuracy

**Medium · Technical improvement · Complexity M**

Roles: AI authors, Client, privacy owner. Evidence: Source-backed recommendation; runtime outcome not validated.

**Current behavior:** Structured names/effort/money excluded, but descriptions/scope/decision notes/response comments remain; checks validate shape and codes.

**Problem:** No-names-or-money guarantee does not cover free text; numeric/narrative factual accuracy is not proven. Sensitive production content was not inspected.

**Recommendation:** State actual outbound scope and review requirement; apply agreed data minimization/redaction only where useful.

**User/business value:** Informed sharing and fewer inaccurate reports.

**Frontend:** Provenance, source timestamp, internal/client mode and draft review notice.

**Backend:** Document provider data handling; agreed field policy; keep tools disabled and pre-delivery role filtering.

**Dependencies:** None

**Acceptance criteria:** Fake-provider inspection verifies agreed field policy; output visibly reviewable draft; no claim of automatic factual certainty.

**Code:** [backend/app/project_reports/ai_context.py:106](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/ai_context.py:106>), [backend/app/project_reports/ai_context.py:319](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/ai_context.py:319>), [backend/app/project_reports/ai_context.py:367](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/ai_context.py:367>), [backend/app/project_reports/ai_writer.py:178](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/ai_writer.py:178>).

## BF-036 — Role action queues

**High · UX improvement · Complexity M**

Roles: PM, AM, Manager, Client. Evidence: Source-backed recommendation; runtime outcome not validated.

**Current behavior:** AM next actions list upcoming milestones with project-list links; PM emphasizes tasks/dates; attention items lack named owner/due date.

**Problem:** AM assessment and management decisions are not consistently shown as role own next action; waiting work is mixed with actionable work.

**Recommendation:** Build role queues from existing CR/requirement/attention/health sources with owner, age, waiting-on role and direct action.

**User/business value:** Faster decisions and less manual chasing.

**Frontend:** AM assessments; PM delivery/follow-up; Manager decisions/staffing; Client approvals; separate My actions from Waiting.

**Backend:** Extend existing next_action/attention contracts only for useful owner/due/age fields.

**Dependencies:** BF-005, BF-006, BF-007, BF-018

**Acceptance criteria:** External CR appears for assigned AM, sent assessment for Client; PM sees waiting-on-client; management decision has responsible owner and due date.

**Code:** [frontend/src/features/accountManager/AmHomePage.tsx:89](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/accountManager/AmHomePage.tsx:89>), [frontend/src/features/dashboard/DashboardPage.tsx:93](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/dashboard/DashboardPage.tsx:93>), [backend/app/manager/next_action.py:33](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/manager/next_action.py:33>), [backend/app/attention/models.py:40](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/attention/models.py:40>).

## BF-037 — Requirement traceability/checks

**Medium · Technical improvement · Complexity S**

Roles: Product owner, developers. Evidence: Confirmed from source; integration execution not performed.

**Current behavior:** Original Final Changes file absent; CR versus Final Changes numbering overlaps; older README sections say five tables/two roles; checker misreads valid dynamic offer URL; CI frontend only typechecks.

**Problem:** Cannot certify original tasks complete; stale guidance and false checker errors weaken release confidence; interaction defects survive types.

**Recommendation:** Versioned requirement/UI/API/test trace table, corrected docs/parser and a few focused journey tests when fixes are implemented.

**User/business value:** Reviewable release scope and targeted regression protection.

**Frontend:** Later test acceptance, Manager actions, paging and alert links; avoid broad snapshot suite.

**Backend:** Link each original criterion to migration/API/isolated checks; maintain existing backend contract tests.

**Dependencies:** Original Final Changes document

**Acceptance criteria:** Each original task has requirement, evidence, owner/status; valid dynamic offer path passes checker; agreed fixes have focused interaction tests.

**Code:** [backend/README.md:67](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/README.md:67>), [frontend/src/features/preProjects/preProjectsApi.ts:228](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/frontend/src/features/preProjects/preProjectsApi.ts:228>), [backend/app/project_reports/service.py:613](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/backend/app/project_reports/service.py:613>), [.github/workflows/ci.yml:70](<C:/Users/VesaSusuri/Desktop/borek-pm-hub/.github/workflows/ci.yml:70>).
