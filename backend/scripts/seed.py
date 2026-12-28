"""Seed demo data: an administrator, a Manager, an Account Manager, 1 PM, 3 developers, 4 projects,
and tasks covering every demo case.

Run from the backend folder:  python -m scripts.seed          (adds data to an empty database)
                              python -m scripts.seed --reset  (wipes the data tables first)

Production-like hosts (AUTH_MODE=local) have no user picker, so the seed users need a password:
set SEED_USER_PASSWORD (12+ characters, shared by the seed users) and the users can sign in with
their @borek.test email. Seeding is refused when ENVIRONMENT=production unless --allow-production
is given, and --reset is never allowed there. --if-empty makes it safe to run on every start.

With --if-empty on a database that already has data, only the seeded administrator and Manager are
added if they are missing, so an existing installation gets them too. Nothing else is touched, and
an existing account keeps its password. The administrator then creates everyone else.
"""

import argparse
import asyncio
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

import app.core.model_registry  # noqa: F401  (every table, so foreign keys resolve)
from app.auth.security import hash_password
from app.common.enums import (
    FinanceEntryKind,
    GlobalRole,
    MembershipSource,
    OrganisationType,
    ProjectRole,
    ProjectStatus,
    RagStatus,
    ReportState,
    StakeholderInfluence,
    TaskPriority,
)
from app.core.config import get_settings
from app.core.database import get_engine, get_sessionmaker
from app.finance.models import FinanceEntry, ProjectBudget
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import Project, ProjectMember
from app.reporting.models import Stakeholder, StatusReport
from app.tasks import statuses
from app.tasks.models import Task
from app.users.models import User

# Fixed IDs so the dev user picker (X-Dev-User-Id) stays stable across resets.
PM_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
MANAGER_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")
ACCOUNT_MANAGER_ID = uuid.UUID("00000000-0000-4000-8000-000000000003")
ADMIN_ID = uuid.UUID("00000000-0000-4000-8000-000000000004")
DEV1_ID = uuid.UUID("00000000-0000-4000-8000-000000000011")
DEV2_ID = uuid.UUID("00000000-0000-4000-8000-000000000012")
DEV3_ID = uuid.UUID("00000000-0000-4000-8000-000000000013")

ADMIN_ACCOUNT = (ADMIN_ID, "Test Administrator", "admin@borek.test", GlobalRole.ADMIN)
MANAGER_ACCOUNT = (MANAGER_ID, "Test Manager", "manager@borek.test", GlobalRole.MANAGER)
USERS = [
    ADMIN_ACCOUNT,
    MANAGER_ACCOUNT,
    (ACCOUNT_MANAGER_ID, "Test Account Manager", "am@borek.test", GlobalRole.ACCOUNT_MANAGER),
    (PM_ID, "Test PM", "pm@borek.test", GlobalRole.PM),
    (DEV1_ID, "Dev One", "dev1@borek.test", GlobalRole.DEVELOPER),
    (DEV2_ID, "Dev Two", "dev2@borek.test", GlobalRole.DEVELOPER),
    (DEV3_ID, "Dev Three", "dev3@borek.test", GlobalRole.DEVELOPER),
]

INTERNAL_NAME = "Borek Solutions Group"
CLIENT_NAME = "Sample Client GmbH"
CLIENT_PROJECTS = {"ALPHA", "DELTA"}  # the projects the seeded Account Manager follows

# (code, name, status, start offset days, end offset days, members: {user_id: role})
PROJECTS = [
    (
        "ALPHA",
        "Alpha Platform",
        ProjectStatus.ACTIVE,
        -60,
        45,
        {DEV1_ID: ProjectRole.PROJECT_LEAD, DEV2_ID: ProjectRole.DEVELOPER},
    ),
    (
        "BETA",
        "Beta Portal",
        ProjectStatus.ACTIVE,
        -30,
        90,
        {DEV2_ID: ProjectRole.PROJECT_LEAD, DEV3_ID: ProjectRole.DEVELOPER},
    ),
    (
        "GAMMA",
        "Gamma Migration",
        ProjectStatus.PLANNED,
        15,
        120,
        {DEV3_ID: ProjectRole.PROJECT_LEAD},
    ),
    (
        "DELTA",
        "Delta Customer Portal",
        ProjectStatus.ACTIVE,
        -45,
        60,
        {
            DEV1_ID: ProjectRole.DEVELOPER,
            DEV2_ID: ProjectRole.PROJECT_LEAD,
            DEV3_ID: ProjectRole.DEVELOPER,
        },
    ),
]

# (project code, title, status name, priority, assignee, due offset days, blocked reason)
TASKS = [
    (
        "ALPHA",
        "Set up CI pipeline",
        "Done",
        TaskPriority.HIGH,
        DEV1_ID,
        -20,
        None,
    ),
    (
        "ALPHA",
        "Design database schema",
        "Done",
        TaskPriority.HIGHEST,
        DEV1_ID,
        -30,
        None,
    ),
    (
        "ALPHA",
        "Build login screen",
        "In progress",
        TaskPriority.HIGH,
        DEV2_ID,
        7,
        None,
    ),
    (
        "ALPHA",
        "Implement report export",
        "To do",
        TaskPriority.MEDIUM,
        DEV2_ID,
        14,
        None,
    ),
    (
        "ALPHA",
        "Fix date formatting bug",
        "In progress",
        TaskPriority.HIGH,
        DEV1_ID,
        -3,
        None,
    ),  # overdue
    (
        "ALPHA",
        "Integrate payment API",
        "Blocked",
        TaskPriority.HIGHEST,
        DEV1_ID,
        5,
        "Waiting for API credentials from the client",
    ),
    (
        "ALPHA",
        "Write user documentation",
        "To do",
        TaskPriority.LOW,
        None,
        30,
        None,
    ),  # unassigned
    (
        "ALPHA",
        "Review security checklist",
        "In progress",
        TaskPriority.MEDIUM,
        DEV2_ID,
        2,
        None,
    ),
    (
        "BETA",
        "Create landing page",
        "In progress",
        TaskPriority.MEDIUM,
        DEV3_ID,
        10,
        None,
    ),
    (
        "BETA",
        "Customer data import",
        "To do",
        TaskPriority.HIGH,
        DEV2_ID,
        -7,
        None,
    ),  # overdue
    (
        "BETA",
        "Set up monitoring",
        "Blocked",
        TaskPriority.HIGH,
        DEV3_ID,
        12,
        "Azure subscription not yet available",
    ),
    (
        "BETA",
        "Accessibility audit",
        "To do",
        TaskPriority.LOW,
        None,
        None,
        None,
    ),  # unassigned, no due date
    ("BETA", "Old prototype cleanup", "Backlog", TaskPriority.LOW, None, -10, None),  # archived
    (
        "BETA",
        "Finalize navigation",
        "Done",
        TaskPriority.MEDIUM,
        DEV3_ID,
        -5,
        None,
    ),
    (
        "GAMMA",
        "Inventory legacy systems",
        "To do",
        TaskPriority.MEDIUM,
        DEV3_ID,
        20,
        None,
    ),
    ("GAMMA", "Draft migration plan", "To do", TaskPriority.HIGH, None, 25, None),
]


# Labels for a few tasks, so label filters have something to show.
LABELS = {
    "Fix date formatting bug": ["bug"],
    "Integrate payment API": ["integration", "backend"],
    "Build login screen": ["frontend"],
    "Set up monitoring": ["devops"],
}
ARCHIVED_TITLES = {"Old prototype cleanup"}


MIN_PASSWORD_LENGTH = 12


def check_environment(allow_production: bool = False, do_reset: bool = False) -> None:
    if get_settings().environment != "production":
        return
    if do_reset:
        raise SystemExit("Refusing to wipe data when ENVIRONMENT=production.")
    if not allow_production:
        raise SystemExit(
            "Refusing to seed demo data when ENVIRONMENT=production (use --allow-production)."
        )


def read_seed_password() -> str | None:
    """The shared password of the seed users (None = no password, dev picker only)."""
    password = os.environ.get("SEED_USER_PASSWORD", "")
    if not password:
        return None
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"SEED_USER_PASSWORD needs at least {MIN_PASSWORD_LENGTH} characters.")
    return password


async def reset(session: AsyncSession) -> None:
    await session.execute(
        text(
            "TRUNCATE tasks, project_statuses, project_members, projects, users, organisations "
            "RESTART IDENTITY CASCADE"
        )
    )


async def ensure_core_accounts(session: AsyncSession, password: str | None) -> list[str]:
    """Add the seeded administrator and Manager to a database that lacks them. Safe to run on
    every start: an account that exists keeps its password, role and name, also if someone changed
    its email, so it never comes back as a second account."""
    report: list[str] = []
    borek_id = await session.scalar(
        select(Organisation.id).where(Organisation.name == INTERNAL_NAME)
    )
    for user_id, name, email, role in (ADMIN_ACCOUNT, MANAGER_ACCOUNT):
        existing = await session.scalar(
            select(User.id).where(or_(User.id == user_id, func.lower(User.email) == email))
        )
        if existing is not None:
            report.append(f"kept {email}")
            continue
        session.add(
            User(
                id=user_id,
                name=name,
                email=email,
                global_role=role.value,
                password_hash=hash_password(password) if password else None,
                organisation_id=borek_id,
            )
        )
        report.append(f"created {email} ({role.value})")
    await session.flush()
    return report


async def seed(
    session: AsyncSession, today: date | None = None, password: str | None = None
) -> None:
    """Insert the demo data. Fails if projects already exist (use reset first)."""
    today = today or datetime.now(UTC).date()
    if (await session.execute(select(Project.id).limit(1))).first() is not None:
        raise SystemExit("The database already has data. Use --reset to replace it.")

    borek = await session.scalar(select(Organisation).where(Organisation.name == INTERNAL_NAME))
    if borek is None:  # the migration creates it, a reset removes it
        borek = Organisation(name=INTERNAL_NAME, type=OrganisationType.INTERNAL.value)
        session.add(borek)
    client = Organisation(name=CLIENT_NAME, type=OrganisationType.CLIENT.value)
    session.add(client)
    await session.flush()

    password_hash = hash_password(password) if password else None
    user_ids: dict[uuid.UUID, uuid.UUID] = {}
    for uid, name, email, role in USERS:
        existing = await session.scalar(
            select(User).where(or_(User.id == uid, func.lower(User.email) == email))
        )
        if existing is not None:
            # Preserve bootstrapped accounts, including their credentials and real IDs.
            if existing.global_role != role.value:
                raise SystemExit(f"Cannot seed: {email} has role {existing.global_role}.")
            user_ids[uid] = existing.id
            continue
        session.add(
            User(
                id=uid,
                name=name,
                email=email,
                global_role=role.value,
                password_hash=password_hash,
                organisation_id=borek.id,
            )
        )
        user_ids[uid] = uid
    await session.flush()
    session.add(
        OrganisationAccountManager(organisation_id=client.id, user_id=user_ids[ACCOUNT_MANAGER_ID])
    )

    projects: dict[str, Project] = {}
    status_ids: dict[str, dict[str, uuid.UUID]] = {}
    for code, name, status, start, end, members in PROJECTS:
        project = Project(
            code=code,
            name=name,
            description=f"Demo project {name}.",
            status=status.value,
            start_date=today + timedelta(days=start),
            target_end_date=today + timedelta(days=end),
            client_organisation_id=client.id if code in CLIENT_PROJECTS else None,
            project_type="external" if code in CLIENT_PROJECTS else "internal",
            created_by=user_ids[PM_ID],
        )
        session.add(project)
        await session.flush()
        projects[code] = project
        status_ids[code] = {
            status.name: status.id for status in await statuses.create_defaults(session, project.id)
        }
        for user_id, role in {PM_ID: ProjectRole.PROJECT_LEAD, **members}.items():
            session.add(
                ProjectMember(
                    project_id=project.id,
                    user_id=user_ids[user_id],
                    project_role=role.value,
                    source=MembershipSource.INVITATION.value,
                    granted_by=user_ids[PM_ID],
                )
            )

    now = datetime.now(UTC)
    for code, title, status_name, priority, assignee, due, reason in TASKS:
        project = projects[code]
        project.task_counter += 1
        session.add(
            Task(
                project_id=project.id,
                key=f"{project.code}-{project.task_counter}",
                title=title,
                status_id=status_ids[code][status_name],
                labels=LABELS.get(title, []),
                priority=priority.value,
                assignee_id=user_ids[assignee] if assignee else None,
                due_date=None if due is None else today + timedelta(days=due),
                blocked_reason=reason,
                blocked_at=now if reason else None,
                created_by=user_ids[PM_ID],
                completed_at=now if status_name == "Done" else None,
                archived_at=now if title in ARCHIVED_TITLES else None,
            )
        )
    await session.flush()

    # What an Account Manager sees on ALPHA: a published report, a stakeholder, money.
    alpha = projects["ALPHA"].id
    session.add_all(
        [
            StatusReport(
                project_id=alpha,
                rag=RagStatus.AMBER.value,
                summary="Login is on track; the payment API waits for client credentials.",
                next_steps="Get the API credentials from the client.",
                report_date=today - timedelta(days=2),
                state=ReportState.PUBLISHED.value,
                published_at=now,
                published_by=user_ids[PM_ID],
                created_by=user_ids[PM_ID],
            ),
            Stakeholder(
                project_id=alpha,
                name="Sam Sponsor",
                organisation=CLIENT_NAME,
                role_title="Sponsor",
                email="sam.sponsor@client.test",
                influence=StakeholderInfluence.HIGH.value,
                created_by=user_ids[PM_ID],
            ),
            ProjectBudget(project_id=alpha, amount=Decimal("50000.00"), currency="EUR"),
            FinanceEntry(
                project_id=alpha,
                kind=FinanceEntryKind.PAYMENT.value,
                amount=Decimal("20000.00"),
                entry_date=today - timedelta(days=30),
                description="First instalment",
                created_by=user_ids[ACCOUNT_MANAGER_ID],
            ),
            FinanceEntry(
                project_id=alpha,
                kind=FinanceEntryKind.SPEND.value,
                amount=Decimal("12500.00"),
                entry_date=today - timedelta(days=5),
                description="Development, first month",
                created_by=user_ids[ACCOUNT_MANAGER_ID],
            ),
        ]
    )
    await session.flush()


async def main(do_reset: bool, allow_production: bool, if_empty: bool) -> None:
    check_environment(allow_production, do_reset)
    password = read_seed_password()
    if get_settings().environment == "production" and password is None:
        raise SystemExit("SEED_USER_PASSWORD is required in production (no user picker there).")
    has_data = False
    async with get_sessionmaker()() as session, session.begin():
        if do_reset:
            await reset(session)
        elif if_empty:
            has_data = (await session.execute(select(Project.id).limit(1))).first() is not None
        if has_data:
            for line in await ensure_core_accounts(session, password):
                print(line)
        else:
            await seed(session, password=password)
    await get_engine().dispose()
    if has_data:
        print("Database already has data; demo data skipped.")
    else:
        print(f"Seeded {len(USERS)} users, {len(PROJECTS)} projects, {len(TASKS)} tasks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed demo data.")
    parser.add_argument("--reset", action="store_true", help="wipe all data tables first")
    parser.add_argument(
        "--allow-production", action="store_true", help="allow seeding when ENVIRONMENT=production"
    )
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="when data already exists, only add a missing administrator and Manager",
    )
    args = parser.parse_args()
    asyncio.run(main(args.reset, args.allow_production, args.if_empty))
