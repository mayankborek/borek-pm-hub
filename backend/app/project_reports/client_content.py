"""The Project status report a client makes in the portal, built only from what the portal shows
them: the health the team published (never the internal assessment), the progress, the phases and
milestones shared with them, their change requests and the task counts. No risks, internal notes,
effort or management items."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.change_requests.models import ChangeRequest, ChangeRequestStatus
from app.client import service as client_service
from app.client.pdf import HEALTH_LABEL
from app.client.schemas import HEALTH_OF_RAG
from app.milestones import service as roadmap
from app.portfolio_health.report_schemas import ReportSection, SectionFact, SectionTable
from app.project_reports import content as builder
from app.project_reports.schemas import Kpi, ReportContent
from app.projects.models import Project
from app.projects.service import task_summaries

HEALTH_COLOUR = {"on_track": "green", "at_risk": "amber", "off_track": "red"}
OPEN_REQUESTS = (ChangeRequestStatus.PENDING.value, ChangeRequestStatus.IN_REVIEW.value)
NEXT_MILESTONES = 3


def _day(value: date) -> str:
    return value.strftime("%d.%m.%Y")


async def _overall(session: AsyncSession, project: Project) -> ReportSection:
    published = await client_service._published_reports(session, [project.id])
    if not published:
        return ReportSection(
            key="overall",
            title="Overall health",
            facts=[SectionFact(label="Health", value="Not reported yet")],
        )
    latest = published[0]
    health = HEALTH_OF_RAG[latest.rag]
    label, colour = HEALTH_LABEL[health], HEALTH_COLOUR[health]
    return ReportSection(
        key="overall",
        title="Overall health",
        colour=colour,
        status=label,
        facts=[
            SectionFact(label="Health", value=label, colour=colour),
            SectionFact(label="Reporting date", value=_day(latest.report_date)),
            SectionFact(label="Latest update", value=latest.summary),
        ],
    )


async def _schedule(session: AsyncSession, project: Project) -> ReportSection:
    plan = await roadmap.build_roadmap(session, project.id)
    progress = await roadmap.project_progress(session, project.id)
    ahead = sorted(
        (m for m in plan.milestones if m.client_visible and not m.done),
        key=lambda m: (m.due_date, m.code),
    )
    rows = [
        [
            phase.name,
            builder.PHASE_STATE[out.status.value],
            "-" if out.progress is None else f"{out.progress}%",
        ]
        for phase, out, _ in plan.phases
        if phase.client_visible
    ] + [
        [
            f"{m.code} {m.name}",
            f"Next milestone ({builder.MILESTONE_STATE[m.state.value]})",
            _day(m.due_date),
        ]
        for m in ahead[:NEXT_MILESTONES]
    ]
    return ReportSection(
        key="schedule",
        title="Schedule",
        facts=[
            SectionFact(
                label="Overall progress",
                value="No progress to show yet" if progress is None else f"{progress}%",
            )
        ],
        table=SectionTable(columns=["Phase / milestone", "Status", "Progress / due"], rows=rows)
        if rows
        else None,
    )


async def _scope(session: AsyncSession, project: Project) -> ReportSection:
    found = list(
        await session.scalars(
            select(ChangeRequest)
            .where(ChangeRequest.project_id == project.id, ChangeRequest.status.in_(OPEN_REQUESTS))
            .order_by(ChangeRequest.created_at.desc(), ChangeRequest.code)
        )
    )
    if not found:
        return ReportSection(key="scope", title="Scope")
    return ReportSection(
        key="scope",
        title="Scope",
        facts=[SectionFact(label="Open change requests", value=str(len(found)))],
        table=SectionTable(
            columns=["Change request", "Status", "Schedule impact"],
            rows=[
                [
                    f"{r.code} {r.title}",
                    builder.CR_STATUS[r.status],
                    builder.impact_text(r.impact_schedule_value, r.impact_schedule_unit)
                    or "Not assessed",
                ]
                for r in found
            ],
        ),
    )


async def _delivery(session: AsyncSession, project: Project) -> ReportSection:
    counts = (await task_summaries(session, [project.id])).get(project.id)
    if counts is None or not counts.total:
        return ReportSection(key="delivery", title="Delivery")
    return ReportSection(
        key="delivery",
        title="Delivery",
        facts=[
            SectionFact(label="Open tasks", value=str(counts.total - counts.completed)),
            SectionFact(label="On hold", value=str(counts.blocked)),
            SectionFact(label="Past due", value=str(counts.overdue)),
            SectionFact(label="Completed", value=f"{counts.completed} of {counts.total}"),
        ],
    )


async def project_status_content(
    session: AsyncSession, project: Project, start: date | None, end: date | None
) -> ReportContent:
    kpis: list[Kpi] = []
    if start is not None and end is not None:
        kpis.append(await builder.completed_this_week(session, project.id, start, end))
    return ReportContent(
        kpis=kpis,
        sections=[
            await _overall(session, project),
            await _schedule(session, project),
            await _scope(session, project),
            await _delivery(session, project),
        ],
    )
