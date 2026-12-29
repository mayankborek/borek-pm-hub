"""Generate, edit, share and archive project reports; who may read which.

Staff: people who write status reports (project leads, Managers, the client's Account Manager)
generate, edit and share. Project leads and Managers read every report of the project; an
Account Manager reads the ones shared with the Account Manager and their own. Clients read the
ones shared with the client portal (app/client) and the ones they made themselves; staff do not see
a client's own report until it is shared. Developers do not see generated reports.
Type ai and the Steering summary are only for the project team: a client can not make them, and a
Steering summary never goes to the client portal. An AI report names a reviewer only after that
person marked it as reviewed; any edit clears that again.
A shared report cannot be edited (what people were given stays as it is): unshare it first.

A report of type other can be written by the AI from a prompt (ai_context, ai_writer). It is saved
only when the whole text is there and is then a draft like any other.
Clients also make their own reports (`from_client`) from the data the portal shows them. A draft
is visible to its author only. Once sent, the chosen audiences (the project's leads, the client's
Account Manager, the Managers) read and download it; only the author changes or deletes it.
"""

import hashlib
import json
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.audit.models import AuditEvent
from app.audit.service import record_audit
from app.auth.permissions import (
    client_condition,
    is_account_manager,
    is_client,
    sees_all_projects,
)
from app.common import borek_page
from app.core.config import get_settings
from app.core.errors import AppError
from app.milestones import service as roadmap
from app.notifications.service import (
    account_managers,
    client_contacts,
    managers,
    notify,
    project_leads,
)
from app.organisations.models import Organisation
from app.organisations.schemas import PersonBrief
from app.portfolio_health.report_schemas import ReportSection
from app.project_reports import ai, ai_report, ai_writer, client_content, document
from app.project_reports import content as builder
from app.project_reports.ai_context import build_facts
from app.project_reports.ai_writer import AiRuntime
from app.project_reports.content import milestone_kpis
from app.project_reports.models import Audience, PeriodKind, ProjectReport, ReportKind
from app.project_reports.schemas import (
    ClientReportBrief,
    ClientReportDetail,
    ClientReportOptions,
    ReportAi,
    ReportBrief,
    ReportChoice,
    ReportContent,
    ReportFilters,
    ReportLanguage,
    ReportOut,
    ReportPages,
    ReportSettings,
    Table,
    WrittenSection,
)
from app.projects.membership import lead_rights_in
from app.projects.models import Project
from app.projects.service import ensure_writable
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User

# The same person sending the same prompt again within this time gets the report they already have
# (a retry after a lost connection, a double click).
REPEAT_WINDOW = timedelta(minutes=10)


def not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Report not found.")


def _conflict() -> AppError:
    return AppError(
        409, "VERSION_CONFLICT", "The report was changed by someone else. Reload and try again."
    )


async def _readable(session: AsyncSession, user: User, project_id: uuid.UUID) -> Any:
    """Which reports of the project this member of staff reads: the team's (all of them for leads
    and Managers; for an Account Manager their own and those shared with them) and the ones a
    client sent to one of their roles."""
    roles: list[str] = []
    lead = await lead_rights_in(session, user, project_id)
    if user.id in await project_leads(session, project_id):  # a Manager has lead rights anyway
        roles.append(Audience.PROJECT_MANAGER.value)
    if sees_all_projects(user):
        roles.append(Audience.MANAGER.value)
    if is_account_manager(user):
        roles.append(Audience.ACCOUNT_MANAGER.value)
    team: Any = ProjectReport.from_client.is_(False)
    if not (lead or sees_all_projects(user)):
        team = and_(
            team,
            or_(
                ProjectReport.prepared_by == user.id,
                ProjectReport.shared_with.contains([Audience.ACCOUNT_MANAGER.value])
                if is_account_manager(user)
                else false(),
            ),
        )
    sent = and_(ProjectReport.from_client.is_(True), ProjectReport.shared_with.overlap(roles))
    return (or_(team, sent) if roles else team) & _not_a_clients_draft()


def _not_a_clients_draft() -> Any:
    """A report a client made stays theirs until it is shared."""
    return or_(
        func.cardinality(ProjectReport.shared_with) > 0,
        ProjectReport.prepared_by.not_in(select(User.id).where(client_condition())),
    )


async def list_reports(
    session: AsyncSession,
    user: User,
    project_id: uuid.UUID,
    *,
    kind: ReportKind | None,
    shared_with: Audience | None,
    page: int,
    page_size: int,
) -> tuple[list[ProjectReport], int]:
    conditions: list[Any] = [
        ProjectReport.project_id == project_id,
        ProjectReport.archived_at.is_(None),
        await _readable(session, user, project_id),
    ]
    if kind:
        conditions.append(ProjectReport.kind == kind.value)
    if shared_with:
        conditions.append(ProjectReport.shared_with.contains([shared_with.value]))
    total = await session.scalar(select(func.count(ProjectReport.id)).where(*conditions)) or 0
    rows = await session.scalars(
        select(ProjectReport)
        .where(*conditions)
        .order_by(ProjectReport.created_at.desc(), ProjectReport.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows), total


async def get_report(
    session: AsyncSession, user: User, project_id: uuid.UUID, report_id: uuid.UUID
) -> ProjectReport:
    report = await session.scalar(
        select(ProjectReport).where(
            ProjectReport.id == report_id,
            ProjectReport.project_id == project_id,
            ProjectReport.archived_at.is_(None),
            await _readable(session, user, project_id),
        )
    )
    if report is None:
        raise not_found()
    return report


async def get_team_report(
    session: AsyncSession, user: User, project_id: uuid.UUID, report_id: uuid.UUID
) -> ProjectReport:
    """For edit, share and delete: a report a client sent is theirs, the team only reads it."""
    report = await get_report(session, user, project_id, report_id)
    if report.from_client:
        raise AppError(
            403,
            "CLIENT_REPORT",
            "This report belongs to the client. Only its author can change, share or delete it.",
        )
    return report


async def _apply(
    session: AsyncSession,
    actor: User,
    report: ProjectReport,
    project: Project,
    data: ReportSettings,
    runtime: AiRuntime,
) -> None:
    assert data.period_kind is not None
    summary, info = data.summary, None
    title = data.title
    team_ai = data.kind == ReportKind.AI
    native_ai = bool(data.prompt and (team_ai or not runtime.settings.ai_configured))
    previous_native = report.ai
    client_data = report.from_client or data.for_client or data.client_data
    if team_ai and not data.prompt:
        # Edit without a new request: the text stays, only the name changes.
        if report.kind != ReportKind.AI.value or not report.ai:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Describe what the report should show.",
                [{"field": "prompt", "issue": "missing", "message": "Describe the report."}],
            )
        title = title or report.title
        built = ReportContent.model_validate(report.content)
    elif team_ai:
        assert data.prompt is not None
        language = data.language or ReportLanguage.EN
        written_title, built = await _team_ai_build(
            session, actor, project, data.prompt, language, for_client=client_data
        )
        title = title or written_title
    elif native_ai:
        assert data.prompt is not None
        written_title, built = await _ai_build(
            session, actor, project, data.prompt, for_client=client_data
        )
        title = title or written_title
    elif data.prompt:
        data = data.model_copy(update={"for_client": client_data})
        built, summary = await _written_by_ai(session, actor, project, data, runtime)
        info = ReportAi(
            prompt=data.prompt,
            language=data.language or ReportLanguage.EN,
            for_client=client_data,
        )
    else:
        built = (
            await _client_build(
                session, actor, project, data.kind, data.period_start, data.period_end, data.filters
            )
            if report.from_client
            else await builder.build(
                session, actor, project, data.kind, data.period_start, data.period_end, data.filters
            )
        )
        info = _ai_info(report)
        if info and summary:
            # Someone edits the AI's text: it stays marked as such (what it was based on decides
            # who may get it), and its figures stay while it is about the same period.
            info.edited = info.edited or summary != report.summary
            if data.kind == ReportKind.OTHER and (data.period_start, data.period_end) == (
                report.period_start,
                report.period_end,
            ):
                built = ReportContent.model_validate(report.content)
        else:
            info = None
    if not (report.from_client or team_ai or data.prompt or info):
        language = data.language or ReportLanguage.EN
        built.document = await document.build_document(
            session,
            actor,
            project,
            data.kind,
            language,
            data.period_start,
            data.period_end,
            data.filters,
            built,
        )
        title = title or document.default_title(data.kind, language, data.period_kind)
    assert data.period_kind is not None
    report.kind = data.kind.value
    report.title = title or builder.default_title(data.kind, data.period_kind)
    report.reviewed_by = report.reviewed_at = None  # it was another text that was reviewed
    report.period_kind = data.period_kind.value
    report.period_start = data.period_start
    report.period_end = data.period_end
    report.summary = summary
    report.filters = data.filters.model_dump(mode="json", exclude_defaults=True)
    report.content = built.model_dump(mode="json") | (
        {"ai": info.model_dump(mode="json")} if info else {}
    )
    report.ai = (
        {"prompt": data.prompt, "client_data": client_data}
        if native_ai
        else previous_native
        if not data.prompt and data.kind in (ReportKind.OTHER, ReportKind.AI)
        else None
    )
    report.generated_at = datetime.now(UTC)


def _ai_info(report: ProjectReport) -> ReportAi | None:
    saved = (report.content or {}).get("ai")
    return ReportAi.model_validate(saved) if saved else None


async def _written_by_ai(
    session: AsyncSession,
    actor: User,
    project: Project,
    data: ReportSettings,
    runtime: AiRuntime,
) -> tuple[ReportContent, str]:
    """The figures and the text. The person's access was checked by the caller; the project data is
    filtered before the AI provider gets it."""
    if not data.title and "client_data" in data.model_fields_set:
        data = data.model_copy(
            update={
                "title": builder.default_title(data.kind, data.period_kind or PeriodKind.OVERALL)
            }
        )
    limit = 4_000 if "client_data" in data.model_fields_set else 2_000
    if not data.prompt or not data.title or len(data.prompt) > limit:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "An AI summary needs a title and a prompt of at most 2000 characters.",
        )
    if data.for_client:
        _require_client_portal(project)
    facts = await build_facts(
        session,
        actor,
        project,
        (data.period_start, data.period_end),
        for_client=data.for_client,
        max_chars=runtime.settings.ai_max_context_chars,
    )
    if facts.is_empty:
        raise AppError(
            409,
            "REPORT_DATA_INSUFFICIENT",
            "There is no project data for this report in the reporting period.",
        )
    runtime.gate.count(actor.id, runtime.settings)
    await session.commit()  # nothing to save yet: gives the connection back during the long call
    text = await ai_writer.write(
        runtime.settings,
        facts,
        title=data.title,
        period=_period(data.period_start, data.period_end),
        prompt=data.prompt,
        language=data.language or ReportLanguage.EN,
        project_code=project.code,
    )
    await session.refresh(project)
    ensure_writable(project)  # archived or cancelled in the meantime
    return ReportContent(kpis=facts.kpis), text


EVER = (date(2000, 1, 1), date(2100, 1, 1))
AI_ACTION = "project_report.ai_requested"


async def _check_daily_limit(session: AsyncSession, actor: User) -> None:
    used = await session.scalar(
        select(func.count(AuditEvent.id)).where(
            AuditEvent.actor_id == actor.id,
            AuditEvent.action == AI_ACTION,
            AuditEvent.at > datetime.now(UTC) - timedelta(days=1),
        )
    )
    if (used or 0) >= get_settings().ai_reports_per_day:
        raise AppError(
            429, "AI_LIMIT", "You have reached the number of AI reports for today. Try tomorrow."
        )


def _count_ai(session: AsyncSession, actor: User, project: Project, client_data: bool) -> None:
    record_audit(
        session,
        actor,
        AI_ACTION,
        "project",
        project.id,
        project_id=project.id,
        after={"client_data": client_data},
    )


async def _team_ai_build(
    session: AsyncSession,
    actor: User,
    project: Project,
    prompt: str,
    language: ReportLanguage,
    *,
    for_client: bool,
) -> tuple[str, ReportContent]:
    """Type ai: the Borek page, written from this project's data."""
    if not ai.report_enabled():
        raise ai.unavailable()
    await _check_daily_limit(session, actor)
    source = await document.read_project(session, actor, project)
    data = await ai_report.project_facts(session, actor, project, source, for_client=for_client)
    _count_ai(session, actor, project, for_client)
    await session.commit()  # counted even when it fails, and no connection is held while waiting
    result = await ai_report.write(source, prompt, data, language, for_client=for_client)
    await session.refresh(project)
    ensure_writable(project)
    return result


async def _ai_build(
    session: AsyncSession, actor: User, project: Project, prompt: str, *, for_client: bool
) -> tuple[str, ReportContent]:
    """Other (AI): the four other types over the whole project are the data it is written from,
    so a client's report has exactly the limits of the client's other reports."""
    if not ai.enabled():
        raise ai.unavailable()
    await _check_daily_limit(session, actor)
    data: dict[str, Any] = {
        "project": project.name,
        "today": roadmap.today().isoformat(),
        "start_date": project.start_date.isoformat() if project.start_date else None,
        "target_end_date": project.target_end_date.isoformat() if project.target_end_date else None,
    }
    for kind in (
        ReportKind.PROJECT_STATUS,
        ReportKind.TASKS,
        ReportKind.MILESTONES,
        ReportKind.CHANGE_REQUESTS,
    ):
        start, end = (None, None) if kind == ReportKind.PROJECT_STATUS else EVER
        built = (
            await _client_build(session, actor, project, kind, start, end, ReportFilters())
            if for_client
            else await builder.build(session, actor, project, kind, start, end)
        )
        data[kind.value] = built.model_dump(
            mode="json", exclude_defaults=True, exclude={"sections": {"__all__": {"colour"}}}
        )
    _count_ai(session, actor, project, for_client)
    await session.commit()  # counted even when it fails, and no connection is held while waiting
    result = await ai.write(prompt, data)
    await session.refresh(project)
    ensure_writable(project)
    return result


async def _client_build(
    session: AsyncSession,
    actor: User,
    project: Project,
    kind: ReportKind,
    start: date | None,
    end: date | None,
    filters: ReportFilters,
) -> ReportContent:
    """The same types as the team's, from the data the client may see."""
    if kind == ReportKind.PROJECT_STATUS:
        return await client_content.project_status_content(session, project, start, end)
    if kind == ReportKind.CHANGE_REQUESTS:
        assert start is not None and end is not None
        return await builder.change_requests_content(
            session, project.id, start, end, filters, for_client=True
        )
    if kind == ReportKind.TASKS:
        await _check_client_filters(session, project, filters)
    built = await builder.build(session, actor, project, kind, start, end, filters)
    # Hidden milestones never enter the stored report: the people it is sent to read that one.
    return await client_view(session, project, kind, built)


async def _assignees(session: AsyncSession, project_id: uuid.UUID) -> list[User]:
    """People with an active task in the project: the names the task list shows."""
    with_tasks = select(Task.assignee_id).where(
        Task.project_id == project_id, Task.archived_at.is_(None), Task.assignee_id.is_not(None)
    )
    return list(
        await session.scalars(
            select(User).where(User.id.in_(with_tasks)).order_by(User.name, User.id)
        )
    )


async def _check_client_filters(
    session: AsyncSession, project: Project, filters: ReportFilters
) -> None:
    """A filter is written on the report by name, so a client may only name people who are on the
    task list anyway, and no sprint (the portal has none)."""
    known = {u.id for u in await _assignees(session, project.id)}
    if filters.sprint_id is not None or not set(filters.assignee_ids) <= known:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "The request is not valid.",
            [{"field": "filters", "issue": "unknown", "message": "Unknown filter value."}],
        )


async def generate(
    session: AsyncSession,
    actor: User,
    project: Project,
    data: ReportSettings,
    runtime: AiRuntime,
    *,
    from_client: bool = False,
) -> ProjectReport:
    if from_client and data.kind in (ReportKind.STEERING, ReportKind.AI):
        raise AppError(
            422, "REPORT_TYPE_NOT_AVAILABLE", "This report type is only for the project team."
        )
    if data.kind == ReportKind.AI:
        with runtime.gate.enter(actor.id, runtime.settings):  # one at a time: a double click
            return await _create(session, actor, project, data, runtime)
    if data.prompt and not runtime.settings.ai_configured and not ai.enabled() and data.title:
        runtime.ensure_configured()
    if not data.prompt or not runtime.settings.ai_configured:
        return await _create(session, actor, project, data, runtime, from_client=from_client)
    runtime.ensure_configured()
    with runtime.gate.enter(actor.id, runtime.settings):
        repeated = await _same_request(session, actor, project, data)
        return repeated or await _create(
            session, actor, project, data, runtime, from_client=from_client
        )


def _request_key(actor: User, project: Project, data: ReportSettings) -> str:
    request = [str(actor.id), str(project.id), data.model_dump(mode="json")]
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()


async def _same_request(
    session: AsyncSession, actor: User, project: Project, data: ReportSettings
) -> ProjectReport | None:
    return await session.scalar(
        select(ProjectReport)
        .where(
            ProjectReport.project_id == project.id,
            ProjectReport.prepared_by == actor.id,
            ProjectReport.archived_at.is_(None),
            ProjectReport.generated_at >= datetime.now(UTC) - REPEAT_WINDOW,
            ProjectReport.content["request_key"].astext == _request_key(actor, project, data),
        )
        .limit(1)
    )


async def _create(
    session: AsyncSession,
    actor: User,
    project: Project,
    data: ReportSettings,
    runtime: AiRuntime,
    *,
    from_client: bool = False,
) -> ProjectReport:
    report = ProjectReport(project_id=project.id, prepared_by=actor.id, from_client=from_client)
    await _apply(session, actor, report, project, data, runtime)
    if data.prompt and runtime.settings.ai_configured and data.kind == ReportKind.OTHER:
        # Another worker process may have written the same report meanwhile: the lock lasts until
        # the commit, so only one of them is saved.
        key = _request_key(actor, project, data)
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
        if repeated := await _same_request(session, actor, project, data):
            return repeated
        report.content = report.content | {"request_key": key}
    session.add(report)
    await session.flush()
    record_audit(
        session,
        actor,
        "project_report.generated",
        "project_report",
        report.id,
        project_id=project.id,
        after=_audited(report),
    )
    await session.commit()
    await session.refresh(report)
    return report


async def edit(
    session: AsyncSession,
    actor: User,
    project: Project,
    report: ProjectReport,
    data: ReportSettings,
    version: int,
    runtime: AiRuntime,
) -> ProjectReport:
    """Edit report: new settings, data generated again now (same report, prepared by the
    editor). Not while it is shared."""
    if version != report.version:
        raise _conflict()
    if report.shared_with:
        raise AppError(
            409,
            "REPORT_SHARED",
            "This report is shared. Stop sharing it before you change it, or generate a new one.",
        )
    if report.from_client and data.kind in (ReportKind.STEERING, ReportKind.AI):
        raise AppError(
            422, "REPORT_TYPE_NOT_AVAILABLE", "This report type is only for the project team."
        )
    if data.prompt and (runtime.settings.ai_configured or data.kind == ReportKind.AI):
        if data.kind != ReportKind.AI:
            runtime.ensure_configured()
        with runtime.gate.enter(actor.id, runtime.settings):
            await _apply(session, actor, report, project, data, runtime)
    else:
        await _apply(session, actor, report, project, data, runtime)
    report.prepared_by = actor.id
    record_audit(
        session,
        actor,
        "project_report.updated",
        "project_report",
        report.id,
        project_id=project.id,
        after=_audited(report),
    )
    await _commit(session)
    await session.refresh(report)
    return report


def _audited(report: ProjectReport) -> dict[str, Any]:
    ai = _ai_info(report)
    return {"kind": report.kind, "title": report.title} | (
        {"ai": True, "for_client": ai.for_client} if ai else {}
    )


def _require_client_portal(project: Project) -> None:
    if project.project_type != "external" or project.client_organisation_id is None:
        raise AppError(
            409,
            "NO_CLIENT_PORTAL",
            "Only external projects with a client can share reports with the client portal.",
        )


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except StaleDataError:
        await session.rollback()
        raise _conflict() from None


async def share(
    session: AsyncSession,
    actor: User,
    project: Project,
    report: ProjectReport,
    audiences: Sequence[Audience],
    version: int,
) -> ProjectReport:
    """Set who can view it (the full list). Newly added audiences are notified."""
    if version != report.version:
        raise _conflict()
    wanted = sorted({a.value for a in audiences})
    if Audience.CLIENT.value in wanted:
        _require_client_portal(project)
        ai = _ai_info(report)
        if ai and not ai.for_client:
            # Free text can not be filtered when the client opens it, unlike tables and figures.
            raise AppError(
                409,
                "AI_REPORT_INTERNAL",
                "This report was written from internal project data. Generate it for the client "
                "to share it with the client portal.",
            )
    if Audience.CLIENT.value in wanted and report.kind == ReportKind.STEERING.value:
        raise AppError(
            409, "INTERNAL_DATA", "A Steering summary is internal and cannot go to the client."
        )
    if Audience.CLIENT.value in wanted and report.ai and not report.ai["client_data"]:
        raise AppError(
            409,
            "INTERNAL_DATA",
            "This report was written from internal data. Generate it again with only the data "
            "the client may see before you share it with the client.",
        )
    added = set(wanted) - set(report.shared_with)
    if wanted == sorted(report.shared_with):
        return report
    if report.from_client and added:
        reachable = await _reachable(session, project)
        if not all(reachable[Audience(a)] for a in added):
            raise AppError(
                409,
                "NO_RECIPIENT",
                "Nobody has this role on the project at the moment. Choose another recipient.",
            )
    report.shared_with = wanted
    report.shared_at = datetime.now(UTC)
    report.shared_by = actor.id
    record_audit(
        session,
        actor,
        "project_report.shared",
        "project_report",
        report.id,
        project_id=project.id,
        after={"shared_with": wanted},
    )
    recipients: list[uuid.UUID] = []
    if Audience.PROJECT_MANAGER.value in added:
        recipients += await project_leads(session, project.id)
    if Audience.ACCOUNT_MANAGER.value in added:
        recipients += await account_managers(session, project)
    if Audience.MANAGER.value in added:
        recipients += await managers(session)
    if Audience.CLIENT.value in added:
        recipients += await client_contacts(session, project)
    if recipients:
        await notify(
            session,
            actor,
            "project_report.shared",
            entity_type="project_report",
            entity_id=report.id,
            project_id=project.id,
            params={"title": report.title, "kind": report.kind},
            recipients=[(i, "reports") for i in dict.fromkeys(recipients)],
        )
    await _commit(session)
    await session.refresh(report)
    return report


async def review(
    session: AsyncSession, actor: User, report: ProjectReport, version: int
) -> ProjectReport:
    """The person read this AI report and puts their name under it."""
    if version != report.version:
        raise _conflict()
    if not _is_ai(report):
        raise AppError(409, "NOT_AN_AI_REPORT", "Only a report written by AI is reviewed.")
    report.reviewed_by = actor.id
    report.reviewed_at = datetime.now(UTC)
    record_audit(
        session,
        actor,
        "project_report.reviewed",
        "project_report",
        report.id,
        project_id=report.project_id,
    )
    await _commit(session)
    await session.refresh(report)
    return report


def _is_ai(report: ProjectReport) -> bool:
    return report.ai is not None or _ai_info(report) is not None


async def _reachable(session: AsyncSession, project: Project) -> dict[Audience, bool]:
    """Per role a client can send to: whether an active person has it on this project."""
    people = {
        Audience.PROJECT_MANAGER: await project_leads(session, project.id),
        Audience.ACCOUNT_MANAGER: await account_managers(session, project),
        Audience.MANAGER: await managers(session),
    }
    everyone = {i for ids in people.values() for i in ids}
    active = set(
        await session.scalars(
            select(User.id).where(User.id.in_(everyone), User.is_active.is_(True))
        )
    )
    return {role: bool(active & set(ids)) for role, ids in people.items()}


async def archive(
    session: AsyncSession, actor: User, report: ProjectReport, version: int | None = None
) -> None:
    """Delete = archive: hidden everywhere (also for the audiences it was shared with)."""
    if report.archived_at is None:
        report.archived_at = datetime.now(UTC)
        record_audit(
            session,
            actor,
            "project_report.archived",
            "project_report",
            report.id,
            project_id=report.project_id,
        )
        await _commit(session)


# --- output -----------------------------------------------------------------------------------


async def _people(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, User]:
    if not ids:
        return {}
    return {u.id: u for u in await session.scalars(select(User).where(User.id.in_(ids)))}


def _brief(user: User) -> PersonBrief:
    return PersonBrief(id=user.id, name=user.name, email=user.email)


async def briefs(session: AsyncSession, reports: list[ProjectReport]) -> list[ReportBrief]:
    people = await _people(
        session,
        {r.prepared_by for r in reports}
        | {r.shared_by for r in reports if r.shared_by}
        | {r.reviewed_by for r in reports if r.reviewed_by},
    )
    return [
        ReportBrief(
            id=r.id,
            project_id=r.project_id,
            kind=ReportKind(r.kind),
            title=r.title,
            period_kind=PeriodKind(r.period_kind),
            period_start=r.period_start,
            period_end=r.period_end,
            prepared_by=_brief(people[r.prepared_by]),
            from_client=r.from_client,
            generated_at=r.generated_at,
            shared_with=[Audience(a) for a in r.shared_with],
            shared_at=r.shared_at,
            shared_by=_brief(people[r.shared_by]) if r.shared_by else None,
            written_by_ai=_is_ai(r),
            reviewed_by=_brief(people[r.reviewed_by]) if r.reviewed_by else None,
            reviewed_at=r.reviewed_at,
            version=r.version,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in reports
    ]


async def client_name(session: AsyncSession, project: Project) -> str | None:
    if project.client_organisation_id is None:
        return None
    organisation = await session.get(Organisation, project.client_organisation_id)
    return organisation.name if organisation else None


async def report_out(session: AsyncSession, report: ProjectReport, project: Project) -> ReportOut:
    brief = (await briefs(session, [report]))[0]
    info = _ai_info(report)
    return ReportOut(
        **brief.model_dump(),
        project_name=project.name,
        project_code=project.code,
        client_name=await client_name(session, project),
        summary=report.summary,
        prompt=None
        if report.from_client
        else (report.ai["prompt"] if report.ai else info.prompt if info else None),
        client_data=False
        if report.kind == ReportKind.STEERING.value
        else report.ai["client_data"]
        if report.ai
        else (info.for_client if info else True),
        filters=ReportFilters.model_validate(report.filters or {}),
        content=ReportContent.model_validate(report.content),
        ai=None if report.from_client else info,
    )


async def pages(session: AsyncSession, report: ProjectReport, project: Project) -> ReportPages:
    """The report on the Borek A4 pages, as the project team reads it: the preview draws these
    pages and the PDF is painted from them."""
    out = await report_out(session, report, project)
    page = document.page_of(
        report,
        out.content,
        project_name=project.name,
        client_name=out.client_name,
        prompt=out.prompt,
        reviewer=out.reviewed_by.name if out.reviewed_by else None,
    )
    placed = borek_page.layout(page)
    return ReportPages(
        width=borek_page.PAGE_WIDTH, height=borek_page.PAGE_HEIGHT, pages=placed, document=page
    )


def _period(start: date | None, end: date | None) -> str:
    if start is None or end is None:
        return "Overall"
    return f"{start:%d.%m.%Y} - {end:%d.%m.%Y}"


def period_text(report: ProjectReport) -> str:
    return _period(report.period_start, report.period_end)


# --- client portal ----------------------------------------------------------------------------

# Sections of a Project status report that stay inside Borek: the risk register with its owners
# and the client's own status and the management attention items.
INTERNAL_SECTIONS = frozenset({"risks", "client"})


def _client_section(section: ReportSection) -> ReportSection:
    """One section as a client reads it. The health reason is an internal assessment, and the
    schedule table lists every phase and milestone, including those not shared with the client:
    the client keeps the figures (progress, planned, late) but not the names."""
    if section.key == "overall":
        return section.model_copy(
            update={"facts": [f for f in section.facts if f.label != "Reason"]}
        )
    if section.key == "schedule":
        # The late count includes milestones the client may not see: only the progress figures stay.
        return section.model_copy(
            update={
                "table": None,
                "facts": [f for f in section.facts if f.label != "Late milestones"],
            }
        )
    return section


def _milestone_code(row: list[str]) -> str:
    return row[0].split(" · ", 1)[0]


def _client_milestones(
    content: ReportContent, visible_codes: set[str], visible_phases: set[str]
) -> ReportContent:
    """Rows of milestones the client may see today (the report is a snapshot, visibility is
    read now). A milestone under a phase the client may not see moves to a neutral table, so
    neither the phase nor its name reaches the client. The tiles are counted again."""
    tables: list[Table] = []
    neutral: list[list[str]] = []
    columns: list[str] = []
    for table in content.tables:
        columns = columns or table.columns
        kept = [r for r in table.rows if _milestone_code(r) in visible_codes]
        phase_id = table.key.removeprefix("phase:") if table.key.startswith("phase:") else None
        if phase_id is not None and phase_id in visible_phases:
            tables.append(table.model_copy(update={"rows": kept, "total_rows": len(kept)}))
        else:
            neutral += kept
    if neutral or not tables:
        tables.append(
            Table(
                key="milestones",
                heading="Milestones",
                columns=columns or ["Milestone"],
                rows=neutral,
                total_rows=len(neutral),
            )
        )
    every = [r for t in tables for r in t.rows]
    kpis = milestone_kpis(every, columns) if columns else []
    return content.model_copy(update={"tables": tables, "kpis": kpis})


async def client_view(
    session: AsyncSession, project: Project, kind: ReportKind, content: ReportContent
) -> ReportContent:
    """What a client may read of a report, worked out when it is read (never baked in when the
    report was made): without internal sections, and with only the milestones and phases that are
    client-visible now. A Tasks report shows the same task list as the team's, with status and
    assignee. The stored report stays whole."""
    content = content.model_copy(
        update={
            "document": None,  # the team's page: health, decisions, hidden milestones
            "sections": [
                _client_section(s) for s in content.sections if s.key not in INTERNAL_SECTIONS
            ],
        }
    )
    if kind == ReportKind.MILESTONES:
        plan = await roadmap.build_roadmap(session, project.id)
        codes = {m.code for m in plan.milestones if m.client_visible}
        phases = {str(phase.id) for phase, _, _ in plan.phases if phase.client_visible}
        return _client_milestones(content, codes, phases)
    return content


def _readable_by_client(user: User) -> Any:
    """Shared with the client portal, or made by this client."""
    return (
        ProjectReport.shared_with.contains([Audience.CLIENT.value])
        | (ProjectReport.prepared_by == user.id)
    ) & ProjectReport.archived_at.is_(None)


async def generate_for_client(
    session: AsyncSession, user: User, project: Project, data: ReportSettings, runtime: AiRuntime
) -> ProjectReport:
    """A client's own report, written by the AI only from what the portal shows them. The other
    types and manual text for clients are Final Changes 5 and not available yet."""
    assert is_client(user)
    if data.kind != ReportKind.OTHER or not data.prompt:
        raise AppError(
            422,
            "REPORT_TYPE_NOT_AVAILABLE",
            "Only a report of type other with a prompt can be generated here.",
        )
    ensure_writable(project)
    return await generate(
        session,
        user,
        project,
        data.model_copy(update={"for_client": True}),
        runtime,
        from_client=True,
    )


async def client_reports(
    session: AsyncSession, user: User, project: Project
) -> list[ClientReportBrief]:
    reports = list(
        await session.scalars(
            select(ProjectReport)
            .where(ProjectReport.project_id == project.id, _readable_by_client(user))
            .order_by(
                func.coalesce(ProjectReport.shared_at, ProjectReport.created_at).desc(),
                ProjectReport.id,
            )
        )
    )
    people = await _people(session, {r.prepared_by for r in reports})
    return [
        ClientReportBrief(
            id=r.id,
            kind=ReportKind(r.kind),
            title=r.title,
            period_kind=PeriodKind(r.period_kind),
            period_start=r.period_start,
            period_end=r.period_end,
            prepared_by=people[r.prepared_by].name,
            shared_at=r.shared_at,
        )
        for r in reports
    ]


async def client_report(
    session: AsyncSession, user: User, project: Project, report_id: uuid.UUID
) -> tuple[ProjectReport, ClientReportDetail]:
    report = await session.scalar(
        select(ProjectReport).where(
            ProjectReport.id == report_id,
            ProjectReport.project_id == project.id,
            _readable_by_client(user),
        )
    )
    if report is None:
        raise not_found()
    preparer = await session.get(User, report.prepared_by)
    assert preparer is not None
    content = ReportContent.model_validate(report.content)
    language = content.document.language if content.document else ReportLanguage.EN
    content = await client_view(session, project, ReportKind(report.kind), content)
    if report.kind == ReportKind.AI.value and report.ai:
        reviewer = await session.get(User, report.reviewed_by) if report.reviewed_by else None
        note = document.review_note(
            report.ai["prompt"], reviewer.name if reviewer else None, language
        )
        content.written.append(WrittenSection(heading="", text=note))
    return report, ClientReportDetail(
        id=report.id,
        kind=ReportKind(report.kind),
        title=report.title,
        period_kind=PeriodKind(report.period_kind),
        period_start=report.period_start,
        period_end=report.period_end,
        prepared_by=preparer.name,
        shared_at=report.shared_at,
        project_name=project.name,
        client_name=await client_name(session, project),
        summary=report.summary,
        content=content,
        generated_at=report.generated_at,
        written_by_ai=report.prepared_by == user.id and _ai_info(report) is not None,
    )


# --- reports a client makes -------------------------------------------------------------------


def _own(user: User, project: Project) -> Any:
    return and_(
        ProjectReport.project_id == project.id,
        ProjectReport.from_client.is_(True),
        ProjectReport.prepared_by == user.id,
        ProjectReport.archived_at.is_(None),
    )


async def own_reports(session: AsyncSession, user: User, project: Project) -> list[ProjectReport]:
    """The client's own reports, drafts and sent ones, newest first."""
    return list(
        await session.scalars(
            select(ProjectReport)
            .where(_own(user, project))
            .order_by(ProjectReport.created_at.desc(), ProjectReport.id)
        )
    )


async def own_report(
    session: AsyncSession, user: User, project: Project, report_id: uuid.UUID
) -> ProjectReport:
    report = await session.scalar(
        select(ProjectReport).where(_own(user, project), ProjectReport.id == report_id)
    )
    if report is None:
        raise not_found()
    return report


async def own_content(
    session: AsyncSession, project: Project, report: ProjectReport
) -> ReportContent:
    """The author's view: the stored report without phases and milestones that were hidden from
    the client since."""
    content = ReportContent.model_validate(report.content)
    if report.kind == ReportKind.MILESTONES.value:
        return await client_view(session, project, ReportKind.MILESTONES, content)
    if report.kind != ReportKind.PROJECT_STATUS.value:
        return content
    plan = await roadmap.build_roadmap(session, project.id)
    codes = {m.code for m in plan.milestones if m.client_visible}
    phases = {phase.name for phase, _, _ in plan.phases if phase.client_visible}
    sections = []
    for section in content.sections:
        if section.key == "schedule" and section.table is not None:
            rows = [
                r for r in section.table.rows if r[0] in phases or r[0].split(" ", 1)[0] in codes
            ]
            table = section.table.model_copy(update={"rows": rows}) if rows else None
            section = section.model_copy(update={"table": table})
        sections.append(section)
    return content.model_copy(update={"sections": sections})


async def own_report_out(
    session: AsyncSession, report: ProjectReport, project: Project
) -> ReportOut:
    out = await report_out(session, report, project)
    info = _ai_info(report)
    return out.model_copy(
        update={
            "content": await own_content(session, project, report),
            "ai": info,
            "prompt": report.ai["prompt"] if report.ai else info.prompt if info else None,
        }
    )


async def client_options(session: AsyncSession, project: Project) -> ClientReportOptions:
    statuses = await session.scalars(
        select(WorkflowStatus)
        .where(WorkflowStatus.project_id == project.id)
        .order_by(WorkflowStatus.position)
    )
    reachable = await _reachable(session, project)
    return ClientReportOptions(
        statuses=[ReportChoice(id=s.id, name=s.name) for s in statuses],
        assignees=[
            ReportChoice(id=u.id, name=u.name) for u in await _assignees(session, project.id)
        ],
        recipients=[role for role, found in reachable.items() if found],
        ai=ai.enabled() or get_settings().ai_configured,
    )
