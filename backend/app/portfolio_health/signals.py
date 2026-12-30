"""What stands in the way of each project of the roadmap: blocked tasks, team issues and change
requests, counted for all projects at once (the number of queries does not grow with them).

Every kind comes from its own table and is counted per record, so nothing counts twice. The
records are not linked to each other, so a task and an issue about the same problem stay two
records. The PM's team status on the board only describes them and is never added to the count.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.permissions import Action, can
from app.change_requests.models import OPEN_STATUSES, ChangeRequest, ChangeRequestStatus
from app.common.enums import StatusCategory
from app.portfolio_health.models import BlockerStatus, ProjectStatusBoard
from app.portfolio_health.schemas import RoadmapSignals
from app.projects.membership import access_by_project
from app.projects.models import Project
from app.registers.models import IssueStatus, RegisterItem, RegisterKind
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User

UNRESOLVED_ISSUE = (IssueStatus.OPEN.value, IssueStatus.IN_PROGRESS.value)


async def load_signals(
    session: AsyncSession, user: User, projects: list[Project]
) -> dict[uuid.UUID, RoadmapSignals]:
    ids = [p.id for p in projects]
    if not ids:
        return {}
    access = await access_by_project(session, user, projects)

    blocked: dict[uuid.UUID, int] = {
        pid: n
        for pid, n in (
            await session.execute(
                select(Task.project_id, func.count(Task.id))
                .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
                .where(
                    Task.project_id.in_(ids),
                    Task.archived_at.is_(None),
                    WorkflowStatus.category == StatusCategory.BLOCKED.value,
                )
                .group_by(Task.project_id)
            )
        ).all()
    }
    issues: dict[uuid.UUID, int] = {
        pid: n
        for pid, n in (
            await session.execute(
                select(RegisterItem.project_id, func.count(RegisterItem.id))
                .where(
                    RegisterItem.project_id.in_(ids),
                    RegisterItem.kind == RegisterKind.ISSUE.value,
                    RegisterItem.status.in_(UNRESOLVED_ISSUE),
                    RegisterItem.archived_at.is_(None),
                )
                .group_by(RegisterItem.project_id)
            )
        ).all()
    }
    changes: dict[tuple[uuid.UUID, str], int] = {
        (pid, status): n
        for pid, status, n in (
            await session.execute(
                select(ChangeRequest.project_id, ChangeRequest.status, func.count(ChangeRequest.id))
                .where(ChangeRequest.project_id.in_(ids))
                .group_by(ChangeRequest.project_id, ChangeRequest.status)
            )
        ).all()
    }
    boards: dict[uuid.UUID, str] = {
        pid: status
        for pid, status in (
            await session.execute(
                select(ProjectStatusBoard.project_id, ProjectStatusBoard.blocker_status).where(
                    ProjectStatusBoard.project_id.in_(ids)
                )
            )
        ).all()
    }

    found = {}
    for pid in ids:
        resource = access[pid].resource(pid)
        tasks = blocked.get(pid, 0) if can(user, Action.TASK_VIEW, resource) else None
        open_issues = issues.get(pid, 0) if can(user, Action.PROJECT_VIEW, resource) else None
        sees_changes = can(user, Action.CHANGE_REQUEST_VIEW, resource)
        found[pid] = RoadmapSignals(
            blockers=(
                None if tasks is None and open_issues is None else (tasks or 0) + (open_issues or 0)
            ),
            blocked_tasks=tasks,
            team_issues=open_issues,
            changes_in_review=(
                sum(changes.get((pid, s), 0) for s in OPEN_STATUSES) if sees_changes else None
            ),
            changes_declined=(
                changes.get((pid, ChangeRequestStatus.DECLINED.value), 0) if sees_changes else None
            ),
            team_status=BlockerStatus(boards.get(pid, BlockerStatus.NO_BLOCKERS.value)),
        )
    return found
