"""One project of the consolidated roadmap, opened (Phase 5): loaded when someone opens the row.

Progress, phase status and milestone state are worked out by `app.milestones.service`; tasks on
hold, issues and change requests come from the services behind their own pages. Nothing here has
a rule of its own for them.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.permissions import Action, can, require
from app.change_requests import service as change_requests
from app.change_requests.models import OPEN_STATUSES, ChangeRequestStatus
from app.change_requests.schemas import ChangeRequestOut
from app.common.enums import StatusCategory
from app.milestones import service as milestones
from app.milestones.schemas import MilestoneOut
from app.portfolio_health import overview, roadmap
from app.portfolio_health.models import BlockerStatus, ProjectStatusBoard
from app.portfolio_health.schemas import (
    MilestoneMarker,
    RoadmapChange,
    RoadmapDetailOut,
    RoadmapIssue,
    RoadmapMilestone,
    RoadmapPhaseDetail,
    RoadmapTeamStatus,
)
from app.portfolio_health.signals import UNRESOLVED_ISSUE, load_signals
from app.projects.membership import project_access
from app.projects.service import not_found
from app.registers import service as registers
from app.registers.models import RegisterKind
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User

MAX_BLOCKED_TASKS = 100


async def _blocked_by_milestone(
    session: AsyncSession, project_id: uuid.UUID
) -> dict[uuid.UUID | None, int]:
    rows = await session.execute(
        select(Task.milestone_id, func.count(Task.id))
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .where(
            Task.project_id == project_id,
            Task.archived_at.is_(None),
            WorkflowStatus.category == StatusCategory.BLOCKED.value,
        )
        .group_by(Task.milestone_id)
    )
    return {milestone_id: n for milestone_id, n in rows.all()}


async def _team_status(session: AsyncSession, project_id: uuid.UUID) -> RoadmapTeamStatus:
    board = await session.scalar(
        select(ProjectStatusBoard).where(ProjectStatusBoard.project_id == project_id)
    )
    if board is None:
        return RoadmapTeamStatus(
            status=BlockerStatus.NO_BLOCKERS, note=None, updated_at=None, updated_by=None
        )
    by = None
    if board.blocker_updated_by:
        by = (await overview._people(session, {board.blocker_updated_by})).get(
            board.blocker_updated_by
        )
    return RoadmapTeamStatus(
        status=BlockerStatus(board.blocker_status),
        note=board.blocker_note,
        updated_at=board.blocker_updated_at,
        updated_by=by,
    )


async def _issues(session: AsyncSession, project_id: uuid.UUID) -> list[RoadmapIssue]:
    items, _ = await registers.list_items(session, project_id, RegisterKind.ISSUE, None)
    return [
        RoadmapIssue(
            id=i.id,
            code=i.code,
            title=i.title,
            status=i.status,
            priority=i.priority,
            owner=i.owner,
            due_date=i.due_date,
            overdue=i.overdue,
            created_at=i.created_at,
        )
        for i in await registers.items_out(
            session, [i for i in items if i.status in UNRESOLVED_ISSUE]
        )
    ]


def _change(r: ChangeRequestOut) -> RoadmapChange:
    since = {
        ChangeRequestStatus.IN_REVIEW: r.review_started_at,
        ChangeRequestStatus.WAITING_FOR_CLIENT: r.sent_to_client_at,
        ChangeRequestStatus.DECLINED: r.decided_at,
    }.get(r.status)
    return RoadmapChange(
        id=r.id,
        code=r.code,
        title=r.title,
        status=r.status,
        since=since or r.created_at,
        submitted_by=r.submitted_by,
        decided_by=r.decided_by,
        decision_note=r.decision_note,
    )


async def project_detail(
    session: AsyncSession, user: User, project_id: uuid.UUID
) -> RoadmapDetailOut:
    found = await roadmap.visible_projects(session, user, only=project_id)
    if not found:
        raise not_found()
    project = found[0]
    resource = (await project_access(session, user, project)).resource(project_id)
    require(user, Action.PROJECT_VIEW, resource)
    sees_tasks = can(user, Action.TASK_VIEW, resource)

    phases_by_project, plans = await roadmap.load_plans(session, [project_id])
    phases, plan = phases_by_project[project_id], plans[project_id]
    total, done = (await milestones.task_totals(session, [project_id])).get(project_id, (0, 0))
    signals = (await load_signals(session, user, [project]))[project_id]
    blocked_by = await _blocked_by_milestone(session, project_id) if sees_tasks else {}
    names = {p.id: p.name for p in phases}

    def milestone(m: MilestoneOut) -> RoadmapMilestone:
        lane = roadmap.lane_milestone(m, set(names))
        return RoadmapMilestone(
            **lane.model_dump(),
            deliverable=m.deliverable,
            original_due_date=m.original_due_date,
            phase_name=names.get(lane.phase_id) if lane.phase_id else None,
            overdue=lane.marker is MilestoneMarker.LATE,
            tasks_total=m.tasks_total,
            tasks_done=m.tasks_done,
            blocked_tasks=blocked_by.get(m.id, 0) if sees_tasks else None,
            owner=m.owner,
        )

    rows = [milestone(m) for m in plan]  # by due date
    phase_rows = []
    for phase in phases:
        own = [m for m in rows if m.phase_id == phase.id]
        phase_rows.append(
            RoadmapPhaseDetail(
                **roadmap.lane_phase(phase, plan).model_dump(),
                tasks_total=sum(m.tasks_total for m in own),
                tasks_done=sum(m.tasks_done for m in own),
                milestones=own,
            )
        )

    in_review = declined = None
    if can(user, Action.CHANGE_REQUEST_VIEW, resource):
        requests, _ = await change_requests.list_requests(session, project_id)
        wanted = (*OPEN_STATUSES, ChangeRequestStatus.DECLINED.value)
        shown = [
            _change(r)
            for r in await change_requests.requests_out(
                session, [r for r in requests if r.status in wanted]
            )
        ]
        in_review = [r for r in shown if r.status is not ChangeRequestStatus.DECLINED]
        declined = [r for r in shown if r.status is ChangeRequestStatus.DECLINED]

    return RoadmapDetailOut(
        project_id=project_id,
        progress=roadmap.actual_progress(plan, total, done),
        tasks_total=total,
        tasks_done=done,
        signals=signals,
        phases=phase_rows,
        unphased_milestones=[m for m in rows if m.phase_id is None],
        upcoming=[m for m in rows if m.marker is not MilestoneMarker.REACHED],
        blocked_tasks=(
            (
                await overview.blocked_tasks(
                    session,
                    user,
                    project_type=None,
                    project_id=project_id,
                    category=None,
                    page=1,
                    page_size=MAX_BLOCKED_TASKS,
                )
            ).items
            if sees_tasks
            else None
        ),
        team_issues=await _issues(session, project_id),
        team_status=await _team_status(session, project_id),
        changes_in_review=in_review,
        changes_declined=declined,
    )
