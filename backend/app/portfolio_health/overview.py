"""Portfolio overview (BE-06): one call with every visible project's health, worst first.

Rina 09.12: Project Health is the one place where Managers and Account Managers see which projects
are fine, which need attention and where to step in, without opening each project. So every row
carries a verdict (`health.level`) with the reasons behind it, and the summary counts them.

Rows follow the BE-01 scope (`overview_project_ids`) and the roadmap's project list (not archived,
not cancelled). Task counts use the same rules as `task-stats`, progress the same values as the
roadmap, the status board the same stale rule as its own endpoints. Everything is loaded for all
projects at once: the number of queries does not grow with the number of projects (BE-09).

Health rule (agreed with Mayank 09.12):
- needs intervention: latest published report red, client at risk, blocker status "blocker", a
  milestone past its due date and not reached, actual progress 20+ points behind planned;
- needs attention: report amber, blocker "to discuss", no developer on an active project, a task
  past its due date, an open attention item, 10-19 points behind planned, a board part never saved
  or not saved for 14+ days;
- on track: none of these. Completed projects get no reasons (nothing left to steer).
Internal projects have no client (Mayank 10.12): their client part is never stale and never puts
the project at risk, and the summary does not count it.
"""

import uuid
from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.attention.models import AttentionItem, AttentionState
from app.auth.permissions import Action, Resource, can
from app.change_requests.models import ChangeRequest, ChangeRequestStatus
from app.common.enums import (
    BlockedCategory,
    ProjectRole,
    ProjectStatus,
    ProjectType,
    StatusCategory,
)
from app.milestones import service as milestones
from app.milestones.models import ProjectPhase
from app.milestones.schemas import MilestoneOut, MilestoneState, PhaseStatus
from app.organisations.schemas import PersonBrief
from app.portfolio_health import roadmap
from app.portfolio_health.models import BlockerStatus, ClientStatus, ProjectStatusBoard
from app.portfolio_health.schemas import (
    BlockedTaskRow,
    BlockedTasksOut,
    BoardMember,
    HealthClient,
    HealthLevel,
    HealthMilestone,
    HealthPhase,
    HealthReason,
    HealthReasonCode,
    HealthSummary,
    HealthTasks,
    HealthTeam,
    PortfolioHealthOut,
    ProjectBrief,
    ProjectHealth,
    ProjectHealthRow,
)
from app.portfolio_health.service import has_client, is_stale
from app.projects import service as project_service
from app.projects.models import ProjectMember
from app.reporting.service import latest_published
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User

# Actual progress this many points behind planned (Mayank 09.12).
BEHIND_PLAN_INTERVENTION = 20
BEHIND_PLAN_ATTENTION = 10

_ORDER = {
    HealthLevel.NEEDS_INTERVENTION: 0,
    HealthLevel.NEEDS_ATTENTION: 1,
    HealthLevel.ON_TRACK: 2,
}
_OPEN_ITEM_STATES = (AttentionState.OPEN.value, AttentionState.COMMUNICATED.value)
_WAITING_CR = (ChangeRequestStatus.PENDING.value, ChangeRequestStatus.IN_REVIEW.value)


def assess(
    *,
    status: str,
    rag: str | None,
    client_status: str,
    client_stale: bool,
    blocker_status: str,
    blocker_stale: bool,
    no_developer: bool,
    late_milestone_codes: list[str],
    progress: int | None,
    planned_progress: int | None,
    tasks_past_due: int,
    attention_items_open: int,
) -> ProjectHealth:
    """The verdict and its reasons, worst first. Pure, so the rule is tested on its own."""
    if status == ProjectStatus.COMPLETED.value:
        return ProjectHealth(level=HealthLevel.ON_TRACK, reasons=[])
    red, amber = HealthLevel.NEEDS_INTERVENTION, HealthLevel.NEEDS_ATTENTION
    reasons: list[HealthReason] = []

    def add(code: HealthReasonCode, level: HealthLevel, detail: str | None = None) -> None:
        reasons.append(HealthReason(code=code, level=level, detail=detail))

    if rag == "red":
        add(HealthReasonCode.RAG_RED, red)
    if client_status == ClientStatus.AT_RISK.value:
        add(HealthReasonCode.CLIENT_AT_RISK, red)
    if blocker_status == BlockerStatus.BLOCKER.value:
        add(HealthReasonCode.BLOCKER, red)
    if late_milestone_codes:
        add(HealthReasonCode.MILESTONE_LATE, red, ", ".join(late_milestone_codes))
    gap = (
        planned_progress - progress if progress is not None and planned_progress is not None else 0
    )
    if gap >= BEHIND_PLAN_INTERVENTION:
        add(HealthReasonCode.BEHIND_PLAN, red, str(gap))
    elif gap >= BEHIND_PLAN_ATTENTION:
        add(HealthReasonCode.BEHIND_PLAN, amber, str(gap))
    if rag == "amber":
        add(HealthReasonCode.RAG_AMBER, amber)
    if blocker_status == BlockerStatus.TO_DISCUSS.value:
        add(HealthReasonCode.BLOCKER_TO_DISCUSS, amber)
    if no_developer and status == ProjectStatus.ACTIVE.value:
        add(HealthReasonCode.NO_DEVELOPER, amber)
    if tasks_past_due:
        add(HealthReasonCode.TASKS_PAST_DUE, amber, str(tasks_past_due))
    if attention_items_open:
        add(HealthReasonCode.ATTENTION_ITEMS_OPEN, amber, str(attention_items_open))
    if client_stale:
        add(HealthReasonCode.CLIENT_STATUS_STALE, amber)
    if blocker_stale:
        add(HealthReasonCode.BLOCKER_STATUS_STALE, amber)
    reasons.sort(key=lambda r: _ORDER[r.level])  # stable: keeps the order above per level
    level = reasons[0].level if reasons else HealthLevel.ON_TRACK
    return ProjectHealth(level=level, reasons=reasons)


async def _members(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[BoardMember]]:
    out: dict[uuid.UUID, list[BoardMember]] = defaultdict(list)
    if not ids:
        return out
    rows = await session.execute(
        select(ProjectMember.project_id, User.id, User.name, User.email, ProjectMember.project_role)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id.in_(ids))
        .order_by(User.name, User.email)
    )
    for project_id, uid, name, email, role in rows.all():
        out[project_id].append(
            BoardMember(id=uid, name=name, email=email, project_role=ProjectRole(role))
        )
    return out


async def _count_by_project(
    session: AsyncSession, model: type[AttentionItem] | type[ChangeRequest], *conditions: object
) -> dict[uuid.UUID, int]:
    rows = await session.execute(
        select(model.project_id, func.count(model.id))
        .where(*conditions)  # type: ignore[arg-type]
        .group_by(model.project_id)
    )
    return {pid: n for pid, n in rows.all()}


async def _people(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, PersonBrief]:
    if not ids:
        return {}
    return {
        u.id: PersonBrief(id=u.id, name=u.name, email=u.email)
        for u in await session.scalars(select(User).where(User.id.in_(ids)))
    }


def _next_milestone(items: list[MilestoneOut]) -> HealthMilestone | None:
    for m in items:  # by due date
        if not m.done:
            return HealthMilestone(
                id=m.id, code=m.code, name=m.name, due_date=m.due_date, state=m.state
            )
    return None


def _current_phase(
    project_phases: list[ProjectPhase], plan: list[MilestoneOut]
) -> HealthPhase | None:
    for phase in project_phases:  # in order
        out = milestones.phase_out(phase, [m for m in plan if m.phase_id == phase.id])
        if out.status is not PhaseStatus.COMPLETED:
            return HealthPhase(
                id=phase.id,
                name=phase.name,
                start_date=phase.start_date,
                end_date=phase.end_date,
                status=out.status,
                progress=out.progress,
            )
    return None


async def portfolio_health(
    session: AsyncSession,
    user: User,
    *,
    project_type: ProjectType | None = None,
    only_project: uuid.UUID | None = None,
) -> PortfolioHealthOut:
    """`only_project`: just that project's row (the Project Health report of one project); that
    one may be archived or cancelled, the list never has those."""
    on = milestones.today()
    projects = await roadmap.visible_projects(
        session, user, project_type, include_closed=only_project is not None
    )
    if only_project is not None:
        projects = [p for p in projects if p.id == only_project]
    ids = [p.id for p in projects]

    phases, plans = await roadmap.load_plans(session, ids)
    orgs = await roadmap.client_briefs(session, projects)
    summaries = await project_service.task_summaries(session, ids)
    members = await _members(session, ids)
    boards = (
        {
            b.project_id: b
            for b in await session.scalars(
                select(ProjectStatusBoard).where(ProjectStatusBoard.project_id.in_(ids))
            )
        }
        if ids
        else {}
    )
    stampers = {
        uid
        for b in boards.values()
        for uid in (b.client_updated_by, b.blocker_updated_by)
        if uid is not None
    }
    people = await _people(session, stampers)
    latest = latest_published().subquery()
    rags = (
        {
            row.project_id: row
            for row in (
                await session.execute(select(latest).where(latest.c.project_id.in_(ids)))
            ).all()
        }
        if ids
        else {}
    )
    attention = (
        await _count_by_project(
            session,
            AttentionItem,
            AttentionItem.project_id.in_(ids),
            AttentionItem.archived_at.is_(None),
            AttentionItem.state.in_(_OPEN_ITEM_STATES),
        )
        if ids
        else {}
    )
    waiting = (
        await _count_by_project(
            session,
            ChangeRequest,
            ChangeRequest.project_id.in_(ids),
            ChangeRequest.status.in_(_WAITING_CR),
        )
        if ids
        else {}
    )

    rows: list[ProjectHealthRow] = []
    for project in projects:
        plan = plans[project.id]
        start, end = roadmap.timeline(project, phases[project.id], plan)
        summary = summaries.get(project.id)
        progress = roadmap.actual_progress(
            plan, summary.total if summary else 0, summary.completed if summary else 0
        )
        planned = roadmap.planned_progress(start, end, on)
        late = [m for m in plan if m.state is MilestoneState.LATE]
        current = _current_phase(phases[project.id], plan)
        tasks = HealthTasks(
            open=(summary.total - summary.completed) if summary else 0,
            on_hold=summary.blocked if summary else 0,
            past_due=summary.overdue if summary else 0,
        )
        board = boards.get(project.id)
        team = members[project.id]
        leads = [m for m in team if m.project_role == ProjectRole.PROJECT_LEAD]
        no_developer = not any(m.project_role == ProjectRole.DEVELOPER for m in team)
        external = has_client(project)
        client_at = board.client_updated_at if board else None
        blocker_at = board.blocker_updated_at if board else None
        client = HealthClient(
            status=ClientStatus(board.client_status) if board else ClientStatus.UNKNOWN,
            reason=board.client_reason if board else None,
            updated_at=client_at,
            updated_by=(
                people.get(board.client_updated_by) if board and board.client_updated_by else None
            ),
            stale=external and is_stale(client_at),
        )
        team_out = HealthTeam(
            members=team,
            no_developer=no_developer,
            blocker_status=(
                BlockerStatus(board.blocker_status) if board else BlockerStatus.NO_BLOCKERS
            ),
            blocker_note=board.blocker_note if board else None,
            updated_at=blocker_at,
            updated_by=(
                people.get(board.blocker_updated_by) if board and board.blocker_updated_by else None
            ),
            stale=is_stale(blocker_at),
        )
        rag = rags.get(project.id)
        open_items = attention.get(project.id, 0)
        is_lead = any(m.id == user.id for m in leads)
        rows.append(
            ProjectHealthRow(
                project_id=project.id,
                code=project.code,
                name=project.name,
                status=project.status,
                project_type=project.project_type,
                client_organisation=(
                    orgs.get(project.client_organisation_id)
                    if project.client_organisation_id
                    else None
                ),
                leads=[PersonBrief(id=m.id, name=m.name, email=m.email) for m in leads],
                rag=rag.rag if rag else None,
                rag_date=rag.report_date if rag else None,
                progress=progress,
                planned_progress=planned,
                timeline_start=start,
                timeline_end=end,
                current_phase=current,
                tasks=tasks,
                next_milestone=_next_milestone(plan),
                late_milestones=len(late),
                client=client,
                team=team_out,
                attention_items_open=open_items,
                change_requests_waiting=waiting.get(project.id, 0),
                board_version=board.version if board else 0,
                can_edit=can(
                    user,
                    Action.STATUS_BOARD_EDIT,
                    Resource(project_id=project.id, is_member=is_lead, is_project_lead=is_lead),
                ),
                health=assess(
                    status=project.status,
                    rag=rag.rag if rag else None,
                    client_status=(client.status.value if external else ClientStatus.UNKNOWN.value),
                    client_stale=client.stale,
                    blocker_status=team_out.blocker_status.value,
                    blocker_stale=team_out.stale,
                    no_developer=no_developer,
                    late_milestone_codes=[m.code for m in late],
                    progress=progress,
                    planned_progress=planned,
                    tasks_past_due=tasks.past_due,
                    attention_items_open=open_items,
                ),
            )
        )

    rows.sort(
        key=lambda r: (
            r.status == ProjectStatus.COMPLETED.value,
            _ORDER[r.health.level],
            -len(r.health.reasons),
            r.code,
        )
    )
    by_health = Counter(r.health.level.value for r in rows)
    summary_out = HealthSummary(
        projects=len(rows),
        by_health={level.value: by_health.get(level.value, 0) for level in HealthLevel},
        tasks=HealthTasks(
            open=sum(r.tasks.open for r in rows),
            on_hold=sum(r.tasks.on_hold for r in rows),
            past_due=sum(r.tasks.past_due for r in rows),
        ),
        client_at_risk=sum(
            r.client.status is ClientStatus.AT_RISK and r.project_type == ProjectType.EXTERNAL
            for r in rows
        ),
        blockers=sum(r.team.blocker_status is BlockerStatus.BLOCKER for r in rows),
        to_discuss=sum(r.team.blocker_status is BlockerStatus.TO_DISCUSS for r in rows),
        no_developer=sum(
            r.team.no_developer and r.status == ProjectStatus.ACTIVE.value for r in rows
        ),
        stale_boards=sum(r.client.stale or r.team.stale for r in rows),
        late_milestones=sum(r.late_milestones for r in rows),
        attention_items_open=sum(r.attention_items_open for r in rows),
        change_requests_waiting=sum(r.change_requests_waiting for r in rows),
    )
    return PortfolioHealthOut(today=on, summary=summary_out, projects=rows)


async def blocked_tasks(
    session: AsyncSession,
    user: User,
    *,
    project_type: ProjectType | None,
    project_id: uuid.UUID | None,
    category: BlockedCategory | None,
    page: int,
    page_size: int,
) -> BlockedTasksOut:
    """Tasks in a blocked status ("on hold") of the visible projects, longest blocked first."""
    projects = {p.id: p for p in await roadmap.visible_projects(session, user, project_type)}
    ids = [pid for pid in projects if project_id is None or pid == project_id]
    if not ids:
        return BlockedTasksOut(
            items=[],
            total=0,
            page=page,
            page_size=page_size,
            by_category={c.value: 0 for c in BlockedCategory},
        )
    category_of = func.coalesce(Task.blocked_category, BlockedCategory.OTHER.value)
    base = (
        select(Task, WorkflowStatus.name)
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .where(
            Task.project_id.in_(ids),
            Task.archived_at.is_(None),
            WorkflowStatus.category == StatusCategory.BLOCKED.value,
        )
    )
    counted = await session.execute(
        select(category_of, func.count(Task.id))
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .where(
            Task.project_id.in_(ids),
            Task.archived_at.is_(None),
            WorkflowStatus.category == StatusCategory.BLOCKED.value,
        )
        .group_by(category_of)
    )
    per_category: dict[str, int] = {c: n for c, n in counted.all()}
    if category is not None:
        base = base.where(category_of == category.value)
    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    found = (
        await session.execute(
            base.order_by(Task.blocked_at.asc().nulls_last(), Task.key)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    assignees = await _people(session, {t.assignee_id for t, _ in found if t.assignee_id})
    return BlockedTasksOut(
        items=[
            BlockedTaskRow(
                id=t.id,
                key=t.key,
                title=t.title,
                project=ProjectBrief(
                    id=t.project_id,
                    code=projects[t.project_id].code,
                    name=projects[t.project_id].name,
                ),
                status=status_name,
                blocked_category=t.blocked_category,
                blocked_reason=t.blocked_reason,
                blocked_at=t.blocked_at,
                assignee=assignees.get(t.assignee_id) if t.assignee_id else None,
                due_date=t.due_date,
            )
            for t, status_name in found
        ],
        total=total,
        page=page,
        page_size=page_size,
        by_category={c.value: per_category.get(c.value, 0) for c in BlockedCategory},
    )
