"""Before releasing the client approval of change requests: which clients have no Account Manager?

On a client project only the client's Account Manager can assess a request, so requests of the
clients listed here would wait. Reads only (the database refuses writes in this transaction) and
assigns nobody; assign the Account Managers in Administration > Organisations.

Run from the backend folder:  python -m scripts.check_account_managers
Prints one line per project that is not completed, cancelled or archived. Exit code 1 when there
are any, so it can be used as a release gate.
"""

import asyncio
import sys
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Row, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

import app.core.model_registry  # noqa: F401  (every table, so foreign keys resolve)
from app.change_requests.models import ChangeRequest, ChangeRequestStatus
from app.common.enums import GlobalRole, ProjectStatus, ProjectType
from app.core.database import get_engine, get_sessionmaker
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import Project
from app.users.models import User

HEADINGS = ("Client", "Project", "Name", "Status", "Submitted", "In review")


async def clients_without_account_manager(session: AsyncSession) -> Sequence[Row[Any]]:
    """Client, project code, name and status, submitted requests, requests in review."""
    # A deactivated user, or one with another role by now, can not assess either.
    has_account_manager = (
        select(OrganisationAccountManager.user_id)
        .join(User, User.id == OrganisationAccountManager.user_id)
        .where(
            OrganisationAccountManager.organisation_id == Organisation.id,
            User.is_active.is_(True),
            User.global_role == GlobalRole.ACCOUNT_MANAGER.value,
        )
        .exists()
    )

    def requests(status: ChangeRequestStatus) -> Any:
        return func.count(ChangeRequest.id).filter(ChangeRequest.status == status.value)

    rows = await session.execute(
        select(
            Organisation.name,
            Project.code,
            Project.name,
            Project.status,
            requests(ChangeRequestStatus.PENDING),
            requests(ChangeRequestStatus.IN_REVIEW),
        )
        .join(Project, Project.client_organisation_id == Organisation.id)
        .outerjoin(ChangeRequest, ChangeRequest.project_id == Project.id)
        .where(
            Project.project_type == ProjectType.EXTERNAL.value,
            Project.archived_at.is_(None),
            Project.status.not_in([ProjectStatus.COMPLETED.value, ProjectStatus.CANCELLED.value]),
            ~has_account_manager,
        )
        .group_by(Organisation.id, Project.id)
        .order_by(Organisation.name, Project.code)
    )
    return rows.all()


async def main() -> int:
    async with get_sessionmaker()() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        rows = await clients_without_account_manager(session)
    await get_engine().dispose()
    if not rows:
        print("Every client with a live project has an Account Manager.")
        return 0
    table = [HEADINGS, *(tuple(str(v) for v in row) for row in rows)]
    widths = [max(len(line[i]) for line in table) for i in range(len(HEADINGS))]
    for line in table:
        print("  ".join(v.ljust(w) for v, w in zip(line, widths, strict=True)).rstrip())
    print(f"\n{len({row[0] for row in rows})} client(s) without an Account Manager.")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
