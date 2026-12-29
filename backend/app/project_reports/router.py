"""Generated reports (BB-21 / RD-11): Reports tab > Generate report > Report preview >
Download / Send (share in the app) / Edit report. Clients read shared ones in the portal
and make their own there, with the same steps."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import CurrentUser
from app.auth.permissions import Action, require
from app.client import service as client_service
from app.common.borek_page import build_pdf as build_borek_pdf
from app.common.validation import PageParam, PageSizeParam
from app.core.config import Settings, get_settings
from app.core.database import SessionDep
from app.core.errors import AppError
from app.project_reports import ai, service
from app.project_reports.ai_writer import AiRuntime
from app.project_reports.models import Audience, ProjectReport, ReportKind
from app.project_reports.pdf import build_pdf
from app.project_reports.schemas import (
    ClientReportDetail,
    ClientReportListOut,
    ClientReportOptions,
    ClientReportShare,
    ReportContent,
    ReportEdit,
    ReportListOut,
    ReportOut,
    ReportPages,
    ReportReview,
    ReportSettings,
    ReportShare,
    TeamReportOptions,
)
from app.projects.models import Project
from app.projects.service import allowed_in, authorize, ensure_writable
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

OWN = "/client/projects/{project_id}/own-reports"

AUDIENCE_LABEL = {
    "project_manager": "Project Manager",
    "account_manager": "Account Manager",
    "client": "Client",
    "manager": "Manager",
}


def _shared_with(report: ProjectReport, nobody: str) -> str:
    return ", ".join(AUDIENCE_LABEL[a] for a in report.shared_with) or nobody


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
    "ai": "AI report",
}


async def _pdf_response(
    session: AsyncSession,
    report: ProjectReport,
    project: Project,
    audience: str,
    content: ReportContent | None = None,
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
        summary_heading="Summary" if "ai" in report.content else "Expert summary",
        content=content or ReportContent.model_validate(report.content),
        kicker=KICKERS.get(report.kind, "Project report"),
    )
    return _pdf_file(data, report, project)


def _pdf_file(data: bytes, report: ProjectReport, project: Project) -> Response:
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
    """Newest first. Project leads and Managers see every report of the team; the client's
    Account Manager sees the ones shared with the Account Manager and their own. Reports a client
    made appear for the roles the client sent them to (read and download only)."""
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
        ai_available=ai.settings.ai_configured or get_settings().anthropic_api_key.strip() != "",
    )


@router.post(STAFF, response_model=ReportOut, status_code=201, responses=AI_ERRORS)
async def generate_report(
    project_id: uuid.UUID, body: ReportSettings, user: CurrentUser, session: SessionDep, ai: AiDep
) -> ReportOut:
    """Generate report: the project's data for the type and period, kept as it is now (the
    preview). Nobody else sees it until it is shared.

    Type ai: the AI writes the chapters of the Borek report from this project's data and the
    `prompt`; the app lays them out. 429 AI_LIMIT or AI_TOO_MANY_REQUESTS, 503 AI_UNAVAILABLE.

    Type other with a `prompt`: the AI writes the summary from the project data the person may
    read. Can take up to a minute. Nothing is saved when it fails; the same request again within
    ten minutes answers with the report that is already there."""
    project = await _project(session, user, project_id, writable=True)
    report = await service.generate(session, user, project, body, ai)
    return await service.report_out(session, report, project)


@router.get(STAFF + "/options", response_model=TeamReportOptions)
async def report_options(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> TeamReportOptions:
    project = await _project(session, user, project_id)
    try:
        ensure_writable(project)
        writable = await allowed_in(session, user, project, Action.STATUS_REPORT_MANAGE)
    except AppError:  # archived or cancelled
        writable = False
    return TeamReportOptions(
        ai=ai.enabled() or get_settings().ai_configured,
        ai_report=ai.report_enabled(),
        can_generate=writable,
    )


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
    report = await service.get_team_report(session, user, project_id, report_id)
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
    report = await service.get_team_report(session, user, project_id, report_id)
    report = await service.share(session, user, project, report, body.audiences, body.version)
    return await service.report_out(session, report, project)


@router.get(STAFF + "/{report_id}/pdf", response_class=Response, responses=PDF)
async def download_report(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    """Save as PDF: exactly the pages of the preview (`/pages`)."""
    project = await _project(session, user, project_id)
    report = await service.get_report(session, user, project_id, report_id)
    shown = await service.pages(session, report, project)
    return _pdf_file(build_borek_pdf(shown.document, shown.pages), report, project)


@router.get(STAFF + "/{report_id}/pages", response_model=ReportPages)
async def report_pages(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ReportPages:
    """The preview: every line of the report placed on Borek A4 pages."""
    project = await _project(session, user, project_id)
    report = await service.get_report(session, user, project_id, report_id)
    return await service.pages(session, report, project)


@router.post(STAFF + "/{report_id}/review", response_model=ReportOut)
async def review_report(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    body: ReportReview,
    user: CurrentUser,
    session: SessionDep,
) -> ReportOut:
    """Mark an AI report as reviewed by the signed-in person: from then on the report says
    "Reviewed by [name] before sharing." 409 NOT_AN_AI_REPORT for every other type. Editing the
    report clears it."""
    project = await _project(session, user, project_id, writable=True)
    report = await service.get_team_report(session, user, project_id, report_id)
    report = await service.review(session, user, report, body.version)
    return await service.report_out(session, report, project)


@router.delete(STAFF + "/{report_id}", status_code=204)
async def archive_report(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> None:
    """Delete = archive: gone from every list, also for the people it was shared with."""
    await _project(session, user, project_id, writable=True)
    report = await service.get_team_report(session, user, project_id, report_id)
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
        items=items,
        total=len(items),
        ai_available=ai.settings.ai_configured or get_settings().anthropic_api_key.strip() != "",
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
    report, detail = await service.client_report(session, user, project, report_id)
    return await _pdf_response(
        session, report, project, "Client" if report.shared_with else "Not shared", detail.content
    )


# --- client portal: the client's own reports --------------------------------------------------


async def _own_project(
    session: AsyncSession, user: User, project_id: uuid.UUID, *, writable: bool = False
) -> Project:
    require(user, Action.CLIENT_PORTAL)
    project = await client_service.get_project(session, user, project_id)
    if writable:
        ensure_writable(project)
    return project


@router.get("/client/projects/{project_id}/report-options", response_model=ClientReportOptions)
async def client_report_options(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ClientReportOptions:
    """Filter values for a Tasks report and the roles a report can be sent to."""
    project = await _own_project(session, user, project_id)
    return await service.client_options(session, project)


@router.get(OWN, response_model=ReportListOut)
async def list_own_reports(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ReportListOut:
    """The reports this client contact made, drafts and sent ones, newest first."""
    project = await _own_project(session, user, project_id)
    reports = await service.own_reports(session, user, project)
    return ReportListOut(
        items=await service.briefs(session, reports),
        total=len(reports),
        page=1,
        page_size=max(len(reports), 1),
        ai_available=get_settings().ai_configured or bool(get_settings().anthropic_api_key.strip()),
    )


@router.post(OWN, response_model=ReportOut, status_code=201)
async def generate_own_report(
    project_id: uuid.UUID, body: ReportSettings, user: CurrentUser, session: SessionDep, ai: AiDep
) -> ReportOut:
    """Generate report, with the same five types and settings as the project team, only from
    data the client may see. A draft: nobody else sees it until it is sent."""
    project = await _own_project(session, user, project_id, writable=True)
    report = await service.generate(session, user, project, body, ai, from_client=True)
    return await service.own_report_out(session, report, project)


@router.get(OWN + "/{report_id}", response_model=ReportOut)
async def get_own_report(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ReportOut:
    project = await _own_project(session, user, project_id)
    report = await service.own_report(session, user, project, report_id)
    return await service.own_report_out(session, report, project)


@router.put(OWN + "/{report_id}", response_model=ReportOut)
async def edit_own_report(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    body: ReportEdit,
    user: CurrentUser,
    session: SessionDep,
    ai: AiDep,
) -> ReportOut:
    """New settings, the data is generated again. 409 REPORT_SHARED while it is sent."""
    project = await _own_project(session, user, project_id, writable=True)
    report = await service.own_report(session, user, project, report_id)
    settings = ReportSettings.model_validate(body.model_dump(exclude={"version"}))
    report = await service.edit(session, user, project, report, settings, body.version, ai)
    return await service.own_report_out(session, report, project)


@router.post(OWN + "/{report_id}/share", response_model=ReportOut)
async def share_own_report(
    project_id: uuid.UUID,
    report_id: uuid.UUID,
    body: ClientReportShare,
    user: CurrentUser,
    session: SessionDep,
) -> ReportOut:
    """Send report to the Project Manager, Account Manager and/or Managers: the full list; []
    stops sharing. New recipients get a notification. 409 NO_RECIPIENT when nobody has the role
    on this project."""
    project = await _own_project(session, user, project_id, writable=True)
    report = await service.own_report(session, user, project, report_id)
    report = await service.share(session, user, project, report, body.audiences, body.version)
    return await service.own_report_out(session, report, project)


@router.get(OWN + "/{report_id}/pdf", response_class=Response, responses=PDF)
async def download_own_report(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    project = await _own_project(session, user, project_id)
    report = await service.own_report(session, user, project, report_id)
    content = await service.own_content(session, project, report)
    return await _pdf_response(
        session, report, project, _shared_with(report, "Not sent yet"), content
    )


@router.delete(OWN + "/{report_id}", status_code=204)
async def delete_own_report(
    project_id: uuid.UUID, report_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> None:
    """Gone from every list, also for the people it was sent to."""
    project = await _own_project(session, user, project_id, writable=True)
    report = await service.own_report(session, user, project, report_id)
    await service.archive(session, user, report)
