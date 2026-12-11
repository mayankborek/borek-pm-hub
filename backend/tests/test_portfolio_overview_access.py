"""Portfolio overview access (BE-01): who may open the tab and whose projects they get.

Manager: every project. PM: the projects they lead (not those they are a plain member of).
Account Manager: the projects of their assigned client organisations. Developer, Client and
Admin: 403 on every cross-project overview call, whatever project they are in.
"""

from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole, ProjectRole
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import Project, ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_user
from tests.test_auth import HEADER, build_app, client_for

API = "/api/v1"
ROADMAP = f"{API}/portfolio-health/roadmap"
CHANGE_REQUESTS = f"{API}/change-requests"
OVERVIEW_CALLS = (ROADMAP, CHANGE_REQUESTS)


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


class World:
    manager: User
    lead: User  # leads `own`
    member_pm: User  # plain member of `own`, leads nothing
    am_own: User  # Account Manager of `own`'s client
    am_other: User  # Account Manager of a client without projects
    dev_lead: User  # developer with the project-lead role in `own`
    client_contact: User
    admin: User
    own: Project
    other: Project  # led by someone else, no client


@pytest_asyncio.fixture
async def world(session: AsyncSession) -> World:
    w = World()
    w.manager = await make_user(session, GlobalRole.MANAGER)
    w.lead = await make_user(session, GlobalRole.PM)
    w.member_pm = await make_user(session, GlobalRole.PM)
    w.am_own = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    w.am_other = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    w.dev_lead = await make_user(session)
    w.client_contact = await make_user(session, GlobalRole.CLIENT)
    w.admin = await make_user(session, GlobalRole.ADMIN)
    other_pm = await make_user(session, GlobalRole.PM)

    served = Organisation(name="Served", type="client")
    empty = Organisation(name="Empty", type="client")
    session.add_all([served, empty])
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=served.id, user_id=w.am_own.id))
    session.add(OrganisationAccountManager(organisation_id=empty.id, user_id=w.am_other.id))

    w.own = await make_project(session, w.lead.id, "OWN")
    w.own.client_organisation_id = served.id
    w.own.project_type = "external"
    w.other = await make_project(session, other_pm.id, "OTH")
    session.add_all(
        [
            ProjectMember(
                project_id=w.own.id, user_id=w.member_pm.id, project_role=ProjectRole.DEVELOPER
            ),
            ProjectMember(
                project_id=w.own.id, user_id=w.dev_lead.id, project_role=ProjectRole.PROJECT_LEAD
            ),
        ]
    )
    await session.commit()
    return w


async def get(client: httpx.AsyncClient, user: User, url: str) -> httpx.Response:
    return await client.get(url, headers={HEADER: str(user.id)})


async def roadmap_codes(client: httpx.AsyncClient, user: User) -> list[str]:
    response = await get(client, user, ROADMAP)
    assert response.status_code == 200, response.text
    return [lane["code"] for lane in response.json()["projects"]]


async def test_each_overview_role_gets_its_own_projects_and_not_others(
    client: httpx.AsyncClient, world: World
) -> None:
    assert await roadmap_codes(client, world.manager) == ["OTH", "OWN"]
    assert await roadmap_codes(client, world.lead) == ["OWN"]
    # Account Managers: their clients' projects and every internal one (Mayank 11.12.2026)
    assert await roadmap_codes(client, world.am_own) == ["OTH", "OWN"]
    assert await roadmap_codes(client, world.am_other) == ["OTH"]


async def test_overview_roles_without_projects_get_an_empty_page(
    client: httpx.AsyncClient, world: World
) -> None:
    # Mayank 09.12: the role may open the tab; no projects means 200 with no rows, not 403
    for user in (world.member_pm,):
        assert await roadmap_codes(client, user) == []
        listed = await get(client, user, CHANGE_REQUESTS)
        assert listed.status_code == 200, listed.text
        assert listed.json()["items"] == []


@pytest.mark.parametrize("who", ["dev_lead", "client_contact", "admin"])
async def test_other_roles_are_refused_with_403(
    client: httpx.AsyncClient, world: World, who: str
) -> None:
    # even a developer who leads a project in the overview is refused
    user = getattr(world, who)
    for url in OVERVIEW_CALLS:
        response = await get(client, user, url)
        assert response.status_code == 403, (who, url, response.text)
        assert response.json()["error"]["code"] == "FORBIDDEN"


async def test_the_tab_flag_matches_the_access(client: httpx.AsyncClient, world: World) -> None:
    expected = {
        "manager": True,
        "lead": True,
        "member_pm": True,
        "am_own": True,
        "am_other": True,
        "dev_lead": False,
        "client_contact": False,
        "admin": False,
    }
    for who, allowed in expected.items():
        response = await get(client, getattr(world, who), f"{API}/me/permissions")
        assert response.status_code == 200, response.text
        assert response.json()["permissions"]["portfolio_overview"] is allowed, who
