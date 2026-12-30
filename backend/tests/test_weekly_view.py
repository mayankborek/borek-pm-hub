"""The tasks behind the roadmap when a week is shown (GET /weekly-view)."""

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole, ProjectRole
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_task, make_user
from tests.test_auth import HEADER, build_app, client_for

MONDAY, SUNDAY = date(2026, 12, 28), date(2027, 1, 3)


async def titles(session: AsyncSession, user: User) -> set[str]:
    async with client_for(build_app(session)) as http:
        response = await http.get(
            "/api/v1/weekly-view",
            headers={HEADER: str(user.id)},
            params={"start": MONDAY.isoformat(), "end": SUNDAY.isoformat()},
        )
    assert response.status_code == 200, response.text
    return {a["title"] for a in response.json()["activities"]}


async def test_a_week_has_its_own_tasks_and_those_without_dates(session: AsyncSession) -> None:
    pm = await make_user(session, GlobalRole.PM)
    # Two projects: the query has to work for more than one.
    own = await make_project(session, pm.id, "OWN")
    second = await make_project(session, pm.id, "TWO")
    foreign = await make_project(session, (await make_user(session, GlobalRole.PM)).id, "FOR")
    before, after = date(2026, 12, 20), date(2027, 1, 10)

    async def add(title: str, start: date | None, due: date | None) -> None:
        await make_task(session, own, pm.id, title=title, start_date=start, due_date=due)

    await add("runs through", before, after)
    await add("only due, first day", None, MONDAY)
    await add("only due, last day", None, SUNDAY)
    await add("only start", before, None)
    await add("no dates", None, None)
    await add("over", before, before)
    await add("not yet", after, after)
    await add("only due, later", None, after)
    await add("only due, earlier", None, before)
    await make_task(session, second, pm.id, title="second project", due_date=MONDAY)
    await make_task(session, foreign, foreign.created_by, title="foreign", due_date=MONDAY)
    await session.commit()

    assert await titles(session, pm) == {
        "runs through",
        "only due, first day",
        "only due, last day",
        "only start",
        "no dates",
        "second project",
    }


async def test_the_tasks_belong_to_the_rows_of_the_readers_roadmap(session: AsyncSession) -> None:
    lead, other = await make_user(session, GlobalRole.PM), await make_user(session, GlobalRole.PM)
    manager = await make_user(session, GlobalRole.MANAGER)
    account_manager = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    acme, oth = Organisation(name="Acme", type="client"), Organisation(name="Oth", type="client")
    session.add_all([acme, oth])
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=acme.id, user_id=account_manager.id))
    client_project = await make_project(session, lead.id, "CLI")
    client_project.client_organisation_id, client_project.project_type = acme.id, "external"
    foreign = await make_project(session, other.id, "FOR")
    foreign.client_organisation_id, foreign.project_type = oth.id, "external"
    # Only a member there: the project is not a row of the lead's roadmap.
    session.add(
        ProjectMember(project_id=foreign.id, user_id=lead.id, project_role=ProjectRole.DEVELOPER)
    )
    await make_task(session, client_project, lead.id, title="client task", due_date=MONDAY)
    await make_task(session, foreign, other.id, title="foreign task", due_date=MONDAY)
    await session.commit()

    assert await titles(session, manager) == {"client task", "foreign task"}
    assert await titles(session, account_manager) == {"client task"}
    assert await titles(session, lead) == {"client task"}
