"""Who sees which Pre-Project, and who may change it (CR 1). One place, used by every endpoint.

| Role            | Sees                      | Can                                         |
| Manager         | all                       | edit, assign or change the PM, offers       |
| Project Manager | where they are the PM     | edit, offers, create the project            |
| Account Manager | where they are the AM     | view only                                   |
| Administrator   | all, for configuration    | view only (the settings are elsewhere)      |
| Developer, Client | none                    | none                                        |

The role switches (Administrator, role access and permissions) can turn the tab or the editing off
for a role, never give a role more. Anything else is 403, also by direct URL.
"""

from typing import Any

from sqlalchemy import false, true

from app.auth.permissions import (
    Action,
    can,
    is_account_manager,
    is_admin,
    is_manager,
    is_project_manager,
)
from app.core.errors import AppError
from app.preprojects.models import PreProject
from app.users.models import User


def forbidden() -> AppError:
    return AppError(403, "FORBIDDEN", "You do not have access to this Pre-Project.")


def can_open_tab(user: User) -> bool:
    return can(user, Action.PREPROJECT_VIEW)


def scope(user: User) -> Any:
    """SQL condition for the records the user sees (false for roles without the tab)."""
    if not can_open_tab(user):
        return false()
    if is_manager(user) or is_admin(user):
        return true()
    if is_account_manager(user):
        return PreProject.account_manager_id == user.id
    if is_project_manager(user):
        return PreProject.project_manager_id == user.id
    return false()


def can_view(user: User, record: PreProject) -> bool:
    if not can_open_tab(user):
        return False
    if is_manager(user) or is_admin(user):
        return True
    if is_account_manager(user):
        return record.account_manager_id == user.id
    return is_project_manager(user) and record.project_manager_id == user.id


def can_edit(user: User, record: PreProject) -> bool:
    """Edit the content and the offer: the Manager everywhere, a PM on their own records."""
    if not can(user, Action.PREPROJECT_EDIT) or not can_view(user, record):
        return False
    return is_manager(user) or (is_project_manager(user) and record.project_manager_id == user.id)


def can_assign(user: User, record: PreProject | None = None) -> bool:
    """Assign or change the PM and the AM: the Manager only."""
    return is_manager(user) and can(user, Action.PREPROJECT_EDIT)


def can_create_project(user: User, record: PreProject) -> bool:
    """Create the delivery project from an accepted offer: the PM of the Pre-Project only."""
    return (
        is_project_manager(user) and record.project_manager_id == user.id and can_edit(user, record)
    )


def require_view(user: User, record: PreProject) -> None:
    if not can_view(user, record):
        raise forbidden()


def require_edit(user: User, record: PreProject) -> None:
    if not can_edit(user, record):
        raise forbidden()
