"""Blocked category on tasks (BE-05): set with the blocked reason, `other` by default, cleared
when the task is unblocked; through PATCH, create, report-blocker, status changes and import."""

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole, ProjectRole
from app.projects.models import Project, ProjectMember
from app.tasks.csv_import import parse_file
from app.tasks.models import TaskActivity
from app.users.models import User
from tests.conftest import make_project, make_task, make_user, status_by_name
from tests.test_auth import HEADER, build_app, client_for
from tests.test_task_import import post_import, tasks_by_external

API = "/api/v1"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


class World:
    pm: User
    dev: User
    project: Project


@pytest_asyncio.fixture
async def world(session: AsyncSession) -> World:
    w = World()
    w.pm = await make_user(session, GlobalRole.PM)
    w.dev = await make_user(session)
    w.project = await make_project(session, w.pm.id, "BLK")
    session.add(
        ProjectMember(project_id=w.project.id, user_id=w.dev.id, project_role=ProjectRole.DEVELOPER)
    )
    await session.commit()
    return w


async def call(
    client: httpx.AsyncClient, user: User, method: str, path: str, body: Any = None
) -> dict[str, Any]:
    response = await client.request(method, API + path, headers={HEADER: str(user.id)}, json=body)
    assert response.status_code < 300, response.text
    return response.json() if response.content else {}


async def test_the_category_follows_the_blocked_reason_through_patch(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    task = await make_task(session, world.project, world.pm.id, assignee_id=world.dev.id)
    blocked = await status_by_name(session, world.project.id, "Blocked")
    doing = await status_by_name(session, world.project.id, "In progress")
    await session.commit()
    url = f"/tasks/{task.id}"

    # the assignee blocks it without a category: other
    out = await call(
        client,
        world.dev,
        "PATCH",
        url,
        {"version": 1, "status_id": str(blocked.id), "blocked_reason": "No VPN"},
    )
    assert (out["blocked_reason"], out["blocked_category"]) == ("No VPN", "other")
    # ... then picks the category alone; the reason stays
    out = await call(
        client,
        world.dev,
        "PATCH",
        url,
        {"version": out["version"], "blocked_category": "access_or_dependency"},
    )
    assert (out["blocked_reason"], out["blocked_category"]) == ("No VPN", "access_or_dependency")
    # a new reason without a category keeps the category
    out = await call(
        client,
        world.dev,
        "PATCH",
        url,
        {"version": out["version"], "blocked_reason": "VPN form sent"},
    )
    assert out["blocked_category"] == "access_or_dependency"
    # unblocked: reason and category are cleared
    out = await call(
        client, world.dev, "PATCH", url, {"version": out["version"], "status_id": str(doing.id)}
    )
    assert (out["blocked_reason"], out["blocked_category"]) == (None, None)

    history = (
        await session.scalars(
            select(TaskActivity.changes)
            .where(TaskActivity.task_id == task.id)
            .order_by(TaskActivity.created_at)
        )
    ).all()
    assert [c["blocked_category"] for c in history if "blocked_category" in c] == [
        [None, "other"],
        ["other", "access_or_dependency"],
        ["access_or_dependency", None],
    ]


async def test_a_category_on_a_task_that_is_not_blocked_is_ignored(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    task = await make_task(session, world.project, world.pm.id)
    await session.commit()
    out = await call(
        client,
        world.pm,
        "PATCH",
        f"/tasks/{task.id}",
        {"version": 1, "blocked_category": "no_resource"},
    )
    assert out["blocked_category"] is None
    bad = await client.patch(
        f"{API}/tasks/{task.id}",
        headers={HEADER: str(world.pm.id)},
        json={"version": out["version"], "blocked_category": "holiday"},
    )
    assert bad.status_code == 422


async def test_create_and_report_blocker_take_a_category(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    blocked = await status_by_name(session, world.project.id, "Blocked")
    created = await call(
        client,
        world.pm,
        "POST",
        f"/projects/{world.project.id}/tasks",
        {
            "title": "Wait for the logo",
            "status_id": str(blocked.id),
            "blocked_reason": "Client sends it Monday",
            "blocked_category": "waiting_on_client",
        },
    )
    assert created["blocked_category"] == "waiting_on_client"

    task = await make_task(session, world.project, world.pm.id, assignee_id=world.dev.id)
    await session.commit()
    reported = await call(
        client,
        world.dev,
        "POST",
        f"/tasks/{task.id}/report-blocker",
        {"version": 1, "reason": "Nobody free to review", "category": "no_resource"},
    )
    assert (reported["status"]["category"], reported["blocked_category"]) == (
        "blocked",
        "no_resource",
    )
    plain = await make_task(session, world.project, world.pm.id, assignee_id=world.dev.id)
    await session.commit()
    reported = await call(
        client,
        world.dev,
        "POST",
        f"/tasks/{plain.id}/report-blocker",
        {"version": 1, "reason": "Unclear"},
    )
    assert reported["blocked_category"] == "other"


async def test_changing_a_status_category_moves_the_category_with_the_tasks(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    task = await make_task(session, world.project, world.pm.id)
    blocked = await status_by_name(session, world.project.id, "Blocked")
    await session.commit()
    await call(
        client,
        world.pm,
        "PATCH",
        f"/tasks/{task.id}",
        {
            "version": 1,
            "status_id": str(blocked.id),
            "blocked_reason": "Waiting",
            "blocked_category": "waiting_on_client",
        },
    )
    status_url = f"/projects/{world.project.id}/statuses/{blocked.id}"
    await call(client, world.pm, "PATCH", status_url, {"category": "in_progress"})
    out = await call(client, world.pm, "GET", f"/tasks/{task.id}")
    assert (out["blocked_reason"], out["blocked_category"]) == (None, None)
    await call(client, world.pm, "PATCH", status_url, {"category": "blocked"})
    out = await call(client, world.pm, "GET", f"/tasks/{task.id}")
    assert (out["blocked_reason"], out["blocked_category"]) == (
        "Moved to a blocked status.",
        "other",
    )


def _csv(*rows: tuple[str, str, str]) -> bytes:
    lines = ["Summary,Issue key,Status,Blocked category"]
    lines += [f"Task {key},{key},{status},{category}" for key, status, category in rows]
    return ("\r\n".join(lines) + "\r\n").encode()


def test_the_import_reads_the_blocked_category_column() -> None:
    parsed = parse_file(
        _csv(
            ("BC-1", "Blocked", "Waiting on client"),
            ("BC-2", "Blocked", "access/dependency"),
            ("BC-3", "Blocked", "no_resource"),
            ("BC-4", "Blocked", "Holiday"),
            ("BC-5", "Blocked", ""),
        ),
        "tasks.csv",
    )
    assert [r.blocked_category for r in parsed.rows] == [
        "waiting_on_client",
        "access_or_dependency",
        "no_resource",
        "other",
        None,
    ]
    assert [(w.field, w.message) for w in parsed.warnings] == [
        ("Blocked category", "Blocked category 'Holiday' is unknown; set to other.")
    ]


async def test_imported_blocked_tasks_keep_their_category(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    data = _csv(
        ("BC-1", "Blocked", "Waiting on client"),
        ("BC-2", "On hold", ""),
        ("BC-3", "To do", "No resource"),
    )
    response = await post_import(client, world.project, world.pm, data, dry_run=False)
    assert response.status_code == 200, response.text
    tasks = await tasks_by_external(session)
    assert {k: t.blocked_category for k, t in tasks.items()} == {
        "BC-1": "waiting_on_client",
        "BC-2": "other",
        "BC-3": None,
    }
