"""The project data an AI-written report is based on: read, filtered and counted here, before
anything is sent to the AI provider.

Two views of a project:
- for a client: only what the client portal itself shows (its own functions decide), so hidden
  phases and milestones, drafts, unsent change request assessments, tasks, risks and blockers are
  never read into it. Of the tasks only the totals.
- for staff: what the person may read in the project (`allowed_in`). A part they may not read is
  left out.

In both: no names of Borek people, no effort, no money, no comments, notes, files or chat. The
period means the same as in the other report types. Totals are counted over everything in the
period, also when the lists are shortened to fit AI_MAX_CONTEXT_CHARS.
"""

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.permissions import Action, is_client
from app.change_requests import service as change_requests
from app.change_requests.models import OPEN_STATUSES, ChangeRequest
from app.client import service as client_service
from app.client.schemas import HEALTH_OF_RAG, ClientChangeRequestOut, ClientMilestoneOut
from app.common.enums import StatusCategory
from app.common.validation import MAX_DATE, MIN_DATE
from app.milestones import service as roadmap
from app.project_reports import content as builder
from app.project_reports.content import impact_text, milestone_in_period
from app.project_reports.schemas import Kpi
from app.projects.models import Project
from app.projects.service import allowed_in
from app.registers.models import IssueStatus, RegisterItem, RegisterKind, RiskStatus
from app.reporting.models import StatusReport
from app.requirements import service as requirements
from app.requirements.models import RequirementStatus
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User

MAX_ITEMS = 80  # per list
MAX_STATUS_REPORTS = 3
SHORT, LONG = 300, 1_000  # characters of a text field
OPEN_REGISTER = (
    RiskStatus.OPEN.value,
    RiskStatus.MITIGATING.value,
    IssueStatus.IN_PROGRESS.value,
)
# Which tasks to keep when the list is too long: what needs attention first.
TASK_ORDER = {
    StatusCategory.BLOCKED.value: 0,
    StatusCategory.IN_PROGRESS.value: 2,
    StatusCategory.TODO.value: 3,
    StatusCategory.DONE.value: 4,
    StatusCategory.BACKLOG.value: 5,
}
OVERDUE = 1


@dataclass
class ProjectFacts:
    data: dict[str, Any]
    kpis: list[Kpi] = field(default_factory=list)  # the same totals, shown on the report

    @property
    def is_empty(self) -> bool:
        """Nothing to report on: no phase, milestone, task, request ... in the period."""
        return not any(part.get("total") for part in self.data.values() if isinstance(part, dict))

    def as_json(self) -> str:
        return _dump(self.data)


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _cut(text: str | None, limit: int = SHORT) -> str | None:
    text = " ".join((text or "").split())
    return (text if len(text) <= limit else text[: limit - 1] + "…") or None


def _day(value: date | datetime | None) -> str | None:
    if value is None:
        return None
    return (value.astimezone(UTC).date() if isinstance(value, datetime) else value).isoformat()


def _item(**fields: Any) -> dict[str, Any]:
    """Without the fields that have no value: shorter, and nothing to misread."""
    return {k: v for k, v in fields.items() if v is not None}


def _part(items: list[dict[str, Any]], **totals: Any) -> dict[str, Any]:
    return {"total": len(items), **totals, "items": items[:MAX_ITEMS]}


def _within(value: date | datetime | None, start: date, end: date) -> bool:
    day = value.astimezone(UTC).date() if isinstance(value, datetime) else value
    return day is not None and start <= day <= end


async def build_facts(
    session: AsyncSession,
    user: User,
    project: Project,
    period: tuple[date | None, date | None],
    *,
    for_client: bool,
    max_chars: int,
) -> ProjectFacts:
    """The caller has checked that the user may generate reports in this project."""
    for_client = for_client or is_client(user)  # a client never gets the staff view
    start, end = period[0] or MIN_DATE, period[1] or MAX_DATE
    facts = ProjectFacts(
        data={
            "project": _item(
                name=project.name,
                code=project.code,
                status=project.status,
                description=_cut(project.description, LONG),
                start_date=_day(project.start_date),
                target_end_date=_day(project.target_end_date),
            ),
            "figures_as_of": roadmap.today().isoformat(),
        }
    )
    if for_client or await allowed_in(session, user, project, Action.PROJECT_VIEW):
        await _plan(session, project, facts, start, end, for_client)
        await _requirements(session, project, facts, start, end, for_client)
        await _status_reports(session, project, facts, start, end)
        if not for_client:
            await _registers(session, project, facts, start, end)
    if for_client or await allowed_in(session, user, project, Action.TASK_VIEW):
        await _tasks(session, project, facts, start, end, for_client)
    if for_client or await allowed_in(session, user, project, Action.CHANGE_REQUEST_VIEW):
        await _change_requests(session, project, facts, start, end, for_client)
    _fit(facts.data, max_chars)
    return facts


async def _plan(
    session: AsyncSession,
    project: Project,
    facts: ProjectFacts,
    start: date,
    end: date,
    for_client: bool,
) -> None:
    phases: list[dict[str, Any]] = []
    milestones: list[ClientMilestoneOut] = []

    def add_phase(phase: Any) -> None:
        if phase.start_date <= end and phase.end_date >= start:
            phases.append(
                _item(
                    name=phase.name,
                    start_date=_day(phase.start_date),
                    end_date=_day(phase.end_date),
                    status=phase.status.value,
                    is_late=phase.is_late,
                    progress_percent=phase.progress,
                )
            )

    if for_client:
        shown = await client_service.roadmap_of(session, project)
        progress = shown.overall_progress
        for shown_phase in shown.phases:
            add_phase(shown_phase)
            milestones += shown_phase.milestones
        milestones += shown.unphased_milestones
    else:
        plan = await roadmap.build_roadmap(session, project.id)
        progress = await roadmap.project_progress(session, project.id)
        for _, out, members in plan.phases:
            add_phase(out)
            milestones += [client_service._client_milestone(m, out.name) for m in members]
        milestones += [client_service._client_milestone(m) for m in plan.unphased]

    found = [
        m
        for m in sorted(milestones, key=lambda m: (m.due_date, m.code))
        if milestone_in_period(
            m.due_date, m.original_due_date or m.due_date, m.completed_on, start, end
        )
    ]
    reached = sum(m.completed_on is not None for m in found)
    late = sum(m.state.value == "late" for m in found)
    facts.data["overall_progress_percent"] = progress
    facts.data["phases"] = _part(phases)
    facts.data["milestones"] = _part(
        [
            _item(
                code=m.code,
                name=m.name,
                phase=m.phase_name,
                state=m.state.value,
                due_date=_day(m.due_date),
                date_before_approved_change=_day(m.original_due_date),
                reached_on=_day(m.completed_on),
                progress_percent=m.progress,
                deliverable=_cut(m.deliverable),
            )
            for m in found
        ],
        reached=reached,
        late=late,
    )
    if progress is not None:
        facts.kpis.append(Kpi(key="progress", label="Overall progress", value=f"{progress}%"))
    if found:
        facts.kpis += [
            Kpi(key="milestones", label="Milestones", value=str(len(found))),
            Kpi(key="milestones_reached", label="Reached", value=str(reached)),
        ]


async def _tasks(
    session: AsyncSession,
    project: Project,
    facts: ProjectFacts,
    start: date,
    end: date,
    for_client: bool,
) -> None:
    """The Tasks report's own numbers and rows, without the assignees."""
    report = await builder.tasks_content(session, project.id, start, end)
    count = {k.key: int(k.value) for k in report.kpis if k.value.isdigit()}
    part: dict[str, Any] = {
        "total": count["total"],
        "completed": count["completed"],
        "remaining": count["remaining"],
        "overdue": count["overdue"],
    }
    if count["total"]:
        facts.kpis += [
            Kpi(key="tasks", label="Tasks", value=str(count["total"])),
            Kpi(key="tasks_completed", label="Completed tasks", value=str(count["completed"])),
        ]
    facts.data["tasks"] = part
    if for_client:
        return
    part["by_status"] = {d.label: d.count for d in report.distribution if d.count}
    category = {d.label: d.category or "" for d in report.distribution}
    today = roadmap.today().isoformat()
    reasons = {
        f"{key} · {title}": reason
        for key, title, reason in (
            await session.execute(
                select(Task.key, Task.title, Task.blocked_reason)
                .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
                .where(
                    Task.project_id == project.id,
                    Task.archived_at.is_(None),
                    WorkflowStatus.category == StatusCategory.BLOCKED.value,
                )
            )
        ).all()
    }
    rows = []
    for title, status, _assignee, priority, due in report.tables[0].rows:
        kind = category.get(status, "")
        overdue = bool(due) and due < today and kind != StatusCategory.DONE.value
        order = TASK_ORDER.get(kind, 3)
        rows.append(
            (
                min(order, OVERDUE) if overdue else order,
                _item(
                    task=title,
                    status=status,
                    priority=priority,
                    due_date=due or None,
                    overdue=overdue or None,
                    blocked_because=_cut(reasons.get(title)),
                ),
            )
        )
    rows.sort(key=lambda r: r[0])
    part["items"] = [row for _, row in rows[:MAX_ITEMS]]


async def _change_requests(
    session: AsyncSession,
    project: Project,
    facts: ProjectFacts,
    start: date,
    end: date,
    for_client: bool,
) -> None:
    """Raised or decided in the period. The schedule and scope impact follow the rule of the Change
    request report: on a client project only once the assessment was sent to the client."""
    rows, _ = await change_requests.list_requests(session, project.id)
    found = [
        r for r in rows if _within(r.created_at, start, end) or _within(r.decided_at, start, end)
    ]
    open_ones = sum(r.status in OPEN_STATUSES for r in found)
    items: list[dict[str, Any]]
    if for_client:
        items = [_request(r) for r in await client_service._requests_out(session, found)]
    else:
        internal = not project.client_organisation_id
        items = [_request(r, assessed=internal or r.shown_to_client) for r in found]
    facts.data["change_requests"] = _part(
        items,
        open=open_ones,
        accepted=sum(r.status == "approved" for r in found),
        declined=sum(r.status == "declined" for r in found),
    )
    if found:
        facts.kpis.append(
            Kpi(key="change_requests", label="Change requests", value=str(len(found)))
        )


def _request(r: ChangeRequest | ClientChangeRequestOut, *, assessed: bool = True) -> dict[str, Any]:
    submitted = r.submitted_at if isinstance(r, ClientChangeRequestOut) else r.created_at
    return _item(
        code=r.code,
        title=r.title,
        status=builder.CR_STATUS.get(r.status, r.status),
        description=_cut(r.description),
        submitted_on=_day(submitted),
        schedule_impact=(
            impact_text(r.impact_schedule_value, r.impact_schedule_unit) or None
            if assessed
            else None
        ),
        scope_impact=_cut(r.impact_scope) if assessed else None,
        decided_on=_day(r.decided_at),
        decision_note=_cut(r.decision_note),
    )


async def _requirements(
    session: AsyncSession,
    project: Project,
    facts: ProjectFacts,
    start: date,
    end: date,
    for_client: bool,
) -> None:
    """Like the tasks: there by the end of the period and not finished before it started. The text
    is always the version the client got; staff also see that a draft exists (title only)."""
    items = []
    for r in await requirements.client_out(
        session, await requirements.client_requirements(session, project.id)
    ):
        first = min(v.published_at for v in (r.current, *r.history) if v.published_at)
        closed = (
            r.current.responded_at
            if r.status in (RequirementStatus.ACCEPTED, RequirementStatus.REJECTED)
            else None
        )
        if _day(first) > _day(end) or (closed and _day(closed) < _day(start)):  # type: ignore[operator]
            continue
        items.append(
            _item(
                code=r.code,
                title=r.title,
                status=r.status.value,
                description=_cut(r.current.description),
                answered_on=_day(r.current.responded_at),
                answer_comment=_cut(r.current.response_comment),
            )
        )
    if not for_client:
        drafts, _ = await requirements.list_requirements(
            session, project.id, RequirementStatus.DRAFT
        )
        items += [
            _item(code=r.code, title=r.title, status=r.status)
            for r in drafts
            if r.created_at.astimezone(UTC).date() <= end
        ]
    facts.data["requirements"] = _part(items)


async def _status_reports(
    session: AsyncSession, project: Project, facts: ProjectFacts, start: date, end: date
) -> None:
    """The newest published ones (the client reads them too): what the project team said about
    health and risks."""
    published: list[StatusReport] = [
        r
        for r in await client_service._published_reports(session, [project.id])
        if start <= r.report_date <= end
    ]
    facts.data["published_status_reports"] = {
        "total": len(published),
        "items": [
            _item(
                date=_day(r.report_date),
                health=HEALTH_OF_RAG[r.rag],
                summary=_cut(r.summary, LONG),
                achievements=_cut(r.achievements, LONG),
                next_steps=_cut(r.next_steps, LONG),
                risks=_cut(r.risks, LONG),
            )
            for r in published[:MAX_STATUS_REPORTS]
        ],
    }


async def _registers(
    session: AsyncSession, project: Project, facts: ProjectFacts, start: date, end: date
) -> None:
    """Risks and issues that are open now and were known by the end of the period; decisions
    taken in it. Internal: never for a client."""
    rows = list(
        await session.scalars(
            select(RegisterItem)
            .where(RegisterItem.project_id == project.id, RegisterItem.archived_at.is_(None))
            .order_by(RegisterItem.code)
        )
    )
    for kind, name in (
        (RegisterKind.RISK, "open_risks"),
        (RegisterKind.ISSUE, "open_issues"),
        (RegisterKind.DECISION, "decisions"),
    ):
        facts.data[name] = _part(
            [
                _item(
                    code=r.code,
                    title=r.title,
                    status=r.status,
                    description=_cut(r.description),
                    probability=r.probability,
                    impact=r.impact,
                    mitigation=_cut(r.mitigation),
                    priority=r.priority,
                    due_date=_day(r.due_date),
                    decided_on=_day(r.decided_on),
                    rationale=_cut(r.rationale),
                )
                for r in rows
                if r.kind == kind.value
                and (
                    _within(r.decided_on, start, end)
                    if kind is RegisterKind.DECISION
                    else r.status in OPEN_REGISTER and r.created_at.astimezone(UTC).date() <= end
                )
            ]
        )


def _fit(data: dict[str, Any], max_chars: int) -> None:
    """Shorten the longest list until the whole fits, and say so where a list is not complete."""
    parts = [p for p in data.values() if isinstance(p, dict) and "items" in p]
    while len(_dump(data)) > max_chars - 1_000:  # room for the notes below
        longest = max(parts, key=lambda p: len(_dump(p["items"])), default=None)
        if longest is None or not longest["items"]:
            break
        longest["items"] = longest["items"][: len(longest["items"]) // 2]
    for part in parts:
        if part["total"] > len(part["items"]):
            part["note"] = f"Only {len(part['items'])} of {part['total']} are listed."
