"""Managers do not change tasks for now (Mayank 14.12.2026): the API refuses every task change
with 403, while reading and commenting keep working and other roles are not affected."""

from collections.abc import AsyncIterator

import httpx
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole
from tests.conftest import make_project, make_task, make_user
from tests.test_auth import HEADER, build_app, client_for

API = "/api/v1"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


async def test_manager_gets_403_on_every_task_change_but_still_reads_and_comments(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    manager = await make_user(session, GlobalRole.MANAGER)
    project = await make_project(session, pm.id)
    task = await make_task(session, project, pm.id)
    other = await make_task(session, project, pm.id, title="Other task")
    await session.commit()
    as_manager = {HEADER: str(manager.id)}

    refused: list[tuple[str, str, dict[str, object] | None]] = [
        ("POST", f"/projects/{project.id}/tasks", {"title": "New"}),
        ("PATCH", f"/tasks/{task.id}", {"version": 1, "title": "Renamed"}),
        ("PATCH", f"/tasks/{task.id}", {"version": 1, "priority": "high"}),
        ("PUT", f"/tasks/{task.id}/assignee", {"version": 1, "assignee_id": str(pm.id)}),
        ("POST", f"/tasks/{task.id}/report-blocker", {"version": 1, "reason": "Waiting"}),
        ("POST", f"/tasks/{task.id}/links", {"kind": "blocks", "task_id": str(other.id)}),
        ("DELETE", f"/tasks/{task.id}", None),
    ]
    for method, path, body in refused:
        response = await client.request(method, API + path, json=body, headers=as_manager)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["error"]["code"] == "FORBIDDEN"

    assert (await client.get(f"{API}/tasks/{task.id}", headers=as_manager)).status_code == 200
    listed = await client.get(f"{API}/projects/{project.id}/tasks", headers=as_manager)
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    comment = await client.post(
        f"{API}/tasks/{task.id}/comments", json={"body": "Looks good"}, headers=as_manager
    )
    assert comment.status_code == 201, comment.text

    # The project's lead PM is not affected.
    renamed = await client.patch(
        f"{API}/tasks/{task.id}",
        json={"version": 1, "title": "Renamed"},
        headers={HEADER: str(pm.id)},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "Renamed"
