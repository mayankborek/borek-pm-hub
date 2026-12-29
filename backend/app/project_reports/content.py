"""Build the snapshot of a report from the project's current data (one function per type)."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.change_requests.models import OPEN_STATUSES, ChangeRequest
from app.common.enums import ProjectType, StatusCategory
from app.milestones import service as roadmap
from app.portfolio_health import report as health_report
from app.portfolio_health.report_sections import sections as health_sections
from app.project_reports.models import PeriodKind, ReportKind
from app.project_reports.schemas import (
    DistributionItem,
    Fact,
    Kpi,
    MilestoneFilter,
    ReportContent,
    ReportFilters,
    Table,
)
from app.projects.models import Project
from app.sprints.models import Sprint
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User

MAX_ROWS = 2000  # a report is built in memory; the table says how many rows there were

DEFAULT_TITLES = {
    ReportKind.TASKS: "Task report",
    ReportKind.MILESTONES: "Milestone report",
    ReportKind.CHANGE_REQUESTS: "Change request report",
    ReportKind.OTHER: "Custom report",
    ReportKind.STEERING: "Steering summary",
    ReportKind.AI: "AI report",
}
TASK_COLUMNS = ["Task", "Status", "Assignee", "Priority", "Due"]
MILESTONE_STATE = {
    "done": "Done",
    "late": "Late",
    "revised": "Revised",
    "at_risk": "At risk",
    "in_progress": "In progress",
    "planned": "Planned",
}
CR_STATUS = {
    "pending": "Pending",
    "in_review": "In review",
    "waiting_for_client": "Waiting for client",
    "approved": "Accepted",
    "declined": "Declined",
}


def default_title(kind: ReportKind, period_kind: PeriodKind) -> str:
    if kind == ReportKind.PROJECT_STATUS:
        return (
            "Weekly project status report"
            if period_kind == PeriodKind.WEEKLY
            else "Project status report"
        )
    return DEFAULT_TITLES[kind]


def _start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def _after(day: date) -> datetime:
    """Midnight after `day` (UTC): timestamps before it fall on or before that day."""
    return _start(day + timedelta(days=1))


def _iso(value: date | None) -> str:
    return value.isoformat() if value else ""


def _percent(part: int, whole: int) -> str:
    return f"{part * 100 // whole}%" if whole else "-"


def _cut(rows: list[list[str]]) -> tuple[list[list[str]], int]:
    return rows[:MAX_ROWS], len(rows)


def impact_text(value: int | None, unit: str | None) -> str:
    if value is None or unit is None:
        return ""
    name = unit[:-1] if abs(value) == 1 else unit  # 1 day, 3 days
    return f"{value:+d} {name}"


# --- tasks ------------------------------------------------------------------------------------


async def _filter_facts(
    session: AsyncSession, project_id: uuid.UUID, filters: ReportFilters
) -> list[Fact]:
    """What the report was narrowed to, written on the report itself."""
    facts: list[Fact] = []
    if filters.status_ids:
        names = await session.scalars(
            select(WorkflowStatus.name)
            .where(
                WorkflowStatus.project_id == project_id, WorkflowStatus.id.in_(filters.status_ids)
            )
            .order_by(WorkflowStatus.position)
        )
        facts.append(Fact(key="filter_status", label="Status", value=", ".join(names)))
    if filters.assignee_ids or filters.unassigned:
        people = list(
            await session.scalars(
                select(User.name).where(User.id.in_(filters.assignee_ids)).order_by(User.name)
            )
        )
        if filters.unassigned:
            people.append("Unassigned")
        facts.append(Fact(key="filter_assignee", label="Assignee", value=", ".join(people)))
    if filters.sprint_id:
        sprint = await session.get(Sprint, filters.sprint_id)
        facts.append(
            Fact(
                key="filter_sprint",
                label="Sprint",
                value=f"Sprint {sprint.number}" if sprint else "",
            )
        )
    if filters.milestone_states:
        facts.append(
            Fact(
                key="filter_state",
                label="Status",
                value=", ".join(s.value.capitalize() for s in filters.milestone_states),
            )
        )
    if filters.request_statuses:
        facts.append(
            Fact(
                key="filter_status",
                label="Status",
                value=", ".join(CR_STATUS.get(s, s) for s in filters.request_statuses),
            )
        )
    return facts


async def tasks_content(
    session: AsyncSession,
    project_id: uuid.UUID,
    start: date,
    end: date,
    filters: ReportFilters | None = None,
) -> ReportContent:
    """Every active task that existed by the end of the period and was not finished before it
    started, narrowed by the filters (status, assignee, sprint). Status is the current one;
    completed = in a done status now."""
    filters = filters or ReportFilters()
    assignee = User
    statuses = list(
        await session.scalars(
            select(WorkflowStatus)
            .where(WorkflowStatus.project_id == project_id)
            .order_by(WorkflowStatus.position)
        )
    )
    conditions: list[Any] = [
        Task.project_id == project_id,
        Task.archived_at.is_(None),
        Task.created_at < _after(end),
        or_(Task.completed_at.is_(None), Task.completed_at >= _start(start)),
    ]
    if filters.status_ids:
        conditions.append(Task.status_id.in_(filters.status_ids))
    if filters.assignee_ids or filters.unassigned:
        who: list[Any] = []
        if filters.assignee_ids:
            who.append(Task.assignee_id.in_(filters.assignee_ids))
        if filters.unassigned:
            who.append(Task.assignee_id.is_(None))
        conditions.append(or_(*who))
    if filters.sprint_id:
        conditions.append(Task.sprint_id == filters.sprint_id)
    rows = (
        await session.execute(
            select(Task, WorkflowStatus, assignee)
            .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
            .outerjoin(assignee, assignee.id == Task.assignee_id)
            .where(*conditions)
            .order_by(WorkflowStatus.position, Task.created_at, Task.key)
        )
    ).all()
    counts: dict[uuid.UUID, int] = {}
    completed = 0
    overdue = 0
    on = roadmap.today()
    table: list[list[str]] = []
    for task, status, person in rows:
        counts[status.id] = counts.get(status.id, 0) + 1
        finished = status.category == StatusCategory.DONE.value
        if finished:
            completed += 1
        elif task.due_date is not None and task.due_date < on:
            overdue += 1  # the platform's rule: past due and not in a done status
        table.append(
            [
                f"{task.key} · {task.title}",
                status.name,
                person.name if person else "Unassigned",
                task.priority.capitalize(),
                _iso(task.due_date),
            ]
        )
    total = len(rows)
    shown, all_rows = _cut(table)
    return ReportContent(
        kpis=[
            Kpi(key="total", label="Tasks in snapshot", value=str(total)),
            Kpi(key="completed", label="Completed", value=str(completed)),
            Kpi(key="remaining", label="Remaining", value=str(total - completed)),
            Kpi(key="overdue", label="Overdue", value=str(overdue)),
            Kpi(key="completion", label="Completion", value=_percent(completed, total)),
        ],
        distribution=[
            DistributionItem(label=s.name, category=s.category, count=counts.get(s.id, 0))
            for s in statuses
            if not filters.status_ids or s.id in filters.status_ids
        ],
        facts=await _filter_facts(session, project_id, filters),
        tables=[
            Table(
                key="tasks",
                heading="Task detail",
                columns=TASK_COLUMNS,
                rows=shown,
                total_rows=all_rows,
            )
        ],
    )


# --- milestones -------------------------------------------------------------------------------


def _milestone_group(state: str, done: bool, due: date, today: date) -> MilestoneFilter:
    """reached = done; late = not done and past due (or running late); ahead = the rest."""
    if done:
        return MilestoneFilter.REACHED
    if state == "late" or due < today:
        return MilestoneFilter.LATE
    return MilestoneFilter.AHEAD


GROUP_LABEL = {
    MilestoneFilter.REACHED: "Reached",
    MilestoneFilter.AHEAD: "Ahead",
    MilestoneFilter.LATE: "Late",
}
MILESTONE_COLUMNS = [
    "Milestone",
    "Status",
    "Baseline",
    "Forecast",
    "Reached",
    "Deliverable",
    "Linked tasks",
    "Completion",
]
PHASE_STATE = {"not_started": "Not started", "in_progress": "In progress", "completed": "Completed"}
UNPHASED_KEY = "unphased"
PHASE_KEY = "phase:"


def milestone_in_period(
    due: date, baseline: date, reached: date | None, start: date, end: date
) -> bool:
    """Its baseline or current due date is in the period, or it was reached in it."""
    return (
        start <= due <= end
        or start <= baseline <= end
        or (reached is not None and start <= reached <= end)
    )


def _milestone_row(m: Any, baseline: date, reached: date | None, today: date) -> list[str]:
    """One milestone line. Status is the roadmap's own state folded into Reached / Ahead / Late
    (the same words as the report filter); at risk and revised stay visible as a note."""
    group = _milestone_group(m.state.value, m.done, m.due_date, today)
    status = GROUP_LABEL[group]
    if not m.done and m.state.value in ("at_risk", "revised"):
        status += f" ({MILESTONE_STATE[m.state.value]})"
    return [
        f"{m.code} · {m.name}",
        status,
        _iso(baseline),
        _iso(m.due_date),
        _iso(reached),
        m.deliverable or "-",
        f"{m.tasks_done} / {m.tasks_total}" if m.tasks_total else "-",
        f"{m.progress}%" if m.progress is not None else "-",
    ]


def milestone_kpis(rows: list[list[str]], columns: list[str]) -> list[Kpi]:
    """The four tiles, counted from the rows of the report (also used when a client's view
    drops rows, so the tiles never count what the client may not see). Reads both the current
    wording (Reached / Late) and the older one (Done / Late)."""
    status = columns.index("Status") if "Status" in columns else 1
    baseline = columns.index("Baseline") if "Baseline" in columns else 2
    forecast = columns.index("Forecast") if "Forecast" in columns else 3
    words = [r[status].split(" (")[0] for r in rows]
    return [
        Kpi(key="total", label="Milestones", value=str(len(rows))),
        Kpi(key="done", label="Reached", value=str(sum(w in ("Reached", "Done") for w in words))),
        Kpi(key="late", label="Late", value=str(sum(w == "Late" for w in words))),
        Kpi(key="moved", label="Moved", value=str(sum(r[baseline] != r[forecast] for r in rows))),
    ]


async def milestones_content(
    session: AsyncSession,
    project_id: uuid.UUID,
    start: date,
    end: date,
    filters: ReportFilters | None = None,
) -> ReportContent:
    """Phases and their milestones (milestones without a phase in their own table), narrowed to
    those whose baseline or current due date is in the period, or reached in it, and to the
    chosen statuses (reached / ahead / late). Baseline = the date before an approved change
    moved it; forecast = the current date; completion = done linked tasks. Same milestone
    state and numbers as the roadmap."""
    filters = filters or ReportFilters()
    today = roadmap.today()
    plan = await roadmap.build_roadmap(session, project_id)
    ordered: list[tuple[str, str, list[Any]]] = [
        (
            f"{PHASE_KEY}{phase.id}",
            f"{phase.name} · {phase.start_date:%d.%m.%Y} - {phase.end_date:%d.%m.%Y}"
            f" · {PHASE_STATE.get(out.status.value, out.status.value)}"
            + (f" · {out.progress}%" if out.progress is not None else ""),
            members,
        )
        for phase, out, members in plan.phases
    ]
    if plan.unphased:
        ordered.append((UNPHASED_KEY, "Milestones without a phase", plan.unphased))
    tables: list[Table] = []
    every: list[list[str]] = []
    for key, heading, members in ordered:
        rows: list[list[str]] = []
        for m in members:
            baseline = m.original_due_date or m.due_date
            reached = m.completed_at.date() if m.completed_at else None
            group = _milestone_group(m.state.value, m.done, m.due_date, today)
            if filters.milestone_states and group not in filters.milestone_states:
                continue
            if milestone_in_period(m.due_date, baseline, reached, start, end):
                rows.append(_milestone_row(m, baseline, reached, today))
        if rows or key.startswith(PHASE_KEY):
            shown, all_rows = _cut(rows)
            tables.append(
                Table(
                    key=key,
                    heading=heading,
                    columns=MILESTONE_COLUMNS,
                    rows=shown,
                    total_rows=all_rows,
                )
            )
        every += rows
    return ReportContent(
        kpis=milestone_kpis(every, MILESTONE_COLUMNS),
        facts=await _filter_facts(session, project_id, filters),
        tables=tables,
    )


# --- change requests --------------------------------------------------------------------------


def _decision(request: ChangeRequest, people: dict[uuid.UUID, str]) -> str:
    """Who decided and when ("Name · 05.12.2026"); empty while it is open."""
    if request.decided_at is None:
        return ""
    who = people.get(request.decided_by, "") if request.decided_by else ""
    return f"{who} · {request.decided_at:%d.%m.%Y}" if who else f"{request.decided_at:%d.%m.%Y}"


async def change_requests_content(
    session: AsyncSession,
    project_id: uuid.UUID,
    start: date,
    end: date,
    filters: ReportFilters | None = None,
    *,
    for_client: bool = False,
) -> ReportContent:
    """Requests raised or decided in the period, narrowed to the chosen statuses. Each row:
    ID and title, status, who submitted it and when, size, the schedule impact and the decision
    (who and when). Effort stays out (internal); the impact is the one the client sees too.
    `for_client` (a report the client makes) leaves out what the portal does not show either: the
    size and who at Borek decided."""
    filters = filters or ReportFilters()
    project = await session.get(Project, project_id)
    client_project = project is not None and project.project_type == ProjectType.EXTERNAL.value
    in_period = and_(
        ChangeRequest.created_at >= _start(start), ChangeRequest.created_at < _after(end)
    )
    decided = and_(
        ChangeRequest.decided_at >= _start(start), ChangeRequest.decided_at < _after(end)
    )
    conditions: list[Any] = [ChangeRequest.project_id == project_id, or_(in_period, decided)]
    if filters.request_statuses:
        conditions.append(ChangeRequest.status.in_(filters.request_statuses))
    found = list(
        await session.scalars(
            select(ChangeRequest)
            .where(*conditions)
            .order_by(ChangeRequest.created_at, ChangeRequest.code)
        )
    )
    people = {
        u.id: u.name
        for u in await session.scalars(
            select(User).where(
                User.id.in_(
                    {r.submitted_by for r in found} | {r.decided_by for r in found if r.decided_by}
                )
            )
        )
    }
    by_status: dict[str, int] = {}
    for r in found:
        by_status[r.status] = by_status.get(r.status, 0) + 1
    columns = [
        "Request",
        "Status",
        "Submitted by",
        "Submitted",
        "Size",
        "Schedule impact",
        "Decision",
    ]
    rows = [
        [
            f"{r.code} · {r.title}",
            CR_STATUS.get(r.status, r.status),
            people.get(r.submitted_by, ""),
            r.created_at.date().isoformat(),
            (r.size or "").capitalize() or "-",
            (
                impact_text(r.impact_schedule_value, r.impact_schedule_unit)
                if r.shown_to_client or not client_project
                else ""
            )
            or "Not assessed",
            _decision(r, {} if for_client else people),
        ]
        for r in found
    ]
    if for_client:
        size = columns.index("Size")
        columns.pop(size)
        for row in rows:
            row.pop(size)
    shown, all_rows = _cut(rows)
    return ReportContent(
        kpis=[
            Kpi(key="total", label="Change requests", value=str(len(found))),
            Kpi(
                key="open",
                label="Open",
                value=str(sum(by_status.get(s, 0) for s in OPEN_STATUSES)),
            ),
            Kpi(key="approved", label="Accepted", value=str(by_status.get("approved", 0))),
            Kpi(key="declined", label="Declined", value=str(by_status.get("declined", 0))),
        ],
        facts=await _filter_facts(session, project_id, filters),
        tables=[
            Table(
                key="change_requests",
                heading="Change requests",
                columns=columns,
                rows=shown,
                total_rows=all_rows,
            )
        ],
    )


# --- project status ---------------------------------------------------------------------------


async def completed_this_week(
    session: AsyncSession, project_id: uuid.UUID, start: date, end: date
) -> Kpi:
    completed = await session.scalar(
        select(func.count(Task.id)).where(
            Task.project_id == project_id,
            Task.archived_at.is_(None),
            Task.completed_at >= _start(start),
            Task.completed_at < _after(end),
        )
    )
    return Kpi(key="completed_in_period", label="Completed this week", value=str(completed or 0))


async def project_status_content(
    session: AsyncSession, user: User, project: Project, start: date | None, end: date | None
) -> ReportContent:
    """The same six sections as the Project Health report (it is that report's data, today's
    figures: Green / Amber / Red from the one health rule). Weekly adds what was completed that
    week."""
    data = await health_report.project_health_report(session, user, project.id)
    kpis: list[Kpi] = []
    if start is not None and end is not None:
        kpis.append(await completed_this_week(session, project.id, start, end))
    return ReportContent(kpis=kpis, sections=health_sections(data))


async def build(
    session: AsyncSession,
    user: User,
    project: Project,
    kind: ReportKind,
    start: date | None,
    end: date | None,
    filters: ReportFilters | None = None,
) -> ReportContent:
    if kind in (ReportKind.OTHER, ReportKind.STEERING, ReportKind.AI):
        return ReportContent()
    if kind == ReportKind.PROJECT_STATUS:
        return await project_status_content(session, user, project, start, end)
    if kind == ReportKind.MILESTONES:  # without a period: every milestone
        start, end = start or date(2000, 1, 1), end or date(2100, 1, 1)
        return await milestones_content(session, project.id, start, end, filters)
    assert start is not None and end is not None
    if kind == ReportKind.TASKS:
        return await tasks_content(session, project.id, start, end, filters)
    return await change_requests_content(session, project.id, start, end, filters)
