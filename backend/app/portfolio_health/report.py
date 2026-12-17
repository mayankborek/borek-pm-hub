"""The Project Health report of one project (CR 5): built once from the same figures as the
portfolio overview (`overview.portfolio_health`), plus the lists the six sections show."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.attention.models import AttentionItem, AttentionState
from app.change_requests.models import ChangeRequest, ChangeRequestStatus
from app.common.enums import StatusCategory
from app.core.errors import AppError
from app.milestones import service as milestones
from app.organisations.schemas import PersonBrief
from app.portfolio_health import overview, pdf
from app.portfolio_health.report_schemas import (
    ProjectHealthReportOut,
    Rag,
    ReportAttentionItem,
    ReportChangeRequest,
    ReportClient,
    ReportDelivery,
    ReportOverall,
    ReportRiskItem,
    ReportRisks,
    ReportSchedule,
    ReportScope,
    RiskKind,
)
from app.portfolio_health.report_sections import sections as report_sections
from app.portfolio_health.schemas import HealthLevel, HealthMilestone, HealthPhase, ProjectHealthRow
from app.projects.models import Project
from app.registers.models import RegisterItem, RegisterKind
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User

TOP = 5
RAG_OF = {
    HealthLevel.ON_TRACK: Rag.GREEN,
    HealthLevel.NEEDS_ATTENTION: Rag.AMBER,
    HealthLevel.NEEDS_INTERVENTION: Rag.RED,
}
OPEN_CR = (ChangeRequestStatus.PENDING.value, ChangeRequestStatus.IN_REVIEW.value)
OPEN_RISK = ("open", "mitigating")
OPEN_ISSUE = ("open", "in_progress")
OPEN_ATTENTION = (AttentionState.OPEN.value, AttentionState.COMMUNICATED.value)
LEVEL_SCORE = {"low": 1, "medium": 2, "high": 3}
PRIORITY_SCORE = {"highest": 6, "high": 5, "medium": 4, "low": 3, "lowest": 2}
BLOCKED_TASK_SCORE = 4


def _impact(cr: ChangeRequest) -> str | None:
    if cr.impact_schedule_value is None:
        return None
    unit = cr.impact_schedule_unit or "days"
    return f"{cr.impact_schedule_value} {unit}"


async def _people(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, PersonBrief]:
    return await overview._people(session, ids)


async def _risks(session: AsyncSession, project_id: uuid.UUID) -> ReportRisks:
    scored: list[tuple[int, str, ReportRiskItem, uuid.UUID | None]] = []
    for item in await session.scalars(
        select(RegisterItem).where(
            RegisterItem.project_id == project_id,
            RegisterItem.archived_at.is_(None),
            (RegisterItem.kind == RegisterKind.RISK.value) & RegisterItem.status.in_(OPEN_RISK)
            | (RegisterItem.kind == RegisterKind.ISSUE.value) & RegisterItem.status.in_(OPEN_ISSUE),
        )
    ):
        if item.kind == RegisterKind.RISK.value:
            score = LEVEL_SCORE.get(item.probability or "", 1) + LEVEL_SCORE.get(
                item.impact or "", 1
            )
            kind, detail = RiskKind.RISK, item.mitigation
        else:
            score = PRIORITY_SCORE.get(item.priority or "", 4)
            kind, detail = RiskKind.ISSUE, item.description
        row = ReportRiskItem(
            kind=kind, id=item.id, ref=item.code, title=item.title, detail=detail, owner=None
        )
        scored.append((score, item.code, row, item.owner_id))
    blocked = await session.execute(
        select(Task, WorkflowStatus.name)
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .where(
            Task.project_id == project_id,
            Task.archived_at.is_(None),
            WorkflowStatus.category == StatusCategory.BLOCKED.value,
        )
    )
    for task, _status in blocked.all():
        row = ReportRiskItem(
            kind=RiskKind.BLOCKED_TASK,
            id=task.id,
            ref=task.key,
            title=task.title,
            detail=task.blocked_reason,
            owner=None,
        )
        scored.append((BLOCKED_TASK_SCORE, task.key, row, task.assignee_id))
    scored.sort(key=lambda s: (-s[0], s[1]))
    top = scored[:TOP]
    people = await _people(session, {o for *_, o in top if o})
    items = [row.model_copy(update={"owner": people.get(o) if o else None}) for *_, row, o in top]
    return ReportRisks(total_open=len(scored), items=items)


async def project_health_report(
    session: AsyncSession, user: User, project_id: uuid.UUID
) -> ProjectHealthReportOut:
    """404 when the project is not in the user's scope. Archived and cancelled projects work
    too (read-only); they are only left out of the lists."""
    found = await overview.portfolio_health(session, user, only_project=project_id)
    if not found.projects:
        raise AppError(404, "NOT_FOUND", "Project not found.")
    row: ProjectHealthRow = found.projects[0]
    project = await session.get(Project, project_id)
    closed = project is None or project.archived_at is not None or project.status == "cancelled"
    on = milestones.today()

    plan = await milestones.build_roadmap(session, project_id)
    phases = [
        HealthPhase(
            id=p.id,
            name=p.name,
            start_date=p.start_date,
            end_date=p.end_date,
            status=out.status,
            progress=out.progress,
        )
        for p, out, _ in plan.phases
    ]
    upcoming = [m for m in plan.milestones if not m.done]
    next_ms = [
        HealthMilestone(id=m.id, code=m.code, name=m.name, due_date=m.due_date, state=m.state)
        for m in sorted(upcoming, key=lambda m: (m.due_date, m.code))[:3]
    ]

    crs = list(
        await session.scalars(
            select(ChangeRequest)
            .where(ChangeRequest.project_id == project_id, ChangeRequest.status.in_(OPEN_CR))
            .order_by(ChangeRequest.created_at.desc())
        )
    )
    scope = ReportScope(
        open_change_requests=len(crs),
        not_assessed=sum(1 for c in crs if c.impact_schedule_value is None),
        items=[
            ReportChangeRequest(
                id=c.id,
                code=c.code,
                title=c.title,
                status=c.status,
                size=c.size,
                schedule_impact=_impact(c),
            )
            for c in crs[:TOP]
        ],
    )

    attention = list(
        await session.scalars(
            select(AttentionItem)
            .where(
                AttentionItem.project_id == project_id,
                AttentionItem.archived_at.is_(None),
                AttentionItem.state.in_(OPEN_ATTENTION),
            )
            .order_by(AttentionItem.created_at.desc())
        )
    )
    worst = row.health.reasons[0] if row.health.reasons else None
    summary = await _task_totals(session, project_id)
    out = ProjectHealthReportOut(
        project_id=row.project_id,
        code=row.code,
        name=row.name,
        client_organisation=row.client_organisation,
        leads=row.leads,
        project_status=str(row.status.value),
        read_only=closed,
        overall=ReportOverall(
            level=row.health.level,
            rag=RAG_OF[row.health.level],
            reporting_date=on,
            reason=pdf.reason_text(worst) if worst else "On track, nothing to flag.",
            reasons=row.health.reasons,
        ),
        schedule=ReportSchedule(
            overall_progress=row.progress,
            planned_progress=row.planned_progress,
            phases=phases,
            next_milestones=next_ms,
            late_milestones=row.late_milestones,
        ),
        scope=scope,
        delivery=ReportDelivery(
            open=row.tasks.open,
            on_hold=row.tasks.on_hold,
            past_due=row.tasks.past_due,
            completed=summary[1],
            total=summary[0],
        ),
        risks=await _risks(session, project_id),
        client=ReportClient(
            has_client=row.client_organisation is not None,
            status=row.client.status,
            reason=row.client.reason,
            updated_at=row.client.updated_at,
            updated_by=row.client.updated_by,
            stale=row.client.stale,
            blocker_status=row.team.blocker_status,
            blocker_note=row.team.blocker_note,
            attention_open=len(attention),
            attention_items=[
                ReportAttentionItem(id=a.id, text=a.text, item_type=a.item_type, state=a.state)
                for a in attention[:TOP]
            ],
        ),
    )
    out.sections = report_sections(out)
    return out


async def _task_totals(session: AsyncSession, project_id: uuid.UUID) -> tuple[int, int]:
    total, finished = await milestones._project_task_dates(session, project_id)
    return total, len(finished)
