"""Phases, milestones and the roadmap. Routers check permissions; rules live here.

Nothing about progress is stored. Phase status, milestone state and both progress values are
worked out on every read from the dates, the "done" mark and the linked tasks, so the roadmap
always matches the task board.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.audit.service import record_audit
from app.change_requests.models import OPEN_STATUSES, ChangeRequest, ChangeRequestStatus
from app.common.enums import StatusCategory
from app.core.errors import AppError
from app.milestones.models import Milestone, ProjectPhase
from app.milestones.schemas import (
    LinkedTaskOut,
    MilestoneCreate,
    MilestoneDetailOut,
    MilestoneOut,
    MilestoneState,
    MilestoneUpdate,
    PhaseCreate,
    PhaseOut,
    PhaseStatus,
    PhaseUpdate,
    RoadmapOut,
    RoadmapPhaseOut,
)
from app.notifications import events as notifications
from app.organisations.schemas import PersonBrief
from app.projects.models import Project, ProjectMember
from app.projects.scope import made_from_offer, move_end
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User


def today() -> date:
    return datetime.now(UTC).date()


def _invalid(field: str, issue: str, message: str) -> AppError:
    return AppError(
        422,
        "VALIDATION_ERROR",
        "The request is not valid.",
        [{"field": field, "issue": issue, "message": message}],
    )


def _version_conflict(what: str) -> AppError:
    return AppError(409, "VERSION_CONFLICT", f"The {what} was changed by someone else. Reload.")


def _phase_not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Phase not found.")


def _milestone_not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Milestone not found.")


async def _people(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, PersonBrief]:
    if not ids:
        return {}
    rows = await session.scalars(select(User).where(User.id.in_(ids)))
    return {u.id: PersonBrief(id=u.id, name=u.name, email=u.email) for u in rows}


async def _commit(session: AsyncSession, what: str) -> None:
    try:
        await session.commit()
    except StaleDataError:
        await session.rollback()
        raise _version_conflict(what) from None


MAX_TREND_WEEKS = 104  # two years of weekly points are plenty for the trend bar


# --- computed values ----------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskCounts:
    total: int = 0
    done: int = 0
    started: int = 0  # not in a "to do" status any more (in progress, blocked or done)


def progress_percent(total: int, done: int) -> int | None:
    """Authoritative task-weighted progress. Archived tasks are excluded by callers; every
    remaining task contributes once and only a task in the done category contributes completed."""
    if total <= 0:
        return None
    return max(0, min(100, round(100 * done / total)))


async def _task_counts(
    session: AsyncSession, milestone_ids: list[uuid.UUID]
) -> dict[uuid.UUID, TaskCounts]:
    if not milestone_ids:
        return {}
    rows = await session.execute(
        select(
            Task.milestone_id,
            func.count(Task.id),
            func.count(case((WorkflowStatus.category == StatusCategory.DONE.value, 1))),
            func.count(case((WorkflowStatus.category != StatusCategory.TODO.value, 1))),
        )
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .where(Task.milestone_id.in_(milestone_ids), Task.archived_at.is_(None))
        .group_by(Task.milestone_id)
    )
    return {mid: TaskCounts(total, done, started) for mid, total, done, started in rows.all()}


@dataclass(frozen=True)
class DateChange:
    requested_date: date | None = None
    code: str | None = None


async def _date_changes(
    session: AsyncSession, milestones: list[Milestone], *, for_client: bool
) -> dict[uuid.UUID, DateChange]:
    """Per milestone: the newest open (not decided) request for a new date; else the
    newest approved one. `for_client`: never the date of an assessment not sent to them yet."""
    ids = [m.id for m in milestones]
    if not ids:
        return {}
    rows = await session.scalars(
        select(ChangeRequest)
        .where(
            or_(ChangeRequest.milestone_id.in_(ids), ChangeRequest.client_milestone_id.in_(ids)),
            ChangeRequest.status.in_([*OPEN_STATUSES, ChangeRequestStatus.APPROVED.value]),
        )
        .order_by(ChangeRequest.created_at)
    )
    found: dict[uuid.UUID, DateChange] = {}
    for cr in rows:  # oldest first, so newer ones replace older ones
        milestone_id, new_date = (
            cr.dates_for_client if for_client else (cr.milestone_id, cr.requested_date)
        )
        if milestone_id is None or new_date is None:
            continue
        current = found.get(milestone_id)
        if cr.status != ChangeRequestStatus.APPROVED.value:  # still open
            found[milestone_id] = DateChange(new_date, cr.code)
        elif current is None or current.requested_date is None:
            found[milestone_id] = DateChange(None, cr.code)
    return found


def milestone_state(
    milestone: Milestone, counts: TaskCounts, phase: ProjectPhase | None, on: date
) -> MilestoneState:
    if milestone.completed_at is not None:
        return MilestoneState.DONE
    if milestone.due_date < on:
        return MilestoneState.LATE
    if milestone.original_due_date is not None:
        return MilestoneState.REVISED
    if milestone.at_risk:
        return MilestoneState.AT_RISK
    if counts.started or (phase is not None and phase.start_date <= on):
        return MilestoneState.IN_PROGRESS
    return MilestoneState.PLANNED


def milestone_progress(milestone: Milestone, counts: TaskCounts) -> int | None:
    # A manually reached milestone does not turn an empty or unfinished task set into
    # completed work. Progress is always the share of its eligible tasks.
    return progress_percent(counts.total, counts.done)


async def milestones_out(
    session: AsyncSession, milestones: list[Milestone], *, for_client: bool = False
) -> list[MilestoneOut]:
    """State and progress follow the dates, the "done" mark and the linked tasks. The client's
    roadmap uses this too (CR 9): the same numbers as the PM sees, without the tasks themselves."""
    counts = await _task_counts(session, [m.id for m in milestones])
    phase_ids = {m.phase_id for m in milestones if m.phase_id}
    phases = (
        {
            p.id: p
            for p in await session.scalars(
                select(ProjectPhase).where(ProjectPhase.id.in_(phase_ids))
            )
        }
        if phase_ids
        else {}
    )
    people = await _people(
        session,
        {m.owner_id for m in milestones if m.owner_id}
        | {m.completed_by for m in milestones if m.completed_by},
    )
    changes = await _date_changes(session, milestones, for_client=for_client)
    on = today()
    out = []
    for m in milestones:
        c = counts.get(m.id, TaskCounts())
        out.append(
            MilestoneOut(
                id=m.id,
                project_id=m.project_id,
                phase_id=m.phase_id,
                code=m.code,
                name=m.name,
                description=m.description,
                completion_criteria=m.completion_criteria,
                deliverable=m.deliverable,
                due_date=m.due_date,
                original_due_date=m.original_due_date,
                requested_date=changes.get(m.id, DateChange()).requested_date,
                change_request_code=changes.get(m.id, DateChange()).code,
                owner=people.get(m.owner_id) if m.owner_id else None,
                state=milestone_state(m, c, phases.get(m.phase_id) if m.phase_id else None, on),
                done=m.completed_at is not None,
                completed_at=m.completed_at,
                completed_by=people.get(m.completed_by) if m.completed_by else None,
                auto_completed=m.auto_completed,
                at_risk=m.at_risk,
                client_visible=m.client_visible,
                progress=milestone_progress(m, c),
                tasks_total=c.total,
                tasks_done=c.done,
                version=m.version,
                created_at=m.created_at,
                updated_at=m.updated_at,
            )
        )
    return out


def phase_out(phase: ProjectPhase, milestones: list[MilestoneOut]) -> PhaseOut:
    """`milestones`: the phase's active milestones, already worked out."""
    on = today()
    total = len(milestones)
    done = sum(1 for m in milestones if m.done)
    tasks_total = sum(m.tasks_total for m in milestones)
    tasks_done = sum(m.tasks_done for m in milestones)
    if total and done == total:
        status = PhaseStatus.COMPLETED
    elif (
        phase.start_date <= on
        or done
        or any(m.state is MilestoneState.IN_PROGRESS or m.tasks_done for m in milestones)
    ):
        status = PhaseStatus.IN_PROGRESS
    else:
        status = PhaseStatus.NOT_STARTED
    progress: int | None
    # Phase progress is task-weighted too. Empty phases are intentionally unmeasured;
    # milestone completion flags are scheduling state, not task completion.
    progress = progress_percent(tasks_total, tasks_done)
    return PhaseOut(
        id=phase.id,
        project_id=phase.project_id,
        name=phase.name,
        description=phase.description,
        start_date=phase.start_date,
        end_date=phase.end_date,
        position=phase.position,
        client_visible=phase.client_visible,
        status=status,
        is_late=phase.end_date < on and status is not PhaseStatus.COMPLETED,
        progress=progress,
        milestones_total=total,
        milestones_done=done,
        version=phase.version,
        created_at=phase.created_at,
        updated_at=phase.updated_at,
    )


# --- reading ------------------------------------------------------------------------------------


async def active_phases(session: AsyncSession, project_id: uuid.UUID) -> list[ProjectPhase]:
    rows = await session.scalars(
        select(ProjectPhase)
        .where(ProjectPhase.project_id == project_id, ProjectPhase.archived_at.is_(None))
        .order_by(ProjectPhase.position, ProjectPhase.start_date, ProjectPhase.id)
    )
    return list(rows)


async def active_milestones(session: AsyncSession, project_ids: list[uuid.UUID]) -> list[Milestone]:
    """By due date, then code."""
    if not project_ids:
        return []
    rows = await session.scalars(
        select(Milestone)
        .where(Milestone.project_id.in_(project_ids), Milestone.archived_at.is_(None))
        .order_by(Milestone.due_date, Milestone.code)
    )
    return list(rows)


async def get_phase(
    session: AsyncSession, project_id: uuid.UUID, phase_id: uuid.UUID
) -> ProjectPhase:
    phase = await session.get(ProjectPhase, phase_id)
    if phase is None or phase.project_id != project_id or phase.archived_at is not None:
        raise _phase_not_found()
    return phase


async def get_milestone(
    session: AsyncSession, project_id: uuid.UUID, milestone_id: uuid.UUID
) -> Milestone:
    milestone = await session.get(Milestone, milestone_id)
    if milestone is None or milestone.project_id != project_id or milestone.archived_at is not None:
        raise _milestone_not_found()
    return milestone


@dataclass
class Roadmap:
    phases: list[tuple[ProjectPhase, PhaseOut, list[MilestoneOut]]]
    unphased: list[MilestoneOut]
    milestones: list[MilestoneOut]  # all, by due date


async def build_roadmap(
    session: AsyncSession, project_id: uuid.UUID, *, for_client: bool = False
) -> Roadmap:
    phases = await active_phases(session, project_id)
    milestones = await milestones_out(
        session, await active_milestones(session, [project_id]), for_client=for_client
    )
    active_ids = {p.id for p in phases}
    by_phase: dict[uuid.UUID, list[MilestoneOut]] = defaultdict(list)
    unphased = []
    for m in milestones:
        if m.phase_id is not None and m.phase_id in active_ids:
            by_phase[m.phase_id].append(m)
        else:
            unphased.append(m)
    return Roadmap(
        phases=[(p, phase_out(p, by_phase[p.id]), by_phase[p.id]) for p in phases],
        unphased=unphased,
        milestones=milestones,
    )


# --- project progress (one rule for the PM's views, the portfolio and the client, CR 8) ---------


@dataclass(frozen=True)
class ProgressPoint:
    week_end: date
    percent: int


def overall_progress(milestones: Iterable[MilestoneOut]) -> int | None:
    """Compatibility helper for callers that already have milestone outputs.

    Progress is task-weighted, so milestone percentages must be weighted by their task counts;
    empty milestones contribute neither numerator nor denominator.
    """
    total = sum(m.tasks_total for m in milestones)
    done = sum(m.tasks_done for m in milestones)
    return progress_percent(total, done)


def progress_with_tasks(
    milestones: Iterable[MilestoneOut], tasks_total: int, tasks_done: int
) -> int | None:
    """The one task-weighted Overall project progress everywhere.

    ``milestones`` is accepted for API compatibility and to make the intended relationship
    explicit; project totals are authoritative and include linked, unlinked, and unphased tasks.
    """
    return progress_percent(tasks_total, tasks_done)


async def task_totals(
    session: AsyncSession, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int]]:
    """Per project: (active tasks, tasks in a done status). Projects without tasks are absent."""
    if not project_ids:
        return {}
    rows = await session.execute(
        select(
            Task.project_id,
            func.count(Task.id),
            func.count(Task.id).filter(WorkflowStatus.category == StatusCategory.DONE.value),
        )
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .where(Task.project_id.in_(project_ids), Task.archived_at.is_(None))
        .group_by(Task.project_id)
    )
    return {pid: (total, done) for pid, total, done in rows.all()}


async def _project_task_dates(
    session: AsyncSession, project_id: uuid.UUID
) -> tuple[int, list[date]]:
    """Tasks of the project: how many in all, and the day each finished task finished."""
    rows = await session.execute(
        select(WorkflowStatus.category, Task.completed_at, Task.created_at)
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .where(Task.project_id == project_id, Task.archived_at.is_(None))
    )
    total = 0
    finished: list[date] = []
    for category, completed_at, created_at in rows.all():
        total += 1
        if category == StatusCategory.DONE.value:
            finished.append((completed_at or created_at).date())
    return total, finished


async def project_progress(session: AsyncSession, project_id: uuid.UUID) -> int | None:
    """Overall project progress: the milestones' progress (`overall_progress`); without
    milestones, the share of tasks done; null when there is neither. Hidden milestones count in
    the number, only the number leaves."""
    items = await milestones_out(session, await active_milestones(session, [project_id]))
    total, done = (await task_totals(session, [project_id])).get(project_id, (0, 0))
    return progress_with_tasks(items, total, done)


async def progress_trend(session: AsyncSession, project: Project) -> list[ProgressPoint]:
    """One point per week since the project start (the last point is today): what
    `project_progress` would have said at the end of that week."""
    on = today()
    start = project.start_date or project.created_at.date()
    if start > on:
        return []
    milestones = await active_milestones(session, [project.id])
    shares: list[tuple[date | None, int, list[date]]] = []  # reached on, linked tasks, finish days
    if milestones:
        linked = await session.execute(
            select(Task.milestone_id, WorkflowStatus.category, Task.completed_at, Task.created_at)
            .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
            .where(Task.milestone_id.in_([m.id for m in milestones]), Task.archived_at.is_(None))
        )
        tasks: dict[uuid.UUID, list[tuple[bool, date]]] = defaultdict(list)
        for milestone_id, category, completed_at, created_at in linked.all():
            done = category == StatusCategory.DONE.value
            tasks[milestone_id].append((done, (completed_at or created_at).date()))
        for m in milestones:
            mine = tasks.get(m.id, [])
            shares.append(
                (
                    m.completed_at.date() if m.completed_at else None,
                    len(mine),
                    [d for done, d in mine if done],
                )
            )
    else:
        total, finished = await _project_task_dates(session, project.id)
        if not total:
            return []
        shares = [(None, total, finished)]
    points: list[ProgressPoint] = []
    end = start + timedelta(days=6)
    while True:
        week_end = min(end, on)
        parts = [
            100
            if reached is not None and reached <= week_end
            else (100 * sum(1 for d in days if d <= week_end) // count if count else 0)
            for reached, count, days in shares
        ]
        points.append(ProgressPoint(week_end, round(sum(parts) / len(parts))))
        if end >= on:
            return points[-MAX_TREND_WEEKS:]
        end += timedelta(days=7)


def date_range(project: Project, dates: list[date]) -> tuple[date | None, date | None]:
    """The span a roadmap shows: project dates, phase dates and milestone dates."""
    known = [d for d in (project.start_date, project.target_end_date, *dates) if d]
    return (min(known), max(known)) if known else (None, None)


def _roadmap_dates(roadmap: Roadmap) -> list[date]:
    found = [m.due_date for m in roadmap.milestones]
    for phase, _, _ in roadmap.phases:
        found += [phase.start_date, phase.end_date]
    return found


async def roadmap_out(session: AsyncSession, project: Project) -> RoadmapOut:
    roadmap = await build_roadmap(session, project.id)
    start, end = date_range(project, _roadmap_dates(roadmap))
    return RoadmapOut(
        project_id=project.id,
        today=today(),
        range_start=start,
        range_end=end,
        overall_progress=progress_with_tasks(
            roadmap.milestones, *(await task_totals(session, [project.id])).get(project.id, (0, 0))
        ),
        phases=[
            RoadmapPhaseOut(**out.model_dump(), milestones=ms) for _, out, ms in roadmap.phases
        ],
        unphased_milestones=roadmap.unphased,
    )


async def phase_out_of(session: AsyncSession, phase: ProjectPhase) -> PhaseOut:
    rows = await session.scalars(
        select(Milestone)
        .where(Milestone.phase_id == phase.id, Milestone.archived_at.is_(None))
        .order_by(Milestone.due_date, Milestone.code)
    )
    return phase_out(phase, await milestones_out(session, list(rows)))


async def milestone_detail(session: AsyncSession, milestone: Milestone) -> MilestoneDetailOut:
    base = (await milestones_out(session, [milestone]))[0]
    rows = await session.execute(
        select(Task, WorkflowStatus, User)
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .outerjoin(User, User.id == Task.assignee_id)
        .where(Task.milestone_id == milestone.id, Task.archived_at.is_(None))
        .order_by(Task.created_at, Task.key)
    )
    return MilestoneDetailOut(
        **base.model_dump(),
        tasks=[
            LinkedTaskOut(
                id=task.id,
                key=task.key,
                title=task.title,
                status_name=status.name,
                status_category=status.category,
                assignee=(
                    PersonBrief(id=assignee.id, name=assignee.name, email=assignee.email)
                    if assignee
                    else None
                ),
                due_date=task.due_date,
            )
            for task, status, assignee in rows.all()
        ],
    )


# --- phases: writing ----------------------------------------------------------------------------


# What a Project Offer fixes. The rest (owner, at risk, reached, shown to the client, notes, the
# order of the phases) is the PM's daily work.
PHASE_SCOPE = ("name", "start_date", "end_date")
MILESTONE_SCOPE = ("name", "due_date", "phase_id", "deliverable")


def _scope_changes(
    item: ProjectPhase | Milestone, changes: dict[str, Any], fields: tuple[str, ...]
) -> bool:
    return any(f in changes and changes[f] != getattr(item, f) for f in fields)


async def _require_approval(
    session: AsyncSession, project_id: uuid.UUID, request_id: uuid.UUID | None
) -> str | None:
    """In a project made from a Project Offer phases and milestones change only with an approved
    change request. Returns its code for the audit log."""
    if request_id is None:
        if await made_from_offer(session, project_id):
            raise AppError(
                409,
                "SCOPE_LOCKED",
                "The phases and milestones come from the Project Offer. "
                "Changes to scope or dates go through a change request.",
            )
        return None
    code = await session.scalar(
        select(ChangeRequest.code).where(
            ChangeRequest.id == request_id,
            ChangeRequest.project_id == project_id,
            ChangeRequest.status == ChangeRequestStatus.APPROVED.value,
        )
    )
    if code is None:
        raise _invalid(
            "change_request_id", "not_approved", "Pick an approved change request of this project."
        )
    return code


def _because(code: str | None) -> dict[str, str]:
    return {"change_request": code} if code else {}


async def create_phase(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    data: PhaseCreate,
    *,
    commit: bool = True,
) -> ProjectPhase:
    approval = await _require_approval(session, project_id, data.change_request_id)
    last = await session.scalar(
        select(func.max(ProjectPhase.position)).where(
            ProjectPhase.project_id == project_id, ProjectPhase.archived_at.is_(None)
        )
    )
    phase = ProjectPhase(
        project_id=project_id,
        position=(last or 0) + 1,
        created_by=actor.id,
        **data.model_dump(exclude={"change_request_id"}),
    )
    session.add(phase)
    await session.flush()
    record_audit(
        session,
        actor,
        "phase.created",
        "phase",
        phase.id,
        project_id=project_id,
        after={"name": phase.name} | _because(approval),
    )
    if commit:
        await session.commit()
        await session.refresh(phase)
    return phase


async def update_phase(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    phase_id: uuid.UUID,
    data: PhaseUpdate,
) -> ProjectPhase:
    phase = await get_phase(session, project_id, phase_id)
    if data.version != phase.version:
        raise _version_conflict("phase")
    changes = data.model_dump(exclude={"version", "change_request_id"}, exclude_unset=True)
    approval = None
    if _scope_changes(phase, changes, PHASE_SCOPE):
        approval = await _require_approval(session, project_id, data.change_request_id)
    start = changes.get("start_date", phase.start_date)
    end = changes.get("end_date", phase.end_date)
    if end < start:
        raise _invalid("end_date", "before_start", "end_date must not be before start_date.")
    for field, value in changes.items():
        setattr(phase, field, value)
    record_audit(
        session,
        actor,
        "phase.updated",
        "phase",
        phase.id,
        project_id=project_id,
        after={"changed": sorted(changes), **_because(approval)},
    )
    await _commit(session, "phase")
    await session.refresh(phase)
    return phase


async def reorder_phases(
    session: AsyncSession, actor: User, project_id: uuid.UUID, phase_ids: list[uuid.UUID]
) -> None:
    phases = await active_phases(session, project_id)
    if len(phase_ids) != len(set(phase_ids)) or set(phase_ids) != {p.id for p in phases}:
        raise _invalid(
            "phase_ids", "not_all_phases", "Send every active phase of the project exactly once."
        )
    by_id = {p.id: p for p in phases}
    for position, phase_id in enumerate(phase_ids, start=1):
        by_id[phase_id].position = position
    record_audit(session, actor, "phase.reordered", "project", project_id, project_id=project_id)
    await _commit(session, "phase")


async def archive_phase(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    phase_id: uuid.UUID,
    change_request_id: uuid.UUID | None = None,
) -> None:
    """Archive the phase. Its milestones are kept (Mayank 09.12.2026: nothing may be lost): they
    leave the phase and stay on the roadmap without one, with their tasks, dates and state."""
    phase = await get_phase(session, project_id, phase_id)
    approval = await _require_approval(session, project_id, change_request_id)
    kept = list(
        await session.scalars(
            select(Milestone)
            .where(Milestone.phase_id == phase.id, Milestone.archived_at.is_(None))
            .order_by(Milestone.due_date, Milestone.code)
        )
    )
    for milestone in kept:
        milestone.phase_id = None
        record_audit(
            session,
            actor,
            "milestone.updated",
            "milestone",
            milestone.id,
            project_id=project_id,
            before={"phase_id": str(phase.id), "phase": phase.name},
            after={"phase_id": None, "phase": None},
        )
    phase.archived_at = datetime.now(UTC)
    record_audit(
        session,
        actor,
        "phase.archived",
        "phase",
        phase.id,
        project_id=project_id,
        before={"name": phase.name},
        after={"milestones_moved_out": [m.code for m in kept], **_because(approval)},
    )
    await _commit(session, "phase")


# --- milestones: writing ------------------------------------------------------------------------


async def _check_owner(session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID) -> None:
    member = await session.scalar(
        select(ProjectMember.id)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
            User.is_active.is_(True),
        )
    )
    if member is None:
        raise _invalid("owner_id", "not_a_member", "The owner must be an active project member.")


async def check_milestone(
    session: AsyncSession, project_id: uuid.UUID, milestone_id: uuid.UUID
) -> None:
    """For links from tasks: an active milestone of the same project."""
    found = await session.scalar(
        select(Milestone.id).where(
            Milestone.id == milestone_id,
            Milestone.project_id == project_id,
            Milestone.archived_at.is_(None),
        )
    )
    if found is None:
        raise _invalid(
            "milestone_id", "unknown_milestone", "Pick an active milestone of this project."
        )


async def _check_phase(session: AsyncSession, project_id: uuid.UUID, phase_id: uuid.UUID) -> None:
    phase = await session.get(ProjectPhase, phase_id)
    if phase is None or phase.project_id != project_id or phase.archived_at is not None:
        raise _invalid("phase_id", "unknown_phase", "Pick an active phase of this project.")


async def _next_code(session: AsyncSession, project_id: uuid.UUID) -> str:
    # Lock the project row so two milestones created at once never get the same code.
    await session.execute(select(Project.id).where(Project.id == project_id).with_for_update())
    used = await session.scalar(
        select(func.count(Milestone.id)).where(Milestone.project_id == project_id)
    )
    return f"M-{(used or 0) + 1:02d}"


async def create_milestone(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    data: MilestoneCreate,
    *,
    commit: bool = True,
) -> Milestone:
    approval = await _require_approval(session, project_id, data.change_request_id)
    if data.phase_id:
        await _check_phase(session, project_id, data.phase_id)
    if data.owner_id:
        await _check_owner(session, project_id, data.owner_id)
    milestone = Milestone(
        project_id=project_id,
        code=await _next_code(session, project_id),
        created_by=actor.id,
        shared_at=datetime.now(UTC) if data.client_visible else None,
        **data.model_dump(exclude={"change_request_id"}),
    )
    session.add(milestone)
    await session.flush()
    moved = await move_end(session, project_id, milestone.due_date) if approval else {}
    record_audit(
        session,
        actor,
        "milestone.created",
        "milestone",
        milestone.id,
        project_id=project_id,
        after={"code": milestone.code, "name": milestone.name} | _because(approval) | moved,
    )
    await notifications.milestone_changed(
        session, actor, milestone, was_visible=False, old_due=milestone.due_date, was_done=False
    )
    if commit:
        await session.commit()
        await session.refresh(milestone)
    return milestone


async def update_milestone(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    milestone_id: uuid.UUID,
    data: MilestoneUpdate,
) -> Milestone:
    milestone = await get_milestone(session, project_id, milestone_id)
    if data.version != milestone.version:
        raise _version_conflict("milestone")
    changes = data.model_dump(exclude={"version", "change_request_id"}, exclude_unset=True)
    approval = None
    if _scope_changes(milestone, changes, MILESTONE_SCOPE):
        approval = await _require_approval(session, project_id, data.change_request_id)
    if changes.get("phase_id"):
        await _check_phase(session, project_id, changes["phase_id"])
    if changes.get("owner_id"):
        await _check_owner(session, project_id, changes["owner_id"])
    was_visible, old_due = milestone.client_visible, milestone.due_date
    was_done = milestone.completed_at is not None
    done = changes.pop("done", None)
    if done is True and milestone.completed_at is None:
        milestone.completed_at = datetime.now(UTC)
        milestone.completed_by = actor.id
    if done is not None:
        # The PM decides from now on: a hand-marked milestone does not reopen by itself.
        milestone.auto_completed = False
    if done is False:
        milestone.completed_at = None
        milestone.completed_by = None
    for field, value in changes.items():
        setattr(milestone, field, value)
    if milestone.client_visible != was_visible:
        milestone.shared_at = datetime.now(UTC) if milestone.client_visible else None
    after: dict[str, object] = {"changed": sorted(changes), **_because(approval)}
    if approval and milestone.due_date != old_due:  # "revised", as when the request moves the date
        milestone.original_due_date = milestone.original_due_date or old_due
        after |= await move_end(session, project_id, milestone.due_date)
    if done is not None:
        after["done"] = done
    record_audit(
        session,
        actor,
        "milestone.updated",
        "milestone",
        milestone.id,
        project_id=project_id,
        after=after,
    )
    await notifications.milestone_changed(
        session, actor, milestone, was_visible=was_visible, old_due=old_due, was_done=was_done
    )
    await _commit(session, "milestone")
    await session.refresh(milestone)
    return milestone


async def sync_completion(
    session: AsyncSession, actor: User, milestone_ids: Iterable[uuid.UUID | None]
) -> None:
    """Rina 09.12.2026: a milestone completes by itself once all its linked tasks are done
    (the PM can still mark it reached by hand). One that completed by itself reopens when a
    linked task is no longer done (a task reopened, or an open task was linked). A hand-marked
    milestone is never changed here. Call after a task's status or milestone changed, before
    the commit; the caller commits."""
    ids = {i for i in milestone_ids if i is not None}
    if not ids:
        return
    await session.flush()  # count the task change being saved
    counts = await _task_counts(session, list(ids))
    found = await session.scalars(
        select(Milestone).where(Milestone.id.in_(ids), Milestone.archived_at.is_(None))
    )
    for milestone in found:
        c = counts.get(milestone.id, TaskCounts())
        if milestone.completed_at is None and c.total and c.done == c.total:
            milestone.completed_at = datetime.now(UTC)
            milestone.completed_by = actor.id
            milestone.auto_completed = True
            action = "milestone.completed"
        elif milestone.auto_completed and c.done < c.total:
            milestone.completed_at = None
            milestone.completed_by = None
            milestone.auto_completed = False
            action = "milestone.reopened"
        else:
            continue
        record_audit(
            session,
            actor,
            action,
            "milestone",
            milestone.id,
            project_id=milestone.project_id,
            after={"automatic": True, "tasks_done": c.done, "tasks_total": c.total},
        )
        if action == "milestone.completed":
            await notifications.milestone_changed(
                session,
                actor,
                milestone,
                was_visible=milestone.client_visible,
                old_due=milestone.due_date,
                was_done=False,
            )


async def archive_milestone(
    session: AsyncSession,
    actor: User,
    project_id: uuid.UUID,
    milestone_id: uuid.UUID,
    change_request_id: uuid.UUID | None = None,
) -> None:
    """Archived, not deleted. Its tasks lose the link (they stay as they are otherwise)."""
    milestone = await get_milestone(session, project_id, milestone_id)
    approval = await _require_approval(session, project_id, change_request_id)
    await session.execute(
        update(Task)
        .where(Task.milestone_id == milestone.id)
        .values(milestone_id=None, version=Task.version + 1)
        .execution_options(synchronize_session=False)
    )
    milestone.archived_at = datetime.now(UTC)
    record_audit(
        session,
        actor,
        "milestone.archived",
        "milestone",
        milestone.id,
        project_id=project_id,
        before={"code": milestone.code, "name": milestone.name},
        after=_because(approval) or None,
    )
    await _commit(session, "milestone")
