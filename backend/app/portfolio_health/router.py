"""Status board of a project (BE-03), for the Portfolio overview tab.

- Client status: `GET` / `PUT /projects/{id}/client-status` (status + reason).
- Team and blockers: `GET` / `PATCH /projects/{id}/team-blocker` (members, "no developer",
  blocker status + note).

Read: Managers, the client's Account Manager and the project's lead PM (STATUS_BOARD_VIEW).
Write: only the PM who leads the project (STATUS_BOARD_EDIT); Managers and Account Managers get
403, others who cannot see the project 404. Archived and cancelled projects are read-only.

Cross-project calls under /portfolio-health (BE-01): PORTFOLIO_OVERVIEW_VIEW (Managers, PMs,
Account Managers); Developers, Clients and Admins get 403. Rows follow `overview_project_ids()`.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.auth.dependencies import CurrentUser
from app.auth.permissions import Action, require
from app.common.enums import BlockedCategory, ProjectType
from app.common.validation import PageParam, PageSizeParam
from app.core.database import SessionDep
from app.milestones import service as milestones
from app.portfolio_health import overview, pdf, report, report_pdf, roadmap, roadmap_detail, service
from app.portfolio_health.report_schemas import ProjectHealthReportOut
from app.portfolio_health.schemas import (
    BlockedTasksOut,
    ClientStatusOut,
    ClientStatusUpdate,
    PortfolioHealthOut,
    PortfolioRoadmapOut,
    RoadmapDetailOut,
    TeamBlockerOut,
    TeamBlockerUpdate,
)
from app.projects.models import Project
from app.projects.service import allowed_in, authorize
from app.users.models import User

router = APIRouter(prefix="/projects/{project_id}", tags=["portfolio-health"])
portfolio_router = APIRouter(prefix="/portfolio-health", tags=["portfolio-health"])


async def _can_edit(session: SessionDep, user: User, project: Project) -> bool:
    writable = project.archived_at is None and project.status != "cancelled"
    return writable and await allowed_in(session, user, project, Action.STATUS_BOARD_EDIT)


@router.get("/client-status", response_model=ClientStatusOut)
async def get_client_status(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ClientStatusOut:
    """The client part of the board. Never saved: `unknown`, version 0, stale. Internal
    projects have no client: their client part is never stale."""
    project = await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    can_edit = await _can_edit(session, user, project)
    return await service.client_status_out(session, project, can_edit=can_edit)


@router.get("/health-report", response_model=ProjectHealthReportOut)
async def get_health_report(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ProjectHealthReportOut:
    """The Project Health report of one project (CR 5): always the same six sections, in this
    order: `overall` (Green / Amber / Red, the reporting date, a one-line reason), `schedule`,
    `scope`, `delivery`, `risks` (top open items, each with an owner) and `client` (client status
    and management attention). The screen and the PDF draw exactly this. Same access as the status
    board (Managers, the client's Account Manager, the project's lead PM). Archived and cancelled
    projects are not in the lists but open here, with `read_only` true. Figures are today's."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    return await report.project_health_report(session, user, project_id)


@router.get(
    "/health-report/pdf",
    response_class=Response,
    responses={
        200: {
            "description": "The Project Health report as a PDF (A4)",
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def get_health_report_pdf(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    """The same report as `GET /health-report`, as a PDF built from that very object: the same
    six sections, the same numbers; the project, the date and the exporting user in the header;
    no card split across pages. File `project-health-<code>-YYYY-MM-DD.pdf`."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    data = await report.project_health_report(session, user, project_id)
    content = report_pdf.build_report_pdf(data, user.name, datetime.now(UTC))
    name = f"project-health-{data.code.lower()}-{milestones.today().isoformat()}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.put("/client-status", response_model=ClientStatusOut)
async def put_client_status(
    project_id: uuid.UUID, body: ClientStatusUpdate, user: CurrentUser, session: SessionDep
) -> ClientStatusOut:
    """Lead PM only. Saves status and reason (max 200 characters) and stamps this part with
    you and now, even when nothing changed (clears "stale"). Audited with old and new values."""
    project = await authorize(session, user, project_id, Action.STATUS_BOARD_EDIT, writable=True)
    changes = {"client_status": body.client_status, "client_reason": body.client_reason}
    await service.save_part(session, user, project_id, "client", body.version, changes)
    return await service.client_status_out(session, project, can_edit=True)


@router.get("/team-blocker", response_model=TeamBlockerOut)
async def get_team_blocker(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> TeamBlockerOut:
    """Members with their project role, the "no developer" flag and the blocker part. Never
    saved: `no_blockers`, version 0, stale."""
    project = await authorize(session, user, project_id, Action.STATUS_BOARD_VIEW)
    can_edit = await _can_edit(session, user, project)
    return await service.team_blocker_out(session, project_id, can_edit=can_edit)


@router.patch("/team-blocker", response_model=TeamBlockerOut)
async def patch_team_blocker(
    project_id: uuid.UUID, body: TeamBlockerUpdate, user: CurrentUser, session: SessionDep
) -> TeamBlockerOut:
    """Lead PM only. Send `version` plus the fields that change (note max 1,000 characters).
    Stamps this part with you and now; audited with old and new values."""
    await authorize(session, user, project_id, Action.STATUS_BOARD_EDIT, writable=True)
    changes = body.model_dump(include={"blocker_status", "blocker_note"}, exclude_unset=True)
    await service.save_part(session, user, project_id, "blocker", body.version, changes)
    return await service.team_blocker_out(session, project_id, can_edit=True)


@portfolio_router.get("/roadmap", response_model=PortfolioRoadmapOut)
async def portfolio_roadmap(
    user: CurrentUser,
    session: SessionDep,
    months: Annotated[int, Query(ge=1, le=roadmap.MAX_MONTHS, description="Zoom: 3, 6 or 12.")] = 6,
    start: Annotated[
        date | None, Query(alias="from", description="Default: first day of this month.")
    ] = None,
    end: Annotated[date | None, Query(alias="to", description="Default: `from` + months.")] = None,
    type: Annotated[
        ProjectType | None,
        Query(description="internal or external (the two tabs); all if left out."),
    ] = None,
) -> PortfolioRoadmapOut:
    """One lane per visible project (Manager: all; Account Manager: their clients' projects;
    PM: the projects they lead; not archived or cancelled), by code: phases overlapping the
    window with status and done share, milestones due in it with state and marker
    (reached / ahead / late). Values match each project's roadmap. Projects without any phase
    or milestone come with `has_dates: false` and empty lanes. Each lane also has the
    project's actual `progress` (done / all tasks) and `planned_progress` (time passed), and,
    whatever the window: the phases in progress, the next milestone and what is in the way.
    Developers, Clients and Admins: 403; a PM who leads no project gets an empty list."""
    require(user, Action.PORTFOLIO_OVERVIEW_VIEW)
    return await roadmap.portfolio_roadmap(
        session, user, start=start, end=end, months=months, project_type=type
    )


@portfolio_router.get("/roadmap/{project_id}", response_model=RoadmapDetailOut)
async def portfolio_roadmap_project(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> RoadmapDetailOut:
    """One row of the roadmap, opened: every phase with its milestones, blocked tasks, open team
    issues, change requests under review and declined, and the milestones still to reach by due
    date. Only projects of the roadmap itself (others: 404). Lists the reader may not see in the
    project (their switches there) are null. Developers, Clients and Admins: 403."""
    require(user, Action.PORTFOLIO_OVERVIEW_VIEW)
    return await roadmap_detail.project_detail(session, user, project_id)


TypeFilter = Annotated[
    ProjectType | None, Query(description="internal or external (the two tabs); all if left out.")
]


@portfolio_router.get("", response_model=PortfolioHealthOut)
async def portfolio_health(
    user: CurrentUser, session: SessionDep, type: TypeFilter = None
) -> PortfolioHealthOut:
    """The Portfolio overview in one call (BE-06): every visible project (Manager: all; Account
    Manager: their clients' projects; PM: the projects they lead; not archived or cancelled)
    with its health verdict and the reasons for it, worst first, plus summary counts.
    `health.level`: needs_intervention (report red, client at risk, blocker, late milestone,
    20+ points behind plan), needs_attention (report amber, to discuss, no developer, tasks past
    due, open attention items, 10-19 points behind, board part stale), else on_track. Figures
    are today's (tasks keep no history). Developers, Clients and Admins: 403."""
    require(user, Action.PORTFOLIO_OVERVIEW_VIEW)
    return await overview.portfolio_health(session, user, project_type=type)


@portfolio_router.get("/blocked-tasks", response_model=BlockedTasksOut)
async def portfolio_blocked_tasks(
    user: CurrentUser,
    session: SessionDep,
    type: TypeFilter = None,
    project_id: uuid.UUID | None = None,
    category: BlockedCategory | None = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 50,
) -> BlockedTasksOut:
    """Tasks on hold (in a blocked status) across the visible projects, longest blocked first,
    with category, reason, since when and assignee. `by_category` counts all of them before
    `category` and paging (a task without a category counts as other). Developers, Clients and
    Admins: 403."""
    require(user, Action.PORTFOLIO_OVERVIEW_VIEW)
    return await overview.blocked_tasks(
        session,
        user,
        project_type=type,
        project_id=project_id,
        category=category,
        page=page,
        page_size=page_size,
    )


@portfolio_router.get(
    "/pdf",
    response_class=Response,
    responses={
        200: {
            "description": "The Portfolio overview as a PDF (A4 landscape)",
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def portfolio_health_pdf(
    user: CurrentUser, session: SessionDep, type: TypeFilter = None
) -> Response:
    """The Project Health page as a PDF (BE-08), for the same projects as `GET
    /portfolio-health` (Manager: all; Account Manager: their clients'; PM: the ones they lead):
    summary, projects and health (worst first, with reasons), roadmap table, client and team
    management, on-hold tasks, open attention items, change requests. No money. Figures are
    today's. File `portfolio-overview-YYYY-MM-DD.pdf`. Developers, Clients and Admins: 403."""
    require(user, Action.PORTFOLIO_OVERVIEW_VIEW)
    content = await pdf.overview_pdf(session, user, project_type=type)
    name = f"portfolio-overview-{milestones.today().isoformat()}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
