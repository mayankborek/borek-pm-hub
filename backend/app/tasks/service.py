"""Task business rules. Routers check permissions; this module checks data and uses the DB."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.orm.exc import StaleDataError

from app.auth.permissions import joins_projects_condition
from app.common.enums import (
    BlockedCategory,
    ProjectStatus,
    StatusCategory,
    TaskPriority,
)
from app.common.validation import like_escape
from app.core.errors import AppError
from app.milestones import service as milestones
from app.milestones.models import Milestone
from app.notifications import events as notifications
from app.projects.membership import visible_project_ids
from app.projects.models import Project, ProjectMember
from app.sprints import service as sprints
from app.sprints.models import Sprint
from app.sprints.schemas import SprintBrief
from app.tasks import activity, statuses
from app.tasks.models import Task, TaskAttachment, TaskComment, WorkflowStatus
from app.tasks.schemas import (
    BoardColumn,
    BoardOut,
    MilestoneBrief,
    StatusBrief,
    TaskCreate,
    TaskOut,
    TaskSort,
    TaskUpdate,
    UserBrief,
    estimate_too_large,
)
from app.users.models import User

BOARD_LIMIT = 1000  # a board is never paginated; this keeps one request bounded
MAX_EXPORT_ROWS = 20_000  # an export is built in memory; this keeps one request bounded

# Fields only a PM may change vs. the ones a developer may change on an own task.
DETAIL_FIELDS = frozenset(
    {
        "title",
        "description",
        "priority",
        "labels",
        "start_date",
        "due_date",
        "estimate_value",
        "estimate_unit",
        "assignee_id",
        "reporter_id",
        "milestone_id",
        "sprint_id",
    }
)
# Part of DETAIL_FIELDS, but also editable by a developer on a task they created for themselves.
SCHEDULE_FIELDS = frozenset({"start_date", "due_date"})
# Part of DETAIL_FIELDS, but also editable by a developer on a task assigned to them.
PRIORITY_FIELDS = frozenset({"priority"})
STATUS_FIELDS = frozenset({"status_id", "blocked_reason", "blocked_category"})
_NOT_NULL_FIELDS = ("title", "priority", "labels", "status_id", "reporter_id")

Assignee = aliased(User)
Reporter = aliased(User)


def not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Task not found.")


def version_conflict() -> AppError:
    return AppError(
        409, "VERSION_CONFLICT", "The task was changed by someone else. Reload and try again."
    )


def _invalid(field: str, issue: str, message: str) -> AppError:
    return AppError(
        422,
        "VALIDATION_ERROR",
        "The request is not valid.",
        [{"field": field, "issue": issue, "message": message}],
    )


# --- reading ----------------------------------------------------------------------------------


def _count_on_task(model: type[TaskComment] | type[TaskAttachment]) -> ColumnElement[int]:
    return (
        select(func.count(model.id))
        .where(model.task_id == Task.id, model.archived_at.is_(None))
        .correlate(Task)
        .scalar_subquery()
    )


def _select_rows() -> Select[Any]:
    return (
        select(
            Task,
            WorkflowStatus,
            Project,
            Assignee,
            Reporter,
            Milestone,
            Sprint,
            _count_on_task(TaskComment),
            _count_on_task(TaskAttachment),
        )
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .join(Project, Project.id == Task.project_id)
        .outerjoin(Assignee, Assignee.id == Task.assignee_id)
        .join(Reporter, Reporter.id == Task.reporter_id)
        .outerjoin(Milestone, Milestone.id == Task.milestone_id)
        .outerjoin(Sprint, Sprint.id == Task.sprint_id)
        .execution_options(populate_existing=True)  # never return a stale object after commit
    )


def _brief(user: User) -> UserBrief:
    return UserBrief(id=user.id, name=user.name, email=user.email)


def _to_out(
    task: Task,
    status: WorkflowStatus,
    project: Project,
    assignee: User | None,
    reporter: User,
    milestone: Milestone | None = None,
    sprint: Sprint | None = None,
    comment_count: int = 0,
    attachment_count: int = 0,
) -> TaskOut:
    return TaskOut(
        id=task.id,
        key=task.key,
        external_key=task.external_key,
        project_id=task.project_id,
        project_name=project.name,
        title=task.title,
        description=task.description,
        status=StatusBrief(id=status.id, name=status.name, category=status.category),
        priority=task.priority,
        labels=list(task.labels),
        start_date=task.start_date,
        due_date=task.due_date,
        estimate_value=task.estimate_value,
        estimate_unit=task.estimate_unit,
        assignee=_brief(assignee) if assignee else None,
        reporter=_brief(reporter),
        milestone_id=task.milestone_id,
        sprint_id=task.sprint_id,
        milestone=(
            MilestoneBrief(
                id=milestone.id,
                code=milestone.code,
                name=milestone.name,
                due_date=milestone.due_date,
            )
            if milestone
            else None
        ),
        sprint=(
            SprintBrief(id=sprint.id, number=sprint.number, name=sprint.name, state=sprint.state)
            if sprint
            else None
        ),
        blocked_reason=task.blocked_reason,
        blocked_category=task.blocked_category,
        blocked_at=task.blocked_at,
        completed_at=task.completed_at,
        created_at=task.created_at,
        updated_at=task.updated_at,
        archived_at=task.archived_at,
        comment_count=comment_count,
        attachment_count=attachment_count,
        version=task.version,
    )


async def get_task_out(session: AsyncSession, task_id: uuid.UUID) -> TaskOut:
    row = (await session.execute(_select_rows().where(Task.id == task_id))).first()
    if row is None:
        raise not_found()
    return _to_out(*row)


async def get_task(session: AsyncSession, task_id: uuid.UUID) -> Task:
    task = await session.get(Task, task_id)
    if task is None:
        raise not_found()
    return task


class TaskFilters:
    """The filters shared by the project list, the board and GET /tasks."""

    def __init__(
        self,
        *,
        q: str | None = None,
        status_ids: list[uuid.UUID] | None = None,
        categories: list[StatusCategory] | None = None,
        priorities: list[TaskPriority] | None = None,
        assignee_ids: list[uuid.UUID] | None = None,
        unassigned: bool = False,
        label: str | None = None,
        due_before: date | None = None,
        due_after: date | None = None,
        overdue: bool = False,
        milestone_id: uuid.UUID | None = None,
        sprint_id: uuid.UUID | None = None,
        backlog: bool = False,
        project_id: uuid.UUID | None = None,
        include_archived: bool = False,
    ) -> None:
        self.q = q
        self.status_ids = status_ids
        self.categories = categories
        self.priorities = priorities
        self.assignee_ids = assignee_ids
        self.unassigned = unassigned
        self.label = label
        self.due_before = due_before
        self.due_after = due_after
        self.overdue = overdue
        self.milestone_id = milestone_id
        self.sprint_id = sprint_id
        self.backlog = backlog
        self.project_id = project_id
        self.include_archived = include_archived

    def conditions(self) -> list[ColumnElement[bool]]:
        found: list[ColumnElement[bool]] = []
        if self.project_id:
            found.append(Task.project_id == self.project_id)
        if not self.include_archived:
            found.append(Task.archived_at.is_(None))
        if self.status_ids:
            found.append(Task.status_id.in_(self.status_ids))
        if self.categories:
            found.append(WorkflowStatus.category.in_([c.value for c in self.categories]))
        if self.priorities:
            found.append(Task.priority.in_([p.value for p in self.priorities]))
        # People picker: any of the chosen people; with `unassigned` too, also tasks without one.
        if self.assignee_ids and self.unassigned:
            found.append(or_(Task.assignee_id.in_(self.assignee_ids), Task.assignee_id.is_(None)))
        elif self.assignee_ids:
            found.append(Task.assignee_id.in_(self.assignee_ids))
        elif self.unassigned:
            found.append(Task.assignee_id.is_(None))
        if self.milestone_id:
            found.append(Task.milestone_id == self.milestone_id)
        if self.sprint_id:
            found.append(Task.sprint_id == self.sprint_id)
        if self.backlog:
            # No sprint; or the sprint is over and the task is not done (done ones stay in the
            # completed sprint's history, like Jira).
            found.append(
                or_(
                    Task.sprint_id.is_(None),
                    and_(
                        Task.sprint_id.not_in(sprints.open_sprint_ids()),
                        WorkflowStatus.category != StatusCategory.DONE.value,
                    ),
                )
            )
        if self.label:
            found.append(Task.labels.contains([self.label]))
        if self.due_before:
            found.append(Task.due_date < self.due_before)
        if self.due_after:
            found.append(Task.due_date > self.due_after)
        if self.overdue:  # past due and not finished
            found.append(Task.due_date < datetime.now(UTC).date())
            found.append(WorkflowStatus.category != StatusCategory.DONE.value)
        if self.q:
            pattern = f"%{like_escape(self.q.strip())}%"
            found.append(
                or_(
                    Task.title.ilike(pattern, escape="\\"),
                    Task.key.ilike(pattern, escape="\\"),
                    Task.external_key.ilike(pattern, escape="\\"),
                )
            )
        return found


_PRIORITY_RANK = case(
    {
        TaskPriority.HIGHEST.value: 0,
        TaskPriority.HIGH.value: 1,
        TaskPriority.MEDIUM.value: 2,
        TaskPriority.LOW.value: 3,
        TaskPriority.LOWEST.value: 4,
    },
    value=Task.priority,
    else_=5,
)


def _order_by(sort: TaskSort) -> list[Any]:
    descending = sort.startswith("-")
    name = sort.lstrip("-")
    column: Any = _PRIORITY_RANK if name == "priority" else getattr(Task, name)
    primary = column.desc() if descending else column.asc()
    if name == "due_date":
        primary = primary.nulls_last()
    return [primary, Task.created_at.desc(), Task.id]


def scope_for_member(user: User) -> ColumnElement[bool]:
    """Tasks of the active projects the user reaches (member, or account manager of the client)."""
    return Task.project_id.in_(visible_project_ids(user))


def _list_conditions(
    filters: TaskFilters, scope: ColumnElement[bool] | None
) -> list[ColumnElement[bool]]:
    """The filters plus the visibility rules. Lists and the export both use this, so an
    export can never contain more than the list shows."""
    conditions = filters.conditions()
    if scope is not None:
        conditions.append(scope)
    if filters.project_id is None:
        # cross-project lists skip archived and cancelled projects
        conditions.append(Project.archived_at.is_(None))
        conditions.append(Project.status != ProjectStatus.CANCELLED.value)
    return conditions


async def list_tasks(
    session: AsyncSession,
    filters: TaskFilters,
    *,
    sort: TaskSort,
    page: int,
    page_size: int,
    scope: ColumnElement[bool] | None = None,
) -> tuple[list[TaskOut], int]:
    conditions = _list_conditions(filters, scope)
    total = (
        await session.scalar(
            select(func.count(Task.id))
            .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
            .join(Project, Project.id == Task.project_id)
            .where(*conditions)
        )
        or 0
    )
    rows = await session.execute(
        _select_rows()
        .where(*conditions)
        .order_by(*_order_by(sort))
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return [_to_out(*row) for row in rows.all()], total


_FOCUS_RANK = case(
    {
        StatusCategory.IN_PROGRESS.value: 0,
        StatusCategory.BLOCKED.value: 1,
        StatusCategory.TODO.value: 2,
        StatusCategory.BACKLOG.value: 3,
    },
    value=WorkflowStatus.category,
    else_=4,
)


async def focus_tasks(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    limit: int,
    scope: ColumnElement[bool] | None = None,
) -> tuple[list[TaskOut], int]:
    """My Work "My Focus": the user's open tasks, work in progress first, then by priority and
    due date. Same visibility as GET /me/tasks (archived and cancelled projects left out)."""
    filters = TaskFilters(assignee_ids=[user_id])
    conditions = _list_conditions(filters, scope)
    conditions.append(WorkflowStatus.category != StatusCategory.DONE.value)
    total = (
        await session.scalar(
            select(func.count(Task.id))
            .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
            .join(Project, Project.id == Task.project_id)
            .where(*conditions)
        )
        or 0
    )
    rows = await session.execute(
        _select_rows()
        .where(*conditions)
        .order_by(
            _FOCUS_RANK,
            _PRIORITY_RANK,
            Task.due_date.asc().nulls_last(),
            Task.created_at.desc(),
            Task.id,
        )
        .limit(limit)
    )
    return [_to_out(*row) for row in rows.all()], total


async def export_tasks(
    session: AsyncSession, filters: TaskFilters, *, scope: ColumnElement[bool] | None = None
) -> list[TaskOut]:
    """Every task the filters match (no paging), oldest first so a re-import keeps the order."""
    rows = await session.execute(
        _select_rows()
        .where(*_list_conditions(filters, scope))
        # Tasks made in one transaction (an import) share a timestamp: the key number decides.
        .order_by(Task.created_at, func.length(Task.key), Task.key)
        .limit(MAX_EXPORT_ROWS + 1)
    )
    tasks = [_to_out(*row) for row in rows.all()]
    if len(tasks) > MAX_EXPORT_ROWS:
        raise AppError(
            422,
            "EXPORT_TOO_LARGE",
            f"More than {MAX_EXPORT_ROWS} tasks match. Narrow the filters and try again.",
        )
    return tasks


async def board(
    session: AsyncSession, project_id: uuid.UUID, filters: TaskFilters, sort: TaskSort
) -> BoardOut:
    conditions = filters.conditions()
    rows = await session.execute(
        _select_rows().where(*conditions).order_by(*_order_by(sort)).limit(BOARD_LIMIT)
    )
    by_status: dict[uuid.UUID, list[TaskOut]] = {}
    for row in rows.all():
        by_status.setdefault(row[1].id, []).append(_to_out(*row))
    columns = [
        BoardColumn(
            status=status,
            total=len(by_status.get(status.id, [])),
            tasks=by_status.get(status.id, []),
        )
        for status in await statuses.list_statuses(session, project_id)
    ]
    return BoardOut(columns=columns, total=sum(c.total for c in columns))


# --- writing ----------------------------------------------------------------------------------


async def _check_assignee(
    session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID, field: str = "assignee_id"
) -> None:
    """The assignee (or reporter) must be an active user AND a member of the project (add them
    as a member first). Assigning never adds anyone to the project."""
    eligible = await session.scalar(
        select(User.id).where(
            User.id == user_id, User.is_active.is_(True), joins_projects_condition()
        )
    )
    if eligible is None:
        raise _invalid(field, "unknown_user", "The person must be an active project worker.")
    member_id = await session.scalar(
        select(ProjectMember.id).where(
            ProjectMember.project_id == project_id, ProjectMember.user_id == user_id
        )
    )
    if member_id is None:
        raise _invalid(field, "not_a_member", "The person must be a member of the project.")


def apply_status(
    task: Task,
    status: WorkflowStatus,
    blocked_reason: str | None,
    blocked_category: BlockedCategory | None = None,
) -> None:
    """Set the status and keep completed_at / blocked_* consistent with its category.

    Blocked: the category given, else the one the task has, else `other`. Not blocked: reason,
    time and category are cleared. Validates first, so a rejected request changes nothing.
    """
    now = datetime.now(UTC)
    reason = (blocked_reason or "").strip()
    is_blocked = status.category == StatusCategory.BLOCKED.value
    if is_blocked and not reason:
        raise _invalid("blocked_reason", "required", "A reason is required for a blocked status.")
    task.status_id = status.id
    if status.category == StatusCategory.DONE.value:
        task.completed_at = task.completed_at or now
    else:
        task.completed_at = None
    task.blocked_reason = reason if is_blocked else None
    task.blocked_at = (task.blocked_at or now) if is_blocked else None
    if is_blocked:
        category = blocked_category or task.blocked_category or BlockedCategory.OTHER
        task.blocked_category = BlockedCategory(category).value
    else:
        task.blocked_category = None


async def create_task(
    session: AsyncSession, project: Project, user: User, data: TaskCreate, *, lead_rights: bool
) -> TaskOut:
    assignee_id = data.assignee_id
    if not lead_rights:
        if assignee_id not in (None, user.id):
            raise AppError(403, "FORBIDDEN", "Developers can only assign tasks to themselves.")
        assignee_id = user.id
    if assignee_id is not None:
        await _check_assignee(session, project.id, assignee_id)
    if data.milestone_id is not None:
        if not lead_rights:
            raise AppError(403, "FORBIDDEN", "Only project leads link tasks to milestones.")
        await milestones.check_milestone(session, project.id, data.milestone_id)
    if data.sprint_id is not None:
        if not lead_rights:
            raise AppError(403, "FORBIDDEN", "Only project leads put tasks into sprints.")
        await sprints.check_sprint(session, project.id, data.sprint_id)
    if data.reporter_id is not None and data.reporter_id != user.id:
        if not lead_rights:
            raise AppError(403, "FORBIDDEN", "Only project leads choose the reporter.")
        await _check_assignee(session, project.id, data.reporter_id, "reporter_id")

    if data.status_id is not None:
        status = await statuses.get_status(session, project.id, data.status_id)
    else:
        status = await default_status(session, project.id)

    # Atomic key number. The UPDATE locks the project row until commit, so keys never repeat.
    projects = Project.__table__
    number = await session.scalar(
        update(projects)  # type: ignore[arg-type]
        .where(projects.c.id == project.id)
        .values(task_counter=projects.c.task_counter + 1)
        .returning(projects.c.task_counter)
    )
    task = Task(
        project_id=project.id,
        key=f"{project.code}-{number}",
        title=data.title,
        description=data.description,
        status_id=status.id,
        priority=data.priority.value,
        labels=data.labels,
        start_date=data.start_date,
        due_date=data.due_date,
        estimate_value=data.estimate_value,
        estimate_unit=data.estimate_unit.value if data.estimate_unit else None,
        assignee_id=assignee_id,
        milestone_id=data.milestone_id,
        sprint_id=data.sprint_id,
        created_by=user.id,
        reporter_id=data.reporter_id or user.id,
    )
    apply_status(task, status, data.blocked_reason, data.blocked_category)
    session.add(task)
    try:
        await session.flush()
        activity.record(session, task.id, user.id, "created")
        await notifications.task_created(session, user, task)
        await milestones.sync_completion(session, user, [task.milestone_id])
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(409, "CONFLICT", "The task could not be saved. Try again.") from None
    return await get_task_out(session, task.id)


async def default_status(session: AsyncSession, project_id: uuid.UUID) -> WorkflowStatus:
    todo = await session.scalar(
        select(WorkflowStatus)
        .where(
            WorkflowStatus.project_id == project_id,
            WorkflowStatus.category == StatusCategory.TODO.value,
        )
        .order_by(WorkflowStatus.position)
        .limit(1)
    )
    if todo is not None:
        return todo
    first = await session.scalar(
        select(WorkflowStatus)
        .where(WorkflowStatus.project_id == project_id)
        .order_by(WorkflowStatus.position)
        .limit(1)
    )
    if first is None:
        raise AppError(409, "NO_STATUSES", "The project has no statuses. Add one first.")
    return first


async def _user_name(session: AsyncSession, user_id: uuid.UUID | None) -> str | None:
    if user_id is None:
        return None
    return await session.scalar(select(User.name).where(User.id == user_id))


async def update_task(session: AsyncSession, task: Task, data: TaskUpdate, actor: User) -> TaskOut:
    if data.version != task.version:
        raise version_conflict()
    changes = data.model_dump(exclude={"version"}, exclude_unset=True)
    for field in _NOT_NULL_FIELDS:
        if field in changes and changes[field] is None:
            raise _invalid(field, "required", f"{field} cannot be empty.")

    start = changes.get("start_date", task.start_date)
    due = changes.get("due_date", task.due_date)
    if start and due and due < start:
        raise _invalid("due_date", "before_start", "due_date must not be before start_date.")
    estimate_value = changes.get("estimate_value", task.estimate_value)
    estimate_unit = changes.get("estimate_unit", task.estimate_unit)
    if (estimate_value is None) != (estimate_unit is None):
        raise _invalid(
            "estimate_unit",
            "pair_required",
            "estimate_value and estimate_unit must be set or cleared together.",
        )
    # Checked on the merged values: changing only the unit (90 hours -> weeks) must not
    # get past the cap of the new unit.
    if "estimate_value" in changes or "estimate_unit" in changes:
        too_large = estimate_too_large(estimate_value, estimate_unit)
        if too_large:
            raise _invalid("estimate_value", "too_large", too_large)
    if changes.get("milestone_id") is not None and changes["milestone_id"] != task.milestone_id:
        await milestones.check_milestone(session, task.project_id, changes["milestone_id"])
    sprint_change: list[str | None] | None = None
    if "sprint_id" in changes and changes["sprint_id"] != task.sprint_id:
        if changes["sprint_id"] is not None:
            await sprints.check_sprint(session, task.project_id, changes["sprint_id"])
        names = await sprints.sprint_names(session, {task.sprint_id, changes["sprint_id"]})
        sprint_change = [
            names.get(task.sprint_id) if task.sprint_id else None,
            names.get(changes["sprint_id"]) if changes["sprint_id"] else None,
        ]
    new_assignee_id = changes.get("assignee_id")
    if new_assignee_id is not None and new_assignee_id != task.assignee_id:
        await _check_assignee(session, task.project_id, new_assignee_id)
    if "reporter_id" in changes and changes["reporter_id"] != task.reporter_id:
        await _check_assignee(session, task.project_id, changes["reporter_id"], "reporter_id")

    # Do every lookup and check before touching the task, so a rejected request leaves it as is.
    old_status = await session.get(WorkflowStatus, task.status_id)
    assert old_status is not None
    old_assignee = await _user_name(session, task.assignee_id)
    old_assignee_id = task.assignee_id
    old_milestone_id = task.milestone_id
    old_reporter = await _user_name(session, task.reporter_id)
    new_reporter = (
        await _user_name(session, changes["reporter_id"])
        if "reporter_id" in changes
        else old_reporter
    )
    before = activity.snapshot(task, old_status.name, old_assignee, old_reporter)
    new_assignee = (
        await _user_name(session, changes["assignee_id"])
        if "assignee_id" in changes
        else old_assignee
    )
    new_status: WorkflowStatus | None = None
    if changes.keys() & STATUS_FIELDS:
        if "status_id" in changes:
            new_status = await statuses.get_status(session, task.project_id, changes["status_id"])
        else:
            new_status = await session.get(WorkflowStatus, task.status_id)
            assert new_status is not None
        reason = changes["blocked_reason"] if "blocked_reason" in changes else task.blocked_reason
        apply_status(task, new_status, reason, changes.get("blocked_category"))
    for field in DETAIL_FIELDS & changes.keys():
        value = changes[field]
        if field in ("priority", "estimate_unit") and value is not None:
            value = value.value
        setattr(task, field, value)
    changed = activity.diff(
        before,
        activity.snapshot(task, (new_status or old_status).name, new_assignee, new_reporter),
    )
    if sprint_change is not None:
        changed["sprint"] = sprint_change
    if changed:
        activity.record(session, task.id, actor.id, "updated", changed)
        await notifications.task_changed(
            session,
            actor,
            task,
            fields=sorted(changed),
            old_assignee_id=old_assignee_id,
            status=(new_status or old_status).name if "status" in changed else None,
            became_blocked=new_status is not None
            and new_status.category == StatusCategory.BLOCKED.value
            and old_status.category != StatusCategory.BLOCKED.value,
        )

    if changes.keys() & (STATUS_FIELDS | {"milestone_id"}):
        await milestones.sync_completion(session, actor, [old_milestone_id, task.milestone_id])

    try:
        await session.commit()
    except StaleDataError:
        await session.rollback()
        raise version_conflict() from None
    return await get_task_out(session, task.id)


async def assign_task(
    session: AsyncSession, task: Task, assignee_id: uuid.UUID | None, version: int, actor: User
) -> TaskOut:
    """Assign, reassign or (with None) unassign. The assignee must be a project member."""
    if version != task.version:
        raise version_conflict()
    if assignee_id != task.assignee_id:  # same assignee: nothing to save, version stays
        if assignee_id is not None:
            await _check_assignee(session, task.project_id, assignee_id)
        names = [
            await _user_name(session, task.assignee_id),
            await _user_name(session, assignee_id),
        ]
        activity.record(session, task.id, actor.id, "updated", {"assignee": names})
        old_assignee_id = task.assignee_id
        task.assignee_id = assignee_id
        await notifications.task_changed(
            session,
            actor,
            task,
            fields=["assignee"],
            old_assignee_id=old_assignee_id,
            status=None,
            became_blocked=False,
        )
        try:
            await session.commit()
        except StaleDataError:
            await session.rollback()
            raise version_conflict() from None
    return await get_task_out(session, task.id)


async def archive_task(session: AsyncSession, task: Task, actor: User) -> None:
    """Soft delete: hidden from lists, data kept. Archiving twice is harmless."""
    if task.archived_at is None:
        task.archived_at = datetime.now(UTC)
        activity.record(session, task.id, actor.id, "archived")
        # an archived task no longer counts: the rest may now all be done
        await milestones.sync_completion(session, actor, [task.milestone_id])
        await session.commit()
