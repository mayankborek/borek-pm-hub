"""Portfolio roadmap (BE-07): one lane per visible project, values as on each project's roadmap."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import Any

import httpx
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole, ProjectRole
from app.milestones.service import today
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import Project, ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_task, make_user
from tests.test_auth import HEADER, build_app, client_for

API = "/api/v1"
URL = f"{API}/portfolio-health/roadmap"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


class World:
    lead: User  # leads `served` and `internal`
    other_pm: User  # leads `foreign`; plain member of `served`
    dev: User
    manager: User
    am: User  # Account Manager of `served`'s client
    served: Project
    internal: Project
    foreign: Project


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
    w.served = await make_project(session, w.lead.id, "AAA")
    w.served.client_organisation_id = org.id
    w.served.project_type = "external"
    w.internal = await make_project(session, w.lead.id, "BBB")
    w.foreign = await make_project(session, w.other_pm.id, "CCC")
    for user, role in ((w.other_pm, ProjectRole.DEVELOPER), (w.dev, ProjectRole.DEVELOPER)):
        session.add(ProjectMember(project_id=w.served.id, user_id=user.id, project_role=role))
    await session.commit()
    return w


async def call(
    client: httpx.AsyncClient, user: User, method: str, path: str, body: Any = None, **params: Any
) -> Any:
    response = await client.request(
        method, path, headers={HEADER: str(user.id)}, json=body, params=params or None
    )
    assert response.status_code < 300, response.text
    return response.json()


def codes(body: dict[str, Any]) -> list[str]:
    return [lane["code"] for lane in body["projects"]]


async def test_each_role_sees_its_own_projects(client: httpx.AsyncClient, world: World) -> None:
    assert codes(await call(client, world.manager, "GET", URL)) == ["AAA", "BBB", "CCC"]
    # their client's project and every internal one (BBB, CCC; Mayank 11.12.2026)
    assert codes(await call(client, world.am, "GET", URL)) == ["AAA", "BBB", "CCC"]
    assert codes(await call(client, world.lead, "GET", URL)) == ["AAA", "BBB"]
    # a PM who is only a plain member of AAA sees just the project they lead
    assert codes(await call(client, world.other_pm, "GET", URL)) == ["CCC"]
    # Developers: 403 (BE-01, tests/test_portfolio_overview_access.py)
    refused = await client.get(URL, headers={HEADER: str(world.dev.id)})
    assert refused.status_code == 403


async def test_values_match_the_projects_own_roadmap(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    on = today()
    base = f"{API}/projects/{world.served.id}"
    phase = await call(
        client,
        world.lead,
        "POST",
        f"{base}/phases",
        {
            "name": "Build",
            "start_date": str(on - timedelta(days=10)),
            "end_date": str(on + timedelta(days=20)),
        },
    )
    reached = await call(
        client,
        world.lead,
        "POST",
        f"{base}/milestones",
        {"name": "Design signed", "due_date": str(on - timedelta(days=5)), "phase_id": phase["id"]},
    )
    late = await call(
        client,
        world.lead,
        "POST",
        f"{base}/milestones",
        {"name": "API ready", "due_date": str(on - timedelta(days=2)), "phase_id": phase["id"]},
    )
    await call(
        client,
        world.lead,
        "POST",
        f"{base}/milestones",
        {"name": "Go live", "due_date": str(on + timedelta(days=15))},
    )
    await call(
        client,
        world.lead,
        "PATCH",
        f"{base}/milestones/{reached['id']}",
        {"version": reached["version"], "done": True},
    )
    # tasks on the late milestone: 1 of 2 done
    for status in ("To do", "Done"):
        task = await make_task(session, world.served, world.lead.id, status=status)
        task.milestone_id = late["id"]
    await session.commit()

    body = await call(client, world.manager, "GET", URL)
    lane = next(lane for lane in body["projects"] if lane["code"] == "AAA")
    own = await call(client, world.lead, "GET", f"{base}/roadmap")
    own_phase = own["phases"][0]
    assert lane["phases"] == [
        {
            "id": phase["id"],
            "name": "Build",
            "start_date": own_phase["start_date"],
            "end_date": own_phase["end_date"],
            "status": own_phase["status"],
            "is_late": own_phase["is_late"],
            "progress": own_phase["progress"],
            "milestones_total": 2,
            "milestones_done": 1,
        }
    ]
    own_states = {m["id"]: m["state"] for m in own_phase["milestones"] + own["unphased_milestones"]}
    assert {m["id"]: m["state"] for m in lane["milestones"]} == own_states
    assert {m["name"]: m["marker"] for m in lane["milestones"]} == {
        "Design signed": "reached",
        "API ready": "late",
        "Go live": "ahead",
    }
    assert lane["has_dates"] is True


async def test_projects_without_dates_and_items_outside_the_window(
    client: httpx.AsyncClient, world: World
) -> None:
    far = today() + timedelta(days=400)
    await call(
        client,
        world.lead,
        "POST",
        f"{API}/projects/{world.internal.id}/milestones",
        {"name": "Next year", "due_date": str(far)},
    )
    body = await call(client, world.lead, "GET", URL, months=3)
    lanes = {lane["code"]: lane for lane in body["projects"]}
    assert (lanes["AAA"]["has_dates"], lanes["AAA"]["milestones"]) == (False, [])
    assert (lanes["BBB"]["has_dates"], lanes["BBB"]["milestones"]) == (True, [])
    # a window that reaches it
    wide = await call(client, world.lead, "GET", URL, months=24)
    assert [
        m["name"] for m in {lane["code"]: lane for lane in wide["projects"]}["BBB"]["milestones"]
    ] == ["Next year"]


async def test_the_window(client: httpx.AsyncClient, world: World) -> None:
    body = await call(client, world.manager, "GET", URL)
    first = today().replace(day=1)
    assert body["range_start"] == str(first)
    assert date.fromisoformat(body["range_end"]) < date(
        first.year + (first.month + 5) // 12, (first.month + 5) % 12 + 1, 1
    )
    fixed = await call(
        client, world.manager, "GET", URL, **{"from": "2026-01-01", "to": "2026-03-31"}
    )
    assert (fixed["range_start"], fixed["range_end"]) == ("2026-01-01", "2026-03-31")
    year = await call(client, world.manager, "GET", URL, months=12, **{"from": "2026-01-15"})
    assert year["range_end"] == "2027-01-14"
    bad = await client.get(
        URL,
        headers={HEADER: str(world.manager.id)},
        params={"from": "2026-03-01", "to": "2026-01-01"},
    )
    assert bad.status_code == 422
    too_long = await client.get(
        URL,
        headers={HEADER: str(world.manager.id)},
        params={"from": "2026-01-01", "to": "2029-01-01"},
    )
    assert too_long.status_code == 422


async def test_actual_progress_against_the_planned_timeline(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    on = today()
    world.served.start_date = on - timedelta(days=30)
    world.served.target_end_date = on + timedelta(days=90)
    await session.commit()
    base = f"{API}/projects/{world.served.id}/milestones"
    done = await call(client, world.lead, "POST", base, {"name": "A", "due_date": str(on)})
    half = await call(client, world.lead, "POST", base, {"name": "B", "due_date": str(on)})
    await call(client, world.lead, "POST", base, {"name": "C (no tasks)", "due_date": str(on)})
    await call(
        client,
        world.lead,
        "PATCH",
        f"{base}/{done['id']}",
        {"version": done["version"], "done": True},
    )
    for status in ("To do", "Done"):
        task = await make_task(session, world.served, world.lead.id, status=status)
        task.milestone_id = half["id"]
    await session.commit()

    lanes = {
        lane["code"]: lane for lane in (await call(client, world.manager, "GET", URL))["projects"]
    }
    served = lanes["AAA"]
    # (100 + 50 + 0) / 3 milestones; 30 of 120 days passed
    assert (served["progress"], served["planned_progress"]) == (50, 25)
    assert (served["timeline_start"], served["timeline_end"]) == (
        str(on - timedelta(days=30)),
        str(on + timedelta(days=90)),
    )
    # no milestones and no dates: both unknown
    assert (lanes["BBB"]["progress"], lanes["BBB"]["planned_progress"]) == (None, None)


async def test_internal_and_external_tabs(client: httpx.AsyncClient, world: World) -> None:
    external = await call(client, world.manager, "GET", URL, type="external")
    internal = await call(client, world.manager, "GET", URL, type="internal")
    assert codes(external) == ["AAA"]
    assert codes(internal) == ["BBB", "CCC"]
    assert {lane["project_type"] for lane in internal["projects"]} == {"internal"}
