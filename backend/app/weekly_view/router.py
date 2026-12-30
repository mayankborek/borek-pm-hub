import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import ColumnElement, and_, literal, or_, select

from app.auth.dependencies import CurrentUser
from app.auth.permissions import Action, can, require
from app.common.enums import StatusCategory
from app.core.database import SessionDep
from app.milestones.models import Milestone, ProjectPhase
from app.portfolio_health.roadmap import visible_projects
from app.projects.membership import access_by_project
from app.projects.models import Project, ProjectMember
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User

from .schemas import WeeklyActivity, WeeklySummary, WeeklyViewOut

router = APIRouter(prefix="/weekly-view", tags=["weekly-view"])


@router.get("", response_model=WeeklyViewOut)
async def weekly_view(
    user: CurrentUser,
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    project_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    status: Annotated[list[str] | None, Query()] = None,
    team: Annotated[list[uuid.UUID] | None, Query()] = None,
) -> WeeklyViewOut:
    today = date.today()
    first = start or today - timedelta(days=today.weekday())
    last = end or first + timedelta(days=6)
    if last < first:
        last = first + timedelta(days=6)
    # The rows of the Project Roadmap (Manager: all, Account Manager: their clients', PM: the ones
    # they lead), without the projects where the reader may not see tasks.
    require(user, Action.PORTFOLIO_OVERVIEW_VIEW)
    projects = await visible_projects(session, user)
    access = await access_by_project(session, user, projects)
    projects = [
        p
        for p in projects
        if (not project_id or p.id in project_id)
        and can(user, Action.TASK_VIEW, access[p.id].resource(p.id))
    ]
    if not projects:
        return WeeklyViewOut(
            start=first,
            end=last,
            activities=[],
            summary=WeeklySummary(
                activities=0, tasks=0, milestones=0, completed=0, in_progress=0, blocked=0
            ),
            members=[],
        )
    ids = [p.id for p in projects]
    member_rows = await session.execute(
        select(User.id, User.name)
        .join(ProjectMember, ProjectMember.user_id == User.id)
        .where(ProjectMember.project_id.in_(ids), User.is_active.is_(True))
        .distinct()
        .order_by(User.name)
    )
    task_filter: list[ColumnElement[bool]] = [Task.project_id.in_(ids), Task.archived_at.is_(None)]
    # Dated tasks overlap the selected period; undated tasks remain visible as unscheduled work.
    # A task with only a due date counts on that day.
    task_filter.append(
        or_(
            and_(Task.start_date.is_(None), Task.due_date.is_(None)),
            and_(Task.start_date.is_(None), Task.due_date.between(first, last)),
            and_(Task.start_date <= last, or_(Task.due_date.is_(None), Task.due_date >= first)),
        )
    )
    if status:
        task_filter.append(WorkflowStatus.category.in_(status))
    if team:
        task_filter.append(Task.assignee_id.in_(team))
    rows = await session.execute(
        select(Task, WorkflowStatus, User, Project, Milestone, ProjectPhase)
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .join(Project, Project.id == Task.project_id)
        .outerjoin(User, User.id == Task.assignee_id)
        .outerjoin(Milestone, Milestone.id == Task.milestone_id)
        .outerjoin(ProjectPhase, ProjectPhase.id == Milestone.phase_id)
        .where(*task_filter)
        .order_by(Task.due_date.nulls_last(), Task.title)
    )
    activities: list[WeeklyActivity] = []
    for task, state, assignee, project, milestone, phase in rows.all():
        activities.append(
            WeeklyActivity(
                id=task.id,
                kind="task",
                title=task.title,
                project_id=project.id,
                project_name=project.name,
                assignee_id=task.assignee_id,
                assignee_name=assignee.name if assignee else None,
                status=state.name,
                status_category=state.category,
                start_date=task.start_date,
                due_date=task.due_date,
                milestone_id=task.milestone_id,
                milestone_name=milestone.name if milestone else None,
                phase_name=phase.name if phase else None,
                blocked=state.category == StatusCategory.BLOCKED.value,
                overdue=bool(
                    task.due_date
                    and task.due_date < today
                    and state.category != StatusCategory.DONE.value
                ),
            )
        )
    milestone_filter: list[ColumnElement[bool]] = [
        Milestone.project_id.in_(ids),
        Milestone.archived_at.is_(None),
        Milestone.due_date >= first,
        Milestone.due_date <= last,
    ]
    if status:
        milestone_filter.append(
            or_(
                and_(
                    Milestone.completed_at.is_not(None),
                    literal(StatusCategory.DONE.value in status),
                ),
                and_(
                    Milestone.completed_at.is_(None), literal(StatusCategory.TODO.value in status)
                ),
            )
        )
    if team:
        milestone_filter.append(Milestone.owner_id.in_(team))
    milestones = await session.execute(
        select(Milestone, Project, ProjectPhase)
        .join(Project, Project.id == Milestone.project_id)
        .outerjoin(ProjectPhase, ProjectPhase.id == Milestone.phase_id)
        .where(*milestone_filter)
        .order_by(Milestone.due_date, Milestone.name)
    )
    for milestone, project, phase in milestones.all():
        activities.append(
            WeeklyActivity(
                id=milestone.id,
                kind="milestone",
                title=milestone.name,
                project_id=project.id,
                project_name=project.name,
                assignee_id=milestone.owner_id,
                assignee_name=None,
                status="Completed" if milestone.completed_at else "Planned",
                status_category=StatusCategory.DONE.value
                if milestone.completed_at
                else StatusCategory.TODO.value,
                start_date=None,
                due_date=milestone.due_date,
                milestone_id=milestone.id,
                milestone_name=milestone.name,
                phase_name=phase.name if phase else None,
                overdue=bool(milestone.due_date < today and not milestone.completed_at),
            )
        )
    summary = WeeklySummary(
        activities=len(activities),
        tasks=sum(a.kind == "task" for a in activities),
        milestones=sum(a.kind == "milestone" for a in activities),
        completed=sum(a.status_category == StatusCategory.DONE.value for a in activities),
        in_progress=sum(a.status_category == StatusCategory.IN_PROGRESS.value for a in activities),
        blocked=sum(a.blocked for a in activities),
    )
    return WeeklyViewOut(
        start=first,
        end=last,
        activities=activities,
        summary=summary,
        members=[(uid, name) for uid, name in member_rows.all()],
    )
