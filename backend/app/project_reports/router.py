"""Generated reports (BB-21 / RD-11): Reports tab > Generate report > Report preview >
Download / Send (share in the app) / Edit report. Clients read shared ones in the portal and have
the AI write their own (type other)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import CurrentUser
from app.auth.permissions import Action, require
from app.client import service as client_service
from app.common.validation import PageParam, PageSizeParam
from app.core.config import Settings, get_settings
from app.core.database import SessionDep
from app.project_reports import service
from app.project_reports.ai_writer import AiRuntime
from app.project_reports.models import Audience, ProjectReport, ReportKind
from app.project_reports.pdf import build_pdf
from app.project_reports.schemas import (
    ClientReportDetail,
    ClientReportListOut,
    ReportContent,
    ReportEdit,
    ReportListOut,
    ReportOut,
    ReportSettings,
    ReportShare,
)
from app.projects.models import Project
from app.projects.service import authorize
from app.users.models import User

router = APIRouter(tags=["project reports"])
STAFF = "/projects/{project_id}/reports"
CLIENT = "/client/projects/{project_id}/shared-reports"
PDF: dict[int | str, dict[str, Any]] = {
    200: {"content": {"application/pdf": {"schema": {"type": "string"}}}}
}

# What generating from a prompt can answer, besides 401, 403, 404 and 422.
AI_ERRORS: dict[int | str, dict[str, Any]] = {
    409: {
        "description": "AI_REPORT_IN_PROGRESS, REPORT_DATA_INSUFFICIENT, NO_CLIENT_PORTAL, "
        "PROJECT_ARCHIVED or PROJECT_CANCELLED"
    },
    429: {"description": "RATE_LIMITED: too many AI reports in an hour (Retry-After)"},
    502: {"description": "AI_INVALID_RESPONSE"},
    503: {"description": "AI_NOT_CONFIGURED, AI_UNAVAILABLE, AI_OVERLOADED or AI_BUSY"},
    504: {"description": "AI_TIMEOUT"},
}


def _ai_runtime(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> AiRuntime:
    return AiRuntime(settings=settings, gate=request.app.state.ai_gate)


AiDep = Annotated[AiRuntime, Depends(_ai_runtime)]

AUDIENCE_LABEL = {"account_manager": "Account Manager", "client": "Client", "manager": "Manager"}


async def _project(
    session: AsyncSession, user: User, project_id: uuid.UUID, *, writable: bool = False
) -> Project:
    """Writing needs STATUS_REPORT_MANAGE; reading REPORT_VIEW (also Account Managers on
    internal projects, Mayank 11.12.2026)."""
    action = Action.STATUS_REPORT_MANAGE if writable else Action.REPORT_VIEW
    return await authorize(session, user, project_id, action, writable=writable)


KICKERS = {
    "tasks": "Task report",
    "milestones": "Milestone report",
    "change_requests": "Change request report",
    "project_status": "Project status report",
    "other": "Project report",
}


async def _pdf_response(
    session: AsyncSession,
    report: ProjectReport,
    project: Project,
    audience: str,
    *,
    for_client: bool = False,
) -> Response:
    preparer = await session.get(User, report.prepared_by)
    data = build_pdf(
        project_name=project.name,
        project_code=project.code,
        title=report.title,
        client_name=await service.client_name(session, project),
        period=service.period_text(report),
        prepared_by=preparer.name if preparer else "",
        generated_on=report.generated_at.date(),
        audience=audience,
        summary=report.summary,
        # "Expert" would claim a person wrote it
        summary_heading="Summary" if "ai" in report.content else "Expert summary",
        content=(
            await service.client_view(
                session,
                project,
                ReportKind(report.kind),
                ReportContent.model_validate(report.content),
            )
            if for_client
            else ReportContent.model_validate(report.content)
        ),
        kicker=KICKERS.get(report.kind, "Project report"),
    )
    name = f"{project.code}-{report.kind}-report-{report.generated_at.date().isoformat()}.pdf"
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


# --- staff ------------------------------------------------------------------------------------


@router.get(STAFF, response_model=ReportListOut)
async def list_reports(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    kind: ReportKind | None = None,
    shared_with: Annotated[
        Audience | None, Query(description="Only reports shared with this audience.")
    ] = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 50,
    *,
    ai: AiDep,
) -> ReportListOut:
    """Newest first. Project leads and Managers see every report; the client's Account
    Manager sees the ones shared with the Account Manager and their own."""
    await _project(session, user, project_id)
    reports, total = await service.list_reports(
        session,
        user,
        project_id,
        kind=kind,
        shared_with=shared_with,
        page=page,
        page_size=page_size,
    )
    return ReportListOut(
        items=await service.briefs(session, reports),
        total=total,
        page=page,
        page_size=page_size,
        ai_available=ai.settings.ai_configured,
    )


@router.post(STAFF, response_model=ReportOut, status_code=201, responses=AI_ERRORS)
async def generate_report(
    project_id: uuid.UUID, body: ReportSettings, user: CurrentUser, session: SessionDep, ai: AiDep
) -> ReportOut:
    """Generate report: the project's data for the type and period, kept as it is now (the
    preview). Nobody else sees it until it is shared.

    Type other with a `prompt`: the AI writes the summary from the project data the person may
    read. Can take up to a minute. Nothing is saved when it fails; the same request again within
    ten minutes answers with the report that is already there."""
    project = await _project(session, user, project_id, writable=True)
    report = await service.generate(session, user, project, body, ai)
    return await service.report_out(session, report, project)


@router.get(STAFF + "/{report_id}", response_model=ReportOut)
async def get_report(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ReportOut:
    project = await _project(session, user, project_id)
    report = await service.get_report(session, user, project_id, report_id)
    return await service.report_out(session, report, project)


@router.put(STAFF + "/{report_id}", response_model=ReportOut, responses=AI_ERRORS)
async def edit_report(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    body: ReportEdit,
    user: CurrentUser,
    session: SessionDep,
    ai: AiDep,
) -> ReportOut:
    """Edit report: new settings, the data is generated again. 409 REPORT_SHARED while it is
    shared with anyone. An AI-written report: send `summary` to save the text as edited by hand (no
    AI call), or `prompt` to have it written again."""
    project = await _project(session, user, project_id, writable=True)
    report = await service.get_report(session, user, project_id, report_id)
    settings = ReportSettings.model_validate(body.model_dump(exclude={"version"}))
    report = await service.edit(session, user, project, report, settings, body.version, ai)
    return await service.report_out(session, report, project)


@router.post(STAFF + "/{report_id}/share", response_model=ReportOut)
async def share_report(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    body: ReportShare,
    user: CurrentUser,
    session: SessionDep,
) -> ReportOut:
    """Send report = share inside the app (no email): the full list of audiences who can
    view it (account_manager, client, manager); [] stops sharing. Newly added audiences get a
    notification. `client` needs an external project with a client; an AI-written report must have
    been generated with `for_client` (409 AI_REPORT_INTERNAL)."""
    project = await _project(session, user, project_id, writable=True)
    report = await service.get_report(session, user, project_id, report_id)
    report = await service.share(session, user, project, report, body.audiences, body.version)
    return await service.report_out(session, report, project)


@router.get(STAFF + "/{report_id}/pdf", response_class=Response, responses=PDF)
async def download_report(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    """Download report (A4 PDF). The footer names the audience: Internal until shared."""
    project = await _project(session, user, project_id)
    report = await service.get_report(session, user, project_id, report_id)
    audience = (
        ", ".join(AUDIENCE_LABEL[a] for a in report.shared_with) if report.shared_with else ""
    ) or "Internal"
    return await _pdf_response(session, report, project, audience)


@router.delete(STAFF + "/{report_id}", status_code=204)
async def archive_report(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> None:
    """Delete = archive: gone from every list, also for the people it was shared with."""
    await _project(session, user, project_id, writable=True)
    report = await service.get_report(session, user, project_id, report_id)
    await service.archive(session, user, report)


# --- client portal ----------------------------------------------------------------------------


@router.get(CLIENT, response_model=ClientReportListOut)
async def client_list(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep, ai: AiDep
) -> ClientReportListOut:
    """Generated reports the project team shared with the client portal and the client's own ones
    (`shared_at` null while nobody else sees them), newest first."""
    require(user, Action.CLIENT_PORTAL)
    project = await client_service.get_project(session, user, project_id)
    items = await service.client_reports(session, user, project)
    return ClientReportListOut(
        items=items, total=len(items), ai_available=ai.settings.ai_configured
    )


@router.post(CLIENT, response_model=ClientReportDetail, status_code=201, responses=AI_ERRORS)
async def client_generate(
    project_id: uuid.UUID, body: ReportSettings, user: CurrentUser, session: SessionDep, ai: AiDep
) -> ClientReportDetail:
    """The client's own report, written by the AI from a `prompt` (type other only; 422
    REPORT_TYPE_NOT_AVAILABLE for anything else). It only uses what the client portal shows this
    client, and stays a draft that only they see."""
    require(user, Action.CLIENT_PORTAL)
    project = await client_service.get_project(session, user, project_id)
    report = await service.generate_for_client(session, user, project, body, ai)
    _, detail = await service.client_report(session, user, project, report.id)
    return detail


@router.get(CLIENT + "/{report_id}", response_model=ClientReportDetail)
async def client_get(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ClientReportDetail:
    require(user, Action.CLIENT_PORTAL)
    project = await client_service.get_project(session, user, project_id)
    _, detail = await service.client_report(session, user, project, report_id)
    return detail


@router.get(CLIENT + "/{report_id}/pdf", response_class=Response, responses=PDF)
async def client_pdf(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    require(user, Action.CLIENT_PORTAL)
    project = await client_service.get_project(session, user, project_id)
    report, _ = await service.client_report(session, user, project, report_id)
    audience = "Client" if report.shared_with else "Not shared"
    return await _pdf_response(session, report, project, audience, for_client=True)
