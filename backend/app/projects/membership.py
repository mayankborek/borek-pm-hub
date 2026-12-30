"""Membership lookups used by auth. Other modules call these instead of touching the tables."""

import uuid
from dataclasses import dataclass, replace

from sqlalchemy import Select, select, union
from sqlalchemy.ext.asyncio import AsyncSession

from app.access_policy.models import ProjectPermissionSetting
from app.auth.permissions import (
    Resource,
    has_lead_rights,
    is_account_manager,
    may_lead_projects,
    sees_all_projects,
)
from app.auth.policy import action_overrides
from app.common.enums import ProjectRole, ProjectType
from app.organisations.models import OrganisationAccountManager
from app.projects.models import Project, ProjectMember
from app.users.models import User


@dataclass(frozen=True)
class ProjectAccess:
    """What the user is in this project, as `can()` needs it."""

    is_member: bool = False
    is_project_lead: bool = False
    is_account_manager: bool = False
    is_internal_reader: bool = False  # an Account Manager on an internal project
    is_client_project: bool = False
    overrides: tuple[tuple[str, bool], ...] = ()  # the user's switches here (Admin screen 10)

    def resource(
        self,
        project_id: uuid.UUID,
        *,
        assignee_id: uuid.UUID | None = None,
        creator_id: uuid.UUID | None = None,
    ) -> Resource:
        return Resource(
            project_id=project_id,
            is_member=self.is_member,
            is_project_lead=self.is_project_lead,
            is_account_manager=self.is_account_manager,
            is_internal_reader=self.is_internal_reader,
            is_client_project=self.is_client_project,
            overrides=self.overrides,
            assignee_id=assignee_id,
            creator_id=creator_id,
        )


def assigned_clients(user: User) -> Select[tuple[uuid.UUID]]:
    """The client organisations assigned to this Account Manager."""
    return select(OrganisationAccountManager.organisation_id).where(
        OrganisationAccountManager.user_id == user.id
    )


def internal_project_ids() -> Select[tuple[uuid.UUID]]:
    """Every active internal project: Account Managers read them all (Mayank 11.12.2026)."""
    return select(Project.id).where(
        Project.project_type == ProjectType.INTERNAL.value, Project.archived_at.is_(None)
    )


def oversight_project_ids(user: User) -> Select[tuple[uuid.UUID]]:
    """Projects in the user's oversight views (portfolio with money, oversight dashboard): an
    Account Manager only their clients' active projects, never ones they merely belong to."""
    if is_account_manager(user):
        return select(Project.id).where(
            Project.client_organisation_id.in_(assigned_clients(user)),
            Project.archived_at.is_(None),
        )
    return visible_project_ids(user)


def overview_project_ids(
    user: User, *, include_archived: bool = False
) -> Select[tuple[uuid.UUID]] | None:
    """Projects on the Portfolio overview (status board readers): None = every project for a
    Manager; an Account Manager their clients' projects and every internal project; a PM the
    projects they lead; nobody else any. Archived ones are left out, except with
    `include_archived` (opening one project's Health report): then a PM also gets the archived
    projects they led or archived, as in `_membership_access`."""
    if sees_all_projects(user):
        return None
    if is_account_manager(user):
        both = union(oversight_project_ids(user), internal_project_ids()).subquery()
        return select(both.c[0])
    if may_lead_projects(user):
        led = (
            select(ProjectMember.project_id)
            .join(Project, Project.id == ProjectMember.project_id)
            .where(
                ProjectMember.user_id == user.id,
                ProjectMember.project_role == ProjectRole.PROJECT_LEAD.value,
            )
        )
        if not include_archived:
            return led.where(Project.archived_at.is_(None))
        both = union(led, select(Project.id).where(Project.archived_by == user.id)).subquery()
        return select(both.c[0])
    return select(Project.id).where(Project.id.is_(None))  # nothing


def visible_project_ids(user: User) -> Select[tuple[uuid.UUID]]:
    """Active projects the user reaches without seeing everything: an Account Manager those of
    their clients, every internal one and the ones they are a member of; everyone else the ones
    they are a member of."""
    member_of = (
        select(ProjectMember.project_id)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(ProjectMember.user_id == user.id, Project.archived_at.is_(None))
    )
    if is_account_manager(user):
        clients = select(Project.id).where(
            Project.client_organisation_id.in_(assigned_clients(user)),
            Project.archived_at.is_(None),
        )
        every = union(clients, internal_project_ids(), member_of).subquery()
        return select(every.c[0])
    return member_of


async def project_access(session: AsyncSession, user: User, project: Project) -> ProjectAccess:
    """What the user is in the project, with their own switches there (Administrator screen
    10) when an administrator set any."""
    access = replace(
        await _membership_access(session, user, project),
        is_client_project=project.project_type == ProjectType.EXTERNAL.value,
    )
    if not (access.is_member or access.is_account_manager):
        return access
    rows = await session.execute(
        select(ProjectPermissionSetting.permission, ProjectPermissionSetting.enabled).where(
            ProjectPermissionSetting.project_id == project.id,
            ProjectPermissionSetting.user_id == user.id,
        )
    )
    saved = {permission: enabled for permission, enabled in rows.all()}
    if not saved:
        return access
    return replace(access, overrides=action_overrides(saved))


async def access_by_project(
    session: AsyncSession, user: User, projects: list[Project]
) -> dict[uuid.UUID, ProjectAccess]:
    """`project_access` for many projects that are not archived, with a fixed number of queries."""
    ids = [p.id for p in projects]
    if not ids:
        return {}
    member_rows = await session.execute(
        select(ProjectMember.project_id, ProjectMember.project_role).where(
            ProjectMember.user_id == user.id, ProjectMember.project_id.in_(ids)
        )
    )
    roles = {pid: role for pid, role in member_rows.all()}
    account_manager = is_account_manager(user)
    clients = set(await session.scalars(assigned_clients(user))) if account_manager else set()
    saved: dict[uuid.UUID, dict[str, bool]] = {}
    for pid, permission, enabled in (
        await session.execute(
            select(
                ProjectPermissionSetting.project_id,
                ProjectPermissionSetting.permission,
                ProjectPermissionSetting.enabled,
            ).where(
                ProjectPermissionSetting.user_id == user.id,
                ProjectPermissionSetting.project_id.in_(ids),
            )
        )
    ).all():
        saved.setdefault(pid, {})[permission] = enabled
    found = {}
    for project in projects:
        member = project.id in roles
        assigned = project.client_organisation_id in clients
        found[project.id] = ProjectAccess(
            is_member=member,
            is_project_lead=(
                not account_manager and roles.get(project.id) == ProjectRole.PROJECT_LEAD.value
            ),
            is_account_manager=assigned,
            is_internal_reader=(
                account_manager and project.project_type == ProjectType.INTERNAL.value
            ),
            is_client_project=project.project_type == ProjectType.EXTERNAL.value,
            overrides=(
                action_overrides(saved[project.id])
                if project.id in saved and (member or assigned)
                else ()
            ),
        )
    return found


async def _membership_access(session: AsyncSession, user: User, project: Project) -> ProjectAccess:
    """Membership counts in active projects. An archived project stays visible (read-only: every
    write refuses it) only to a PM who led it or archived it. An Account Manager reaches the
    active projects of their clients and reads every active internal project."""
    if is_account_manager(user):
        if project.archived_at is not None:
            return ProjectAccess()
        assigned = project.client_organisation_id is not None and (
            await session.scalar(
                select(OrganisationAccountManager.id).where(
                    OrganisationAccountManager.user_id == user.id,
                    OrganisationAccountManager.organisation_id == project.client_organisation_id,
                )
            )
            is not None
        )
        member = await session.scalar(
            select(ProjectMember.id).where(
                ProjectMember.user_id == user.id, ProjectMember.project_id == project.id
            )
        )
        # Never project lead, even if a lead row slipped in.
        return ProjectAccess(
            is_member=member is not None,
            is_account_manager=assigned,
            is_internal_reader=project.project_type == ProjectType.INTERNAL.value,
        )
    role = await session.scalar(
        select(ProjectMember.project_role).where(
            ProjectMember.user_id == user.id, ProjectMember.project_id == project.id
        )
    )
    is_lead = role == ProjectRole.PROJECT_LEAD.value
    if project.archived_at is None:
        return ProjectAccess(is_member=role is not None, is_project_lead=is_lead)
    if may_lead_projects(user) and (is_lead or project.archived_by == user.id):
        return ProjectAccess(is_member=True, is_project_lead=True)
    return ProjectAccess()


async def lead_rights_in(session: AsyncSession, user: User, project_id: uuid.UUID) -> bool:
    """Whether the user may do the lead's work in this project."""
    project = await session.get(Project, project_id)
    if project is None:
        return False
    access = await project_access(session, user, project)
    return has_lead_rights(user, is_project_lead=access.is_project_lead)


@dataclass(frozen=True)
class Membership:
    project_id: uuid.UUID
    project_code: str
    project_name: str
    project_role: str


async def list_memberships(session: AsyncSession, user_id: uuid.UUID) -> list[Membership]:
    """The user's projects, excluding archived ones."""
    rows = await session.execute(
        select(Project.id, Project.code, Project.name, ProjectMember.project_role)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(ProjectMember.user_id == user_id, Project.archived_at.is_(None))
        .order_by(Project.code)
    )
    return [Membership(*row) for row in rows.all()]


async def is_member(session: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID) -> bool:
    row = await session.execute(
        select(ProjectMember.id)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(
            ProjectMember.user_id == user_id,
            ProjectMember.project_id == project_id,
            Project.archived_at.is_(None),
        )
    )
    return row.first() is not None


async def project_role(
    session: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID
) -> str | None:
    """The user's role in an active project, or None when they are not a member."""
    return await session.scalar(
        select(ProjectMember.project_role)
        .join(Project, Project.id == ProjectMember.project_id)
        .where(
            ProjectMember.user_id == user_id,
            ProjectMember.project_id == project_id,
            Project.archived_at.is_(None),
        )
    )
