"""Project business rules. Routers check permissions; this module checks data and uses the DB."""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.audit.service import record_audit
from app.auth.permissions import (
    Action,
    account_manager_condition,
    can,
    joins_projects_condition,
    may_lead_projects,
    require,
    sees_all_projects,
    works_on_tasks_condition,
)
from app.common.enums import (
    MembershipSource,
    OrganisationType,
    ProjectRole,
    ProjectStatus,
    RagStatus,
    ReportState,
    StatusCategory,
)
from app.common.validation import like_escape
from app.core.config import Settings
from app.core.errors import AppError
from app.notifications import events as notification_events
from app.organisations import members as organisation_members
from app.organisations import service as organisation_service
from app.organisations.models import Organisation
from app.organisations.schemas import OrganisationBrief, OrganisationCreate
from app.picklists import service as picklists
from app.picklists.models import PicklistKey
from app.preprojects.models import OfferStatus, ProjectOffer, ProjectOfferVersion
from app.projects.membership import project_access, visible_project_ids
from app.projects.models import Project, ProjectClientContact, ProjectMember
from app.projects.schemas import (
    CategoryOut,
    MemberIn,
    ProjectCreate,
    ProjectUpdate,
    TaskSummary,
)
from app.reporting.models import StatusReport
from app.tasks import activity, statuses
from app.tasks.models import Task, WorkflowStatus
from app.users.models import User


def _text(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)


def not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "Project not found.")


def version_conflict() -> AppError:
    return AppError(
        409, "VERSION_CONFLICT", "The project was changed by someone else. Reload and try again."
    )


async def client_organisations(
    session: AsyncSession, projects: list[Project]
) -> dict[uuid.UUID | None, OrganisationBrief]:
    """The customers of these projects, by id, in one query."""
    ids = {p.client_organisation_id for p in projects if p.client_organisation_id}
    if not ids:
        return {}
    rows = await session.execute(
        select(Organisation.id, Organisation.name).where(Organisation.id.in_(ids))
    )
    return {row.id: OrganisationBrief(id=row.id, name=row.name) for row in rows.all()}


async def check_client_organisation(session: AsyncSession, organisation_id: uuid.UUID) -> None:
    organisation = await session.get(Organisation, organisation_id)
    if (
        organisation is None
        or organisation.archived_at is not None
        or organisation.type != OrganisationType.CLIENT.value
    ):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "The request is not valid.",
            [
                {
                    "field": "client_organisation_id",
                    "issue": "unknown_client",
                    "message": "This is not an active client organisation.",
                }
            ],
        )


async def get_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise not_found()
    return project


async def get_active_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await get_project(session, project_id)
    if project.archived_at is not None:
        raise AppError(409, "PROJECT_ARCHIVED", "The project is archived.")
    return project


def ensure_writable(project: Project) -> None:
    """Archived and cancelled projects are read-only. A cancelled one opens again when the PM
    sets another status (PATCH /projects/{id} stays allowed for that)."""
    if project.archived_at is not None:
        raise AppError(409, "PROJECT_ARCHIVED", "The project is archived.")
    if project.status == ProjectStatus.CANCELLED.value:
        raise AppError(
            409,
            "PROJECT_CANCELLED",
            "The project is cancelled. Set it to another status to make changes.",
        )


async def get_writable_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await get_project(session, project_id)
    ensure_writable(project)
    return project


async def authorize(
    session: AsyncSession,
    user: User,
    project_id: uuid.UUID,
    action: Action,
    *,
    writable: bool = False,
) -> Project:
    """Load the project and apply `action`: people who cannot see the project get 404. With
    `writable`, archived and cancelled projects are refused too."""
    project = await get_project(session, project_id)
    access = await project_access(session, user, project)
    require(user, action, access.resource(project_id))
    if writable:
        ensure_writable(project)
    return project


async def allowed_in(session: AsyncSession, user: User, project: Project, action: Action) -> bool:
    access = await project_access(session, user, project)
    return can(user, action, access.resource(project.id))


async def _load_members(
    session: AsyncSession, project_id: uuid.UUID
) -> list[tuple[ProjectMember, User]]:
    rows = await session.execute(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project_id)
        .order_by(User.name, User.email)
    )
    return [(member, user) for member, user in rows.all()]


async def list_members(
    session: AsyncSession, project_id: uuid.UUID
) -> list[tuple[ProjectMember, User]]:
    return await _load_members(session, project_id)


def summary_columns() -> tuple[ColumnElement[int], ...]:
    """Aggregate columns (total, completed, in progress, blocked, overdue) over tasks joined with
    their status. Callers add the joins, filters and grouping; `make_summary` reads the row."""
    today = datetime.now(UTC).date()
    done = StatusCategory.DONE.value

    def count_where(condition: ColumnElement[bool]) -> ColumnElement[int]:
        return func.count(case((condition, 1)))

    return (
        func.count(Task.id),
        count_where(WorkflowStatus.category == done),
        count_where(WorkflowStatus.category == StatusCategory.IN_PROGRESS.value),
        count_where(WorkflowStatus.category == StatusCategory.BLOCKED.value),
        count_where(and_(Task.due_date < today, WorkflowStatus.category != done)),
    )


def make_summary(
    total: int, completed: int, in_progress: int, blocked: int, overdue: int
) -> TaskSummary:
    return TaskSummary(
        total=total,
        completed=completed,
        in_progress=in_progress,
        blocked=blocked,
        overdue=overdue,
        completion_percent=round(100 * completed / total) if total else 0,
    )


async def task_summaries(
    session: AsyncSession, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, TaskSummary]:
    """Counts per project in one query. Projects without tasks are absent (use `TaskSummary()`)."""
    if not project_ids:
        return {}
    rows = await session.execute(
        select(Task.project_id, *summary_columns())
        .join(WorkflowStatus, WorkflowStatus.id == Task.status_id)
        .where(Task.project_id.in_(project_ids), Task.archived_at.is_(None))
        .group_by(Task.project_id)
    )
    return {project_id: make_summary(*counts) for project_id, *counts in rows.all()}


_HEALTH_OF_RAG = {
    RagStatus.GREEN.value: "on_track",
    RagStatus.AMBER.value: "at_risk",
    RagStatus.RED.value: "off_track",
}


async def latest_health(
    session: AsyncSession, project_ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """Per project: the health of the newest published status report (same rule as the client
    portal: by report date, then publishing time). Projects without one are absent."""
    if not project_ids:
        return {}
    rows = await session.execute(
        select(StatusReport.project_id, StatusReport.rag)
        .where(
            StatusReport.project_id.in_(project_ids),
            StatusReport.state == ReportState.PUBLISHED.value,
            StatusReport.archived_at.is_(None),
        )
        .order_by(
            StatusReport.project_id,
            StatusReport.report_date.desc(),
            StatusReport.published_at.desc(),
            StatusReport.id,
        )
        .distinct(StatusReport.project_id)
    )
    return {pid: _HEALTH_OF_RAG[rag] for pid, rag in rows.all() if rag in _HEALTH_OF_RAG}


async def list_projects(
    session: AsyncSession,
    user: User,
    *,
    q: str | None,
    status: str | None,
    include_archived: bool,
    page: int,
    page_size: int,
    project_type: str | None = None,
    priority: str | None = None,
    category: str | None = None,
) -> tuple[list[Project], int]:
    """Managers see every project; everyone else the ones they are a member of. With
    `include_archived` a PM also gets the archived projects they led or archived."""
    conditions: list[ColumnElement[bool]] = []
    if not sees_all_projects(user):
        active_mine = Project.id.in_(visible_project_ids(user))
        if include_archived and may_lead_projects(user):
            led = Project.id.in_(
                select(ProjectMember.project_id).where(
                    ProjectMember.user_id == user.id,
                    ProjectMember.project_role == ProjectRole.PROJECT_LEAD.value,
                )
            )
            conditions.append(or_(active_mine, led, Project.archived_by == user.id))
        else:
            conditions.append(active_mine)
    elif not include_archived:
        conditions.append(Project.archived_at.is_(None))
    if status:
        conditions.append(Project.status == status)
    if project_type:
        conditions.append(Project.project_type == project_type)
    if priority:
        conditions.append(Project.priority == priority)
    if category and category.strip():
        conditions.append(func.lower(Project.category) == category.strip().lower())
    if q:
        pattern = f"%{like_escape(q.strip())}%"
        conditions.append(
            or_(Project.name.ilike(pattern, escape="\\"), Project.code.ilike(pattern, escape="\\"))
        )

    total = await session.scalar(select(func.count(Project.id)).where(*conditions)) or 0
    rows = await session.scalars(
        select(Project)
        .where(*conditions)
        .order_by(Project.code)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return list(rows), total


async def check_member_users(session: AsyncSession, members: list[MemberIn]) -> None:
    ids = [m.user_id for m in members]
    if len(set(ids)) != len(ids):
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "A user can only be added once.",
            [{"field": "members", "issue": "duplicate_user", "message": "Duplicate user."}],
        )
    if not ids:
        return
    found = set(
        await session.scalars(
            select(User.id).where(
                User.id.in_(ids), User.is_active.is_(True), joins_projects_condition()
            )
        )
    )
    missing = [str(i) for i in ids if i not in found]
    if missing:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "Some users do not exist, are inactive or cannot work on projects.",
            [
                {"field": "members", "issue": "unknown_user", "message": f"Unknown user {i}."}
                for i in missing
            ],
        )
    leads = [m.user_id for m in members if m.project_role == ProjectRole.PROJECT_LEAD]
    if leads:
        await _refuse_account_manager_leads(session, leads)


async def _refuse_account_manager_leads(session: AsyncSession, ids: list[uuid.UUID]) -> None:
    """An Account Manager can be a project member but never its lead (role guide)."""
    found = list(
        await session.scalars(select(User.id).where(User.id.in_(ids), account_manager_condition()))
    )
    if found:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "An Account Manager cannot be project lead.",
            [
                {
                    "field": "project_role",
                    "issue": "account_manager_cannot_lead",
                    "message": f"User {i} is an Account Manager.",
                }
                for i in found
            ],
        )


def _duplicate_code(code: str) -> AppError:
    return AppError(
        409,
        "DUPLICATE_CODE",
        f"A project with code {code} already exists.",
        [{"field": "code", "issue": "duplicate", "message": "This code is already used."}],
    )


@dataclass
class NewContact:
    """The first client contact made with an external project, with its one-time link."""

    user: User
    token: str
    expires_at: datetime


async def code_taken(
    session: AsyncSession,
    code: str,
    *,
    offer_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
) -> bool:
    """Whether a project has the code, or an offer on its way to a project (other than `offer_id`,
    or the one `project_id` has itself) holds it: a locked offer could never get another one."""
    if await session.scalar(select(Project.id).where(Project.code == code)) is not None:
        return True
    query = (
        select(ProjectOffer.id)
        .join(
            ProjectOfferVersion,
            (ProjectOfferVersion.offer_id == ProjectOffer.id)
            & (ProjectOfferVersion.number == ProjectOffer.current_version),
        )
        .where(
            ProjectOffer.status != OfferStatus.ACCEPTED.value,
            ProjectOfferVersion.form["project_code"].astext == code,
        )
        .limit(1)
    )
    if offer_id is not None:
        query = query.where(ProjectOffer.id != offer_id)
    if project_id is not None:
        query = query.where(ProjectOffer.project_id.is_distinct_from(project_id))
    return await session.scalar(query) is not None


def code_from_name(name: str) -> str:
    """The first letters of the words, at most 4 (CR 1): “Thomas Philipps AI Offer” is TPAO. A
    single word gives its own first letters, because a code has at least 2 characters."""
    plain = unicodedata.normalize("NFKD", name.replace("ß", "ss"))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    words = re.findall(r"[A-Za-z0-9]+", plain)
    code = "".join(w[0] for w in words) if len(words) > 1 else "".join(words)
    # Nothing to take from a name in another script: a neutral code.
    return code[:4].upper() if len(code) >= 2 else "PRJ"


async def free_code(session: AsyncSession, name: str, *, offer_id: uuid.UUID | None) -> str:
    """The code for a project called `name`; when it is taken a number takes the place of the last
    letters (TPAO, TPA2, … TP10). Somebody can still take it before the project is saved."""
    base = code_from_name(name)
    if not await code_taken(session, base, offer_id=offer_id):
        return base
    for number in range(2, 1000):
        code = f"{base[: 4 - len(str(number))]}{number}"
        if not await code_taken(session, code, offer_id=offer_id):
            return code
    raise _duplicate_code(base)


async def create_project(
    session: AsyncSession,
    user: User,
    data: ProjectCreate,
    settings: Settings,
    *,
    commit: bool = True,
    offer_id: uuid.UUID | None = None,
) -> tuple[Project, NewContact | None]:
    """Create the project; with `new_client` also the client organisation and its first
    contact, all in one transaction (nothing is saved if any part fails). Commits, unless the
    caller passes `commit=False` to add more to the same transaction (a project made from an
    offer)."""
    await check_member_users(session, data.members)
    if data.client_organisation_id:
        await check_client_organisation(session, data.client_organisation_id)
    if await code_taken(session, data.code, offer_id=offer_id):
        raise _duplicate_code(data.code)

    client_id = data.client_organisation_id
    contact: NewContact | None = None
    if data.new_client is not None:
        organisation = await organisation_service.insert_organisation(
            session, user, OrganisationCreate(name=data.new_client.name)
        )
        client_id = organisation.id
        if data.new_client.contact is not None:
            person, token, expires_at = await organisation_members.insert_member(
                session, user, organisation, data.new_client.contact, settings
            )
            contact = NewContact(person, token, expires_at)

    project = Project(
        code=data.code,
        name=data.name,
        description=data.description,
        status=data.status.value,
        start_date=data.start_date,
        target_end_date=data.target_end_date,
        project_type=data.type.value,
        category=data.category,
        priority=data.priority.value,
        client_organisation_id=client_id,
        created_by=user.id,
    )
    session.add(project)
    try:
        await session.flush()  # a concurrent insert of the same code fails here
    except IntegrityError:
        await session.rollback()
        raise _duplicate_code(data.code) from None
    await statuses.create_defaults(session, project.id)
    if contact is not None:  # the first contact is the project's named client contact
        session.add(ProjectClientContact(project_id=project.id, user_id=contact.user.id))
    # The creator always leads the project, even when also listed as a plain member.
    roles = {member.user_id: member.project_role for member in data.members}
    roles[user.id] = ProjectRole.PROJECT_LEAD
    for user_id, role in roles.items():
        session.add(
            ProjectMember(
                project_id=project.id,
                user_id=user_id,
                project_role=role.value,
                source=MembershipSource.INVITATION.value,
                granted_by=user.id,
            )
        )
    # Everyone put on the new project except the creator hears about it.
    await notification_events.members_added(
        session, user, project, {uid: role.value for uid, role in roles.items() if uid != user.id}
    )
    record_audit(
        session,
        user,
        "project.created",
        "project",
        project.id,
        project_id=project.id,
        after={
            "code": project.code,
            "name": project.name,
            "type": project.project_type,
            "client_organisation_id": _text(client_id),
            "members": {str(user_id): role.value for user_id, role in roles.items()},
        },
    )
    if commit:
        await session.commit()
    return project, contact


# Fixed when the project is created. Scope and dates then change through a change request; the
# project's code, its status and its people stay editable.
LOCKED_FIELDS = (
    "name",
    "type",
    "client_organisation_id",
    "description",
    "start_date",
    "target_end_date",
)


def _refuse_locked_fields(project: Project, changes: dict[str, Any]) -> None:
    columns = {"type": "project_type"}
    changed = [
        f
        for f in LOCKED_FIELDS
        if f in changes and changes[f] != getattr(project, columns.get(f, f))
    ]
    if changed:
        raise AppError(
            409,
            "PROJECT_DETAILS_LOCKED",
            "The project details are locked. "
            "Changes to scope or dates go through a change request.",
            [{"field": f, "issue": "locked", "message": "This field is locked."} for f in changed],
        )


async def update_project(
    session: AsyncSession, user: User, project_id: uuid.UUID, data: ProjectUpdate
) -> Project:
    """Change what is not locked. A new code counts from now on: the keys of existing tasks, the
    offer and sent notifications keep the one they were made with."""
    project = await get_active_project(session, project_id)
    if data.version != project.version:
        raise version_conflict()

    changes = data.model_dump(exclude={"version"}, exclude_unset=True)
    _refuse_locked_fields(project, changes)
    if "status" in changes and changes["status"] is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "The request is not valid.",
            [{"field": "status", "issue": "required", "message": "Status cannot be empty."}],
        )
    if "priority" in changes and changes["priority"] is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "The request is not valid.",
            [{"field": "priority", "issue": "required", "message": "Priority cannot be empty."}],
        )
    if "code" in changes and changes["code"] is None:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "The request is not valid.",
            [{"field": "code", "issue": "required", "message": "Code cannot be empty."}],
        )
    code = changes.get("code", project.code)
    if code != project.code:
        # Locked before the audit record refers to it: two changes at once would block each other.
        await session.refresh(project, with_for_update=True)
        if data.version != project.version:
            raise version_conflict()
        if await code_taken(session, code, project_id=project.id):
            raise _duplicate_code(code)
        record_audit(
            session,
            user,
            "project.code_changed",
            "project",
            project.id,
            project_id=project.id,
            before={"code": project.code},
            after={"code": code},
        )
        project.code = code
    for field in ("status", "category", "priority"):
        if field in changes:
            value = changes[field]
            setattr(project, field, value if value is None or field == "category" else value.value)
    try:
        await session.commit()
    except IntegrityError:  # another project took the code at the same moment
        await session.rollback()
        raise _duplicate_code(code) from None
    except StaleDataError:
        await session.rollback()
        raise version_conflict() from None
    await session.refresh(project)  # updated_at is set by the database
    return project


async def archive_project(session: AsyncSession, project_id: uuid.UUID, actor: User) -> None:
    """Soft delete: hidden from lists, data kept. Archiving twice is harmless and keeps who
    archived it first."""
    project = await get_project(session, project_id)
    if project.archived_at is None:
        project.archived_at = datetime.now(UTC)
        project.archived_by = actor.id
        record_audit(
            session, actor, "project.archived", "project", project.id, project_id=project.id
        )
        await session.commit()


async def add_member(
    session: AsyncSession, project: Project, granted_by: User, data: MemberIn
) -> tuple[ProjectMember, User]:
    await check_member_users(session, [data])
    existing = await session.scalar(
        select(ProjectMember.id).where(
            ProjectMember.project_id == project.id, ProjectMember.user_id == data.user_id
        )
    )
    if existing is not None:
        raise AppError(409, "ALREADY_MEMBER", "The user is already a member of this project.")
    member = ProjectMember(
        project_id=project.id,
        user_id=data.user_id,
        project_role=data.project_role.value,
        source=MembershipSource.INVITATION.value,
        granted_by=granted_by.id,
    )
    session.add(member)
    await notification_events.members_added(
        session, granted_by, project, {data.user_id: data.project_role.value}
    )
    record_audit(
        session,
        granted_by,
        "member.added",
        "user",
        data.user_id,
        project_id=project.id,
        after={"project_role": data.project_role.value},
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            409, "ALREADY_MEMBER", "The user is already a member of this project."
        ) from None
    user = await session.get(User, data.user_id)
    assert user is not None
    return member, user


async def _get_member(
    session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID
) -> ProjectMember:
    member = await session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id, ProjectMember.user_id == user_id
        )
    )
    if member is None:
        raise AppError(404, "NOT_FOUND", "Member not found.")
    return member


async def _ensure_another_lead(session: AsyncSession, member: ProjectMember) -> None:
    """A project always keeps a lead who can act. Deactivated people and people whose role no
    longer works on projects do not count. The project row is locked first, so two changes at
    the same moment are handled one after the other."""
    if member.project_role != ProjectRole.PROJECT_LEAD.value:
        return
    await session.execute(
        select(Project.id).where(Project.id == member.project_id).with_for_update()
    )
    others = await session.scalar(
        select(func.count(ProjectMember.id))
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == member.project_id,
            ProjectMember.project_role == ProjectRole.PROJECT_LEAD.value,
            ProjectMember.id != member.id,
            User.is_active.is_(True),
            works_on_tasks_condition(),
        )
    )
    if not others:
        raise AppError(
            409,
            "LAST_PROJECT_LEAD",
            "A project needs at least one project lead. Make someone else lead first.",
        )


async def change_member_role(
    session: AsyncSession,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    role: ProjectRole,
    actor: User,
) -> tuple[ProjectMember, User]:
    member = await _get_member(session, project_id, user_id)
    if role == ProjectRole.PROJECT_LEAD:
        await _refuse_account_manager_leads(session, [user_id])
    if role != ProjectRole.PROJECT_LEAD:
        await _ensure_another_lead(session, member)
    if member.project_role != role.value:
        record_audit(
            session,
            actor,
            "member.role_changed",
            "user",
            user_id,
            project_id=project_id,
            before={"project_role": member.project_role},
            after={"project_role": role.value},
        )
    member.project_role = role.value
    await session.commit()
    user = await session.get(User, user_id)
    assert user is not None
    return member, user


async def remove_member(
    session: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID, actor: User
) -> None:
    """Remove the user and unassign their tasks here, so no task keeps a non-member assignee.
    Each unassigned task gets a history row."""
    member = await _get_member(session, project_id, user_id)
    await _ensure_another_lead(session, member)
    name = await session.scalar(select(User.name).where(User.id == user_id))
    task_ids = await session.scalars(
        select(Task.id).where(Task.project_id == project_id, Task.assignee_id == user_id)
    )
    for task_id in task_ids:
        activity.record(session, task_id, actor.id, "updated", {"assignee": [name, None]})
    await session.execute(
        update(Task)
        .where(Task.project_id == project_id, Task.assignee_id == user_id)
        .values(assignee_id=None, version=Task.version + 1)
    )
    record_audit(
        session,
        actor,
        "member.removed",
        "user",
        user_id,
        project_id=project_id,
        before={"project_role": member.project_role},
    )
    await session.delete(member)
    await session.commit()


async def list_categories(session: AsyncSession, q: str | None, limit: int) -> list[CategoryOut]:
    """Categories already used on active projects, most used first, so the create form can
    suggest them. Letter case is ignored when grouping; the most common spelling is shown."""
    key = func.lower(Project.category)
    count = func.count(Project.id).label("project_count")
    stmt = (
        select(func.mode().within_group(Project.category), count)
        .where(Project.category.is_not(None), Project.archived_at.is_(None))
        .group_by(key)
    )
    if q and q.strip():
        stmt = stmt.where(Project.category.ilike(f"%{like_escape(q.strip())}%", escape="\\"))
    rows = await session.execute(stmt.order_by(count.desc(), key).limit(limit))
    found = [CategoryOut(name=name, project_count=n) for name, n in rows]
    # The administrator's list (picklist) comes too, even before any project uses a value.
    seen = {c.name.lower() for c in found}
    needle = (q or "").strip().lower()
    for value in await picklists.active_values(session, PicklistKey.PROJECT_CATEGORY):
        if value.lower() not in seen and needle in value.lower() and len(found) < limit:
            found.append(CategoryOut(name=value, project_count=0))
            seen.add(value.lower())
    return found
