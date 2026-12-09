"""Milestones complete by themselves when all linked tasks are done (Rina 09.12.2026); the PM
can still mark them reached by hand, and only automatic completions reopen."""

from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.common.enums import GlobalRole, ProjectRole
from app.milestones.service import today
from app.projects.models import Project, ProjectMember
from app.tasks.models import Task
from app.users.models import User
from tests.conftest import make_project, make_task, make_user, status_by_name
from tests.test_auth import HEADER, build_app, client_for

API = "/api/v1"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


class World:
    pm: User
    dev: User
    manager: User
    project: Project


@pytest_asyncio.fixture
async def world(session: AsyncSession) -> World:
    w = World()
    w.pm = await make_user(session, GlobalRole.PM)
    w.dev = await make_user(session)
    w.manager = await make_user(session, GlobalRole.MANAGER)
    w.project = await make_project(session, w.pm.id, "AUT")
    session.add(
        ProjectMember(project_id=w.project.id, user_id=w.dev.id, project_role=ProjectRole.DEVELOPER)
    )
    await session.commit()
    return w


async def call(
    client: httpx.AsyncClient, user: User, method: str, path: str, body: Any = None
) -> Any:
    response = await client.request(method, API + path, headers={HEADER: str(user.id)}, json=body)
    assert response.status_code < 300, response.text
    return response.json() if response.content else None


async def new_milestone(client: httpx.AsyncClient, w: World, name: str = "Ship") -> dict:
    return await call(
        client,
        w.pm,
        "POST",
        f"/projects/{w.project.id}/milestones",
        {"name": name, "due_date": str(today() + timedelta(days=10))},
    )


async def milestone(client: httpx.AsyncClient, w: World, milestone_id: str) -> dict:
    return await call(client, w.pm, "GET", f"/projects/{w.project.id}/milestones/{milestone_id}")


async def linked_task(
    client: httpx.AsyncClient, session: AsyncSession, w: World, milestone_id: str
) -> Task:
    task = await make_task(session, w.project, w.pm.id, assignee_id=w.dev.id)
    await session.commit()
    await call(
        client, w.pm, "PATCH", f"/tasks/{task.id}", {"version": 1, "milestone_id": milestone_id}
    )
    await session.refresh(task)
    return task


async def move(
    client: httpx.AsyncClient, session: AsyncSession, user: User, task: Task, status: str
) -> None:
    await session.refresh(task)
    target = await status_by_name(session, task.project_id, status)
    await call(
        client,
        user,
        "PATCH",
        f"/tasks/{task.id}",
        {"version": task.version, "status_id": str(target.id)},
    )


async def test_the_last_done_task_completes_the_milestone_and_a_reopen_undoes_it(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    m = await new_milestone(client, world)
    first = await linked_task(client, session, world, m["id"])
    second = await linked_task(client, session, world, m["id"])

    await move(client, session, world.dev, first, "Done")
    half = await milestone(client, world, m["id"])
    assert (half["done"], half["progress"]) == (False, 50)

    await move(client, session, world.dev, second, "Done")
    done = await milestone(client, world, m["id"])
    assert (done["done"], done["auto_completed"], done["state"], done["progress"]) == (
        True,
        True,
        "done",
        100,
    )
    assert done["completed_by"]["id"] == str(world.dev.id)
    inbox = await call(client, world.manager, "GET", "/me/notifications")
    assert any(n["type"] == "milestone.done" for n in inbox["items"])

    # the developer reopens a task: the milestone is open again
    await move(client, session, world.dev, second, "In progress")
    reopened = await milestone(client, world, m["id"])
    assert (reopened["done"], reopened["auto_completed"], reopened["completed_by"]) == (
        False,
        False,
        None,
    )
    actions = (
        await session.scalars(
            select(AuditEvent.action)
            .where(AuditEvent.entity_id == m["id"])
            .order_by(AuditEvent.at, AuditEvent.id)
        )
    ).all()
    assert [a for a in actions if a != "milestone.created"] == [
        "milestone.completed",
        "milestone.reopened",
    ]


async def test_a_milestone_the_pm_marked_reached_stays_reached(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    m = await new_milestone(client, world)
    task = await linked_task(client, session, world, m["id"])
    marked = await call(
        client,
        world.pm,
        "PATCH",
        f"/projects/{world.project.id}/milestones/{m['id']}",
        {"version": (await milestone(client, world, m["id"]))["version"], "done": True},
    )
    assert (marked["done"], marked["auto_completed"]) == (True, False)
    await move(client, session, world.dev, task, "Done")
    await move(client, session, world.dev, task, "In progress")
    await linked_task(client, session, world, m["id"])
    still = await milestone(client, world, m["id"])
    assert (still["done"], still["auto_completed"]) == (True, False)


async def test_linking_unlinking_and_archiving_tasks(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    m = await new_milestone(client, world)
    done_task = await linked_task(client, session, world, m["id"])
    await move(client, session, world.dev, done_task, "Done")
    assert (await milestone(client, world, m["id"]))["auto_completed"] is True

    # an open task linked to it reopens it
    open_task = await linked_task(client, session, world, m["id"])
    assert (await milestone(client, world, m["id"]))["done"] is False
    # taking that task off the milestone completes it again
    await session.refresh(open_task)
    await call(
        client,
        world.pm,
        "PATCH",
        f"/tasks/{open_task.id}",
        {"version": open_task.version, "milestone_id": None},
    )
    assert (await milestone(client, world, m["id"]))["done"] is True

    # archiving the only open task completes it too
    other = await new_milestone(client, world, "Other")
    finished = await linked_task(client, session, world, other["id"])
    unfinished = await linked_task(client, session, world, other["id"])
    await move(client, session, world.dev, finished, "Done")
    assert (await milestone(client, world, other["id"]))["done"] is False
    await call(client, world.pm, "DELETE", f"/tasks/{unfinished.id}")
    assert (await milestone(client, world, other["id"]))["done"] is True


async def test_a_milestone_without_tasks_is_never_completed_by_itself(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    m = await new_milestone(client, world)
    task = await make_task(session, world.project, world.pm.id, status="Done")
    await session.commit()
    assert task.milestone_id is None
    assert (await milestone(client, world, m["id"]))["done"] is False


async def test_a_status_turning_into_done_completes_the_milestones_of_its_tasks(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    m = await new_milestone(client, world)
    task = await linked_task(client, session, world, m["id"])
    await move(client, session, world.dev, task, "Testing")
    testing = await status_by_name(session, world.project.id, "Testing")
    await call(
        client,
        world.pm,
        "PATCH",
        f"/projects/{world.project.id}/statuses/{testing.id}",
        {"category": "done"},
    )
    assert (await milestone(client, world, m["id"]))["auto_completed"] is True
    await call(
        client,
        world.pm,
        "PATCH",
        f"/projects/{world.project.id}/statuses/{testing.id}",
        {"category": "in_progress"},
    )
    assert (await milestone(client, world, m["id"]))["done"] is False
