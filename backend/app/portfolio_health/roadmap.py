"""Portfolio roadmap (BE-07): one lane per visible project on a shared timeline.

Built from the same functions as each project's own roadmap (`app.milestones.service`), so phase
status, done share and milestone state are the same values the milestone page shows. Phases,
milestones and their task counts are loaded for all projects at once (no query per project).
"""

import calendar
import uuid
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import ProjectStatus, ProjectType
from app.core.errors import AppError
from app.milestones import service as milestones
from app.milestones.models import ProjectPhase
from app.milestones.schemas import MilestoneOut, MilestoneState
from app.organisations.models import Organisation
from app.organisations.schemas import OrganisationBrief
from app.portfolio_health.schemas import (
    LaneMilestone,
    LanePhase,
    MilestoneMarker,
    PortfolioRoadmapOut,
    RoadmapLane,
)
from app.projects.membership import overview_project_ids
from app.projects.models import Project
from app.users.models import User

MAX_MONTHS = 24


def add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def window(start: date | None, end: date | None, months: int) -> tuple[date, date]:
    """`from` defaults to the first day of the current month; `to` to `from` + months - 1 day."""
    first = start or milestones.today().replace(day=1)
    last = end or add_months(first, months) - timedelta(days=1)
    if last < first:
        raise AppError(422, "VALIDATION_ERROR", "`to` must not be before `from`.")
    if last > add_months(first, MAX_MONTHS):
        raise AppError(422, "VALIDATION_ERROR", f"The window can be at most {MAX_MONTHS} months.")
    return first, last


def marker(milestone: MilestoneOut) -> MilestoneMarker:
    if milestone.done:
        return MilestoneMarker.REACHED
    if milestone.state is MilestoneState.LATE:
        return MilestoneMarker.LATE
    return MilestoneMarker.AHEAD


def actual_progress(
    project_milestones: list[MilestoneOut], tasks_total: int = 0, tasks_done: int = 0
) -> int | None:
    """The project's real progress: the one shared rule (`milestones.progress_with_tasks`),
    with the task fallback when the project has no milestones."""
    return milestones.progress_with_tasks(project_milestones, tasks_total, tasks_done)


def planned_progress(start: date | None, end: date | None, on: date) -> int | None:
    """Where the project should be by now: the share of its timeline (start -> target end)
    that has passed, 0-100. None without both dates."""
    if start is None or end is None or end < start:
        return None
    if end == start:
        return 100 if on >= end else 0
    share = (on - start).days / (end - start).days
    return round(100 * min(1.0, max(0.0, share)))


def timeline(
    project: Project, project_phases: list[ProjectPhase], project_milestones: list[MilestoneOut]
) -> tuple[date | None, date | None]:
    """The project's start and target end; when one is not set, the first / last phase or
    milestone date stands in."""
    dates = [p.start_date for p in project_phases] + [p.end_date for p in project_phases]
    dates += [m.due_date for m in project_milestones]
    start = project.start_date or (min(dates) if dates else None)
    end = project.target_end_date or (max(dates) if dates else None)
    return start, end


async def visible_projects(
    session: AsyncSession,
    user: User,
    project_type: ProjectType | None = None,
    *,
    include_closed: bool = False,
) -> list[Project]:
    """Not archived, not cancelled, by code; optionally only internal or external ones.
    `include_closed`: archived and cancelled ones too (only to open one project's report)."""
    query = select(Project)
    if not include_closed:
        query = query.where(
            Project.archived_at.is_(None), Project.status != ProjectStatus.CANCELLED.value
        )
    if project_type is not None:
        query = query.where(Project.project_type == project_type.value)
    scope = overview_project_ids(user, include_archived=include_closed)
    if scope is not None:
        query = query.where(Project.id.in_(scope))
    return list(await session.scalars(query.order_by(Project.code)))


async def load_plans(
    session: AsyncSession, ids: list[uuid.UUID]
) -> tuple[dict[uuid.UUID, list[ProjectPhase]], dict[uuid.UUID, list[MilestoneOut]]]:
    """Active phases (in order) and worked-out milestones per project, for all at once."""
    phases: dict[uuid.UUID, list[ProjectPhase]] = defaultdict(list)
    if ids:
        for phase in await session.scalars(
            select(ProjectPhase)
            .where(ProjectPhase.project_id.in_(ids), ProjectPhase.archived_at.is_(None))
            .order_by(ProjectPhase.position, ProjectPhase.start_date, ProjectPhase.id)
        ):
            phases[phase.project_id].append(phase)
    worked_out = await milestones.milestones_out(
        session, await milestones.active_milestones(session, ids)
    )
    by_project: dict[uuid.UUID, list[MilestoneOut]] = defaultdict(list)
    for m in worked_out:
        by_project[m.project_id].append(m)
    return phases, by_project


async def client_briefs(
    session: AsyncSession, projects: list[Project]
) -> dict[uuid.UUID, OrganisationBrief]:
    org_ids = {p.client_organisation_id for p in projects if p.client_organisation_id}
    if not org_ids:
        return {}
    return {
        o.id: OrganisationBrief(id=o.id, name=o.name)
        for o in await session.scalars(select(Organisation).where(Organisation.id.in_(org_ids)))
    }


async def portfolio_roadmap(
    session: AsyncSession,
    user: User,
    *,
    start: date | None,
    end: date | None,
    months: int,
    project_type: ProjectType | None = None,
) -> PortfolioRoadmapOut:
    first, last = window(start, end, months)
    on = milestones.today()
    projects = await visible_projects(session, user, project_type)
    phases, by_project = await load_plans(session, [p.id for p in projects])
    orgs = await client_briefs(session, projects)
    totals = await milestones.task_totals(session, [p.id for p in projects])

    lanes = []
    for project in projects:
        project_milestones = by_project[project.id]
        project_phases = phases[project.id]
        active_phase_ids = {p.id for p in project_phases}
        lane_phases = []
        for phase in project_phases:
            if phase.end_date < first or phase.start_date > last:
                continue
            own = [m for m in project_milestones if m.phase_id == phase.id]
            out = milestones.phase_out(phase, own)
            lane_phases.append(
                LanePhase(
                    id=phase.id,
                    name=phase.name,
                    start_date=phase.start_date,
                    end_date=phase.end_date,
                    status=out.status,
                    is_late=out.is_late,
                    progress=out.progress,
                    milestones_total=out.milestones_total,
                    milestones_done=out.milestones_done,
                )
            )
        lane_milestones = [
            LaneMilestone(
                id=m.id,
                code=m.code,
                name=m.name,
                due_date=m.due_date,
                phase_id=m.phase_id if m.phase_id in active_phase_ids else None,
                state=m.state,
                marker=marker(m),
                progress=m.progress,
            )
            for m in project_milestones
            if first <= m.due_date <= last
        ]
        lane_start, lane_end = timeline(project, project_phases, project_milestones)
        lanes.append(
            RoadmapLane(
                project_id=project.id,
                project_type=project.project_type,
                progress=actual_progress(project_milestones, *totals.get(project.id, (0, 0))),
                planned_progress=planned_progress(lane_start, lane_end, on),
                timeline_start=lane_start,
                timeline_end=lane_end,
                code=project.code,
                name=project.name,
                status=project.status,
                client_organisation=(
                    orgs.get(project.client_organisation_id)
                    if project.client_organisation_id
                    else None
                ),
                start_date=project.start_date,
                target_end_date=project.target_end_date,
                has_dates=bool(project_phases or project_milestones),
                phases=lane_phases,
                milestones=lane_milestones,
            )
        )
    return PortfolioRoadmapOut(today=on, range_start=first, range_end=last, projects=lanes)
