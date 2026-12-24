"""Who reads and uploads the Project Offer of a delivery project (CR 2, point 9). An upload is
locked at once and only possible while the project has no offer.

| Role            | On the delivery project                                |
| Manager         | view, upload                                           |
| Project Manager | view (the project they lead)                           |
| Account Manager | view, upload (the projects of their clients)           |
| Administrator, Developer, Client | no access                             |

The role switches of the Pre-Projects tab (Administrator) apply here too. 403 otherwise.
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.permissions import (
    Action,
    can,
    is_account_manager,
    is_manager,
    is_project_manager,
)
from app.core.errors import AppError
from app.preprojects.access import forbidden
from app.projects.membership import project_access
from app.projects.models import Project
from app.users.models import User


async def get_project(session: AsyncSession, project_id: uuid.UUID) -> Project:
    project = await session.get(Project, project_id)
    if project is None:
        raise AppError(404, "NOT_FOUND", "Project not found.")
    return project


async def can_view(session: AsyncSession, user: User, project: Project) -> bool:
    if not can(user, Action.PREPROJECT_VIEW):
        return False
    if is_manager(user):
        return True
    access = await project_access(session, user, project)
    if is_project_manager(user):
        return access.is_member and access.is_project_lead
    return is_account_manager(user) and access.is_account_manager


async def can_upload(session: AsyncSession, user: User, project: Project) -> bool:
    if not can(user, Action.OFFER_ADD):
        return False
    if is_manager(user):
        return True
    if not is_account_manager(user):
        return False
    access = await project_access(session, user, project)
    return access.is_account_manager


async def require_view(session: AsyncSession, user: User, project: Project) -> None:
    if not await can_view(session, user, project):
        raise forbidden()


async def require_upload(session: AsyncSession, user: User, project: Project) -> None:
    if not await can_upload(session, user, project):
        raise forbidden()
