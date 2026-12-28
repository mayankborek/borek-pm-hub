"""Who uses the Data Management Center of a project. Every service function starts here, so an
endpoint can not skip the check.

| Role            | On which projects                                                   |
| Client          | the client projects of their own organisation (the portal's rule)   |
| Project Manager | the client projects they lead                                       |
| Account Manager | the client projects of their assigned clients                       |
| Manager         | every client project                                                |
| Developer, Administrator | none                                                       |

Internal projects do not have one. The role comes from the signed-in user, never from the request.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access_policy.models import ProjectPermissionSetting
from app.auth.permissions import Action, is_client, require
from app.client.service import get_project as get_client_project
from app.common.enums import DataCenterRole, ProjectStatus, ProjectType
from app.core.errors import AppError
from app.data_center.models import ProjectDocument
from app.projects.membership import project_access
from app.projects.models import Project
from app.projects.service import ensure_writable, get_project
from app.users.models import User


@dataclass(frozen=True)
class DataCenterAccess:
    project: Project
    role: DataCenterRole

    def may_remove(self, document: ProjectDocument) -> bool:
        """Only people with the role of the person who uploaded it."""
        return document.uploader_role == self.role.value

    @property
    def is_open(self) -> bool:
        """False on archived and cancelled projects, which are read-only (`ensure_writable`)."""
        return (
            self.project.archived_at is None
            and self.project.status != ProjectStatus.CANCELLED.value
        )


async def resolve_access(
    session: AsyncSession, user: User, project_id: uuid.UUID, *, writable: bool = False
) -> DataCenterAccess:
    """The project and the user's role in it, or 404 / 403 like everywhere else and 409 on an
    internal project. With `writable`, archived and cancelled projects are refused too, and the
    project row stays locked until the commit: its client can not change in between."""
    if writable:
        await session.execute(
            select(Project)
            .where(Project.id == project_id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    if is_client(user):
        require(user, Action.CLIENT_PORTAL)
        project = await get_client_project(session, user, project_id)
    else:
        project = await get_project(session, project_id)
        resource = (await project_access(session, user, project)).resource(project.id)
        # Someone whose view of the project was switched off does not get in this way either.
        require(user, Action.PROJECT_VIEW, resource)
        require(user, Action.DATA_CENTER_USE, resource)
        # `project_access` reads that switch for members and Account Managers only, so a Manager's
        # is read here.
        if await session.scalar(
            select(ProjectPermissionSetting.id).where(
                ProjectPermissionSetting.project_id == project.id,
                ProjectPermissionSetting.user_id == user.id,
                ProjectPermissionSetting.permission == "view_project",
                ProjectPermissionSetting.enabled.is_(False),
            )
        ):
            raise AppError(403, "FORBIDDEN", "You do not have permission to do this.")
    if project.project_type != ProjectType.EXTERNAL.value:
        raise AppError(
            409,
            "NOT_A_CLIENT_PROJECT",
            "The Data Management Center is available on client projects only.",
        )
    if writable:
        ensure_writable(project)
    return DataCenterAccess(project=project, role=DataCenterRole(user.global_role))


async def with_access(
    session: AsyncSession, project_id: uuid.UUID, user_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    """Those of the people who can open the project's Data Management Center right now, by the same
    check as a request of theirs. For notifications, which carry file names and message text."""
    allowed = []
    for person in await session.scalars(select(User).where(User.id.in_(user_ids))):
        try:
            await resolve_access(session, person, project_id)
        except AppError:
            continue
        allowed.append(person.id)
    return allowed
