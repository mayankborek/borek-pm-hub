"""All change requests in one read-only table + the size field (Rina 09.12.2026)."""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole, ProjectRole
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import Project, ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_user
from tests.test_auth import HEADER, build_app, client_for

API = "/api/v1"
URL = f"{API}/change-requests"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


class World:
    lead: User  # leads AAA + BBB
    other_pm: User  # leads CCC, plain member of AAA
    dev: User
    manager: User
    am: User  # Account Manager of AAA's client
    aaa: Project
    bbb: Project
    ccc: Project


@pytest_asyncio.fixture
async def world(session: AsyncSession) -> World:
    w = World()
    w.lead = await make_user(session, GlobalRole.PM)
    w.other_pm = await make_user(session, GlobalRole.PM)
    w.dev = await make_user(session)
    w.manager = await make_user(session, GlobalRole.MANAGER)
    w.am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    org = Organisation(name="Acme", type="client")
    session.add(org)
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=org.id, user_id=w.am.id))
    w.aaa = await make_project(session, w.lead.id, "AAA")
    w.aaa.client_organisation_id = org.id
    w.aaa.project_type = "external"
    w.bbb = await make_project(session, w.lead.id, "BBB")
    w.ccc = await make_project(session, w.other_pm.id, "CCC")
    for user in (w.other_pm, w.dev):
        session.add(
            ProjectMember(project_id=w.aaa.id, user_id=user.id, project_role=ProjectRole.DEVELOPER)
        )
    await session.commit()
    return w


async def call(
    client: httpx.AsyncClient, user: User, method: str, url: str, body: Any = None, **params: Any
) -> httpx.Response:
    return await client.request(
        method, url, headers={HEADER: str(user.id)}, json=body, params=params or None
    )


async def raise_cr(client: httpx.AsyncClient, user: User, project: Project, title: str) -> dict:
    response = await call(
        client,
        user,
        "POST",
        f"{API}/projects/{project.id}/change-requests",
        {"title": title, "description": "Please change it."},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def decide(client: httpx.AsyncClient, w: World, project: Project, cr: dict) -> dict:
    base = f"{API}/projects/{project.id}/change-requests/{cr['id']}"
    lead = w.other_pm if project is w.ccc else w.lead  # the Manager reads and comments only
    started = (await call(client, lead, "POST", f"{base}/start-review", {"version": 1})).json()
    decided = await call(
        client,
        lead,
        "POST",
        f"{base}/decision",
        {"version": started["version"], "decision": "approved"},
    )
    assert decided.status_code == 200, decided.text
    return decided.json()


def titles(body: dict) -> list[str]:
    return [i["title"] for i in body["items"]]


async def test_each_role_sees_the_requests_of_its_projects(
    client: httpx.AsyncClient, world: World
) -> None:
    await raise_cr(client, world.lead, world.aaa, "A1")
    await raise_cr(client, world.lead, world.bbb, "B1")
    await raise_cr(client, world.other_pm, world.ccc, "C1")

    everything = (await call(client, world.manager, "GET", URL)).json()
    assert sorted(titles(everything)) == ["A1", "B1", "C1"]
    assert {i["title"]: i["project"]["code"] for i in everything["items"]} == {
        "A1": "AAA",
        "B1": "BBB",
        "C1": "CCC",
    }
    assert (everything["counts"]["total"], everything["waiting"]) == (3, 3)
    # their client's project plus every internal one (BBB and CCC have no client, 11.12.2026)
    assert sorted(titles((await call(client, world.am, "GET", URL)).json())) == ["A1", "B1", "C1"]
    assert sorted(titles((await call(client, world.lead, "GET", URL)).json())) == ["A1", "B1"]
    # a PM who is only a plain member of AAA sees just the project they lead
    assert titles((await call(client, world.other_pm, "GET", URL)).json()) == ["C1"]
    # Developers: 403 (BE-01, tests/test_portfolio_overview_access.py)
    assert (await call(client, world.dev, "GET", URL)).status_code == 403


async def test_size_is_set_by_the_lead_also_after_the_decision(
    client: httpx.AsyncClient, world: World
) -> None:
    cr = await raise_cr(client, world.lead, world.bbb, "New report")
    assert cr["size"] is None
    decided = await decide(client, world, world.bbb, cr)
    url = f"{API}/projects/{world.bbb.id}/change-requests/{cr['id']}"

    sized = await call(
        client, world.lead, "PATCH", url, {"version": decided["version"], "size": "major"}
    )
    assert sized.status_code == 200, sized.text
    assert sized.json()["size"] == "major"
    # other fields stay closed after the decision
    closed = await call(
        client, world.lead, "PATCH", url, {"version": sized.json()["version"], "title": "x"}
    )
    assert closed.status_code == 409
    assert closed.json()["error"]["code"] == "CHANGE_REQUEST_CLOSED"
    # the Account Manager only reads an internal project
    am = await call(
        client, world.am, "PATCH", url, {"version": sized.json()["version"], "size": "minor"}
    )
    assert am.status_code == 403
    bad = await call(
        client, world.lead, "PATCH", url, {"version": sized.json()["version"], "size": "huge"}
    )
    assert bad.status_code == 422


async def test_filters_and_paging(client: httpx.AsyncClient, world: World) -> None:
    first = await raise_cr(client, world.other_pm, world.ccc, "Logo swap")
    second = await raise_cr(client, world.lead, world.bbb, "Extra dashboard")
    await raise_cr(client, world.lead, world.bbb, "Wording")
    decided = await decide(client, world, world.ccc, first)
    await call(
        client,
        world.other_pm,
        "PATCH",
        f"{API}/projects/{world.ccc.id}/change-requests/{first['id']}",
        {"version": decided["version"], "size": "minor"},
    )
    await call(
        client,
        world.lead,
        "PATCH",
        f"{API}/projects/{world.bbb.id}/change-requests/{second['id']}",
        {"version": second["version"], "size": "major"},
    )

    def get(**params: Any) -> Any:
        return call(client, world.manager, "GET", URL, **params)

    approved = (await get(status="approved")).json()
    assert titles(approved) == ["Logo swap"]
    assert approved["items"][0]["delivery"] is None  # no milestone linked
    assert approved["counts"] == {
        "total": 3,
        "pending": 2,
        "in_review": 0,
        "waiting_for_client": 0,
        "approved": 1,
        "declined": 0,
    }
    assert approved["waiting"] == 2
    assert titles((await get(size="major")).json()) == ["Extra dashboard"]
    assert sorted(titles((await get(project_id=str(world.bbb.id))).json())) == [
        "Extra dashboard",
        "Wording",
    ]
    assert titles((await get(q="logo")).json()) == ["Logo swap"]
    assert len(titles((await get(q="bbb")).json())) == 2
    page = (await get(page=2, page_size=2)).json()
    assert (page["total"], len(page["items"]), page["page"]) == (3, 1, 2)
