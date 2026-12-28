"""Generate, edit, share and archive project reports; who may read which.

Staff: people who write status reports (project leads, Managers, the client's Account Manager)
generate, edit and share. Project leads and Managers read every report of the project; an
Account Manager reads the ones shared with the Account Manager and their own. Clients read the
ones shared with the client portal (app/client) and the ones they made themselves; staff do not see
a client's own report until it is shared. Developers do not see generated reports.
A shared report cannot be edited (what people were given stays as it is): unshare it first.

A report of type other can be written by the AI from a prompt (ai_context, ai_writer). It is saved
only when the whole text is there and is then a draft like any other.
"""

import hashlib
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.audit.service import record_audit
from app.auth.permissions import (
    client_condition,
    is_account_manager,
    is_client,
    sees_all_projects,
)
from app.core.errors import AppError
from app.milestones import service as roadmap
from app.notifications.service import account_managers, client_contacts, managers, notify
from app.organisations.models import Organisation
from app.organisations.schemas import PersonBrief
from app.portfolio_health.report_schemas import ReportSection
from app.project_reports import ai_writer
from app.project_reports import content as builder
from app.project_reports.ai_context import build_facts
from app.project_reports.ai_writer import AiRuntime
from app.project_reports.content import milestone_kpis
from app.project_reports.models import Audience, PeriodKind, ProjectReport, ReportKind
from app.project_reports.schemas import (
    ClientReportBrief,
    ClientReportDetail,
    ReportAi,
    ReportBrief,
    ReportContent,
    ReportFilters,
    ReportLanguage,
    ReportOut,
    ReportSettings,
    Table,
)
from app.projects.membership import lead_rights_in
from app.projects.models import Project
from app.projects.service import ensure_writable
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


async def _sees_all(session: AsyncSession, user: User, project_id: uuid.UUID) -> bool:
    return sees_all_projects(user) or await lead_rights_in(session, user, project_id)


def _readable_by(user: User) -> Any:
    """Extra condition for an Account Manager (callers handle leads and Managers)."""
    return (ProjectReport.prepared_by == user.id) | ProjectReport.shared_with.contains(
        [Audience.ACCOUNT_MANAGER.value]
    )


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
        _not_a_clients_draft(),
    ]
    if not await _sees_all(session, user, project_id):
        conditions.append(_readable_by(user))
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
            _not_a_clients_draft(),
        )
    )
    if report is None:
        raise not_found()
    if not await _sees_all(session, user, project_id) and not (
        is_account_manager(user)
        and (report.prepared_by == user.id or Audience.ACCOUNT_MANAGER.value in report.shared_with)
    ):
        raise not_found()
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
    summary, ai = data.summary, None
    if data.prompt:
        built, summary = await _written_by_ai(session, actor, project, data, runtime)
        ai = ReportAi(
            prompt=data.prompt,
            language=data.language or ReportLanguage.EN,
            for_client=data.for_client,
        )
    else:
        built = await builder.build(
            session, actor, project, data.kind, data.period_start, data.period_end, data.filters
        )
        ai = _ai_info(report)
        if ai and summary:
            # Someone edits the AI's text: it stays marked as such (what it was based on decides
            # who may get it), and its figures stay while it is about the same period.
            ai.edited = ai.edited or summary != report.summary
            if data.kind == ReportKind.OTHER and (data.period_start, data.period_end) == (
                report.period_start,
                report.period_end,
            ):
                built = ReportContent.model_validate(report.content)
        else:
            ai = None
    report.kind = data.kind.value
    report.title = data.title or builder.default_title(data.kind, data.period_kind)
    report.period_kind = data.period_kind.value
    report.period_start = data.period_start
    report.period_end = data.period_end
    report.summary = summary
    report.filters = data.filters.model_dump(mode="json", exclude_defaults=True)
    report.content = built.model_dump(mode="json") | (
        {"ai": ai.model_dump(mode="json")} if ai else {}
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
    assert data.prompt and data.title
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


async def generate(
    session: AsyncSession, actor: User, project: Project, data: ReportSettings, runtime: AiRuntime
) -> ProjectReport:
    if not data.prompt:
        return await _create(session, actor, project, data, runtime)
    runtime.ensure_configured()
    with runtime.gate.enter(actor.id, runtime.settings):
        repeated = await _same_request(session, actor, project, data)
        return repeated or await _create(session, actor, project, data, runtime)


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
    session: AsyncSession, actor: User, project: Project, data: ReportSettings, runtime: AiRuntime
) -> ProjectReport:
    report = ProjectReport(project_id=project.id, prepared_by=actor.id)
    await _apply(session, actor, report, project, data, runtime)
    if data.prompt:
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
    if data.prompt:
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
    audiences: list[Audience],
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
    added = set(wanted) - set(report.shared_with)
    if wanted == sorted(report.shared_with):
        return report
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
        {r.prepared_by for r in reports} | {r.shared_by for r in reports if r.shared_by},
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
            generated_at=r.generated_at,
            shared_with=[Audience(a) for a in r.shared_with],
            shared_at=r.shared_at,
            shared_by=_brief(people[r.shared_by]) if r.shared_by else None,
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
    return ReportOut(
        **brief.model_dump(),
        project_name=project.name,
        project_code=project.code,
        client_name=await client_name(session, project),
        summary=report.summary,
        filters=ReportFilters.model_validate(report.filters or {}),
        content=ReportContent.model_validate(report.content),
        ai=_ai_info(report),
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
    report was made): without internal sections, staff and task details, and with only the
    milestones and phases that are client-visible now. The stored report stays whole."""
    content = content.model_copy(
        update={
            "sections": [
                _client_section(s) for s in content.sections if s.key not in INTERNAL_SECTIONS
            ]
        }
    )
    if kind == ReportKind.TASKS:
        # Counts only: task titles, statuses, assignees and the filters that name people are
        # internal. The tiles and the status distribution are aggregates.
        return content.model_copy(update={"tables": [], "facts": []})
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
        session, user, project, data.model_copy(update={"for_client": True}), runtime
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
        content=await client_view(
            session, project, ReportKind(report.kind), ReportContent.model_validate(report.content)
        ),
        generated_at=report.generated_at,
        written_by_ai=report.prepared_by == user.id and _ai_info(report) is not None,
    )
