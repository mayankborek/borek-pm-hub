"""Management attention items (BE-04): lead PM writes, limit 5 open, resolved is final and stays
14 days, every change in the history, Managers notified."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.attention.models import AttentionItem
from app.common.enums import GlobalRole, ProjectRole
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import Project, ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_user
from tests.test_auth import HEADER, build_app, client_for

API = "/api/v1"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


class World:
    lead: User
    pm_member: User
    manager: User
    am: User
    project: Project


@pytest_asyncio.fixture
async def world(session: AsyncSession) -> World:
    w = World()
    w.lead = await make_user(session, GlobalRole.PM)
    w.pm_member = await make_user(session, GlobalRole.PM)
    w.manager = await make_user(session, GlobalRole.MANAGER)
    w.am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    org = Organisation(name="Acme", type="client")
    session.add(org)
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=org.id, user_id=w.am.id))
    w.project = await make_project(session, w.lead.id, "ATN")
    w.project.client_organisation_id = org.id
    w.project.project_type = "external"
    session.add(
        ProjectMember(
            project_id=w.project.id, user_id=w.pm_member.id, project_role=ProjectRole.DEVELOPER
        )
    )
    await session.commit()
    return w


def _url(w: World, suffix: str = "") -> str:
    return f"{API}/projects/{w.project.id}/attention-items{suffix}"


async def req(
    client: httpx.AsyncClient, user: User, method: str, url: str, body: Any = None, **params: Any
) -> httpx.Response:
    return await client.request(
        method, url, headers={HEADER: str(user.id)}, json=body, params=params or None
    )


async def add(client: httpx.AsyncClient, w: World, text_: str, type_: str = "decision") -> dict:
    response = await req(client, w.lead, "POST", _url(w), {"text": text_, "type": type_})
    assert response.status_code == 201, response.text
    return response.json()


async def test_the_lead_pm_adds_and_others_read_only(
    client: httpx.AsyncClient, world: World
) -> None:
    item = await add(client, world, "  Approve the extra sprint  ", "decision")
    assert (item["text"], item["type"], item["state"], item["version"]) == (
        "Approve the extra sprint",
        "decision",
        "open",
        1,
    )
    assert item["created_by"]["id"] == str(world.lead.id)

    for user in (world.manager, world.am):
        listed = await req(client, user, "GET", _url(world))
        assert listed.status_code == 200, listed.text
        assert listed.json()["can_edit"] is False
        assert [i["id"] for i in listed.json()["items"]] == [item["id"]]
        body = {"text": "x", "type": "nudge"}
        assert (await req(client, user, "POST", _url(world), body)).status_code == 403
        change = {"version": 1, "state": "communicated"}
        patch = await req(client, user, "PATCH", _url(world, f"/{item['id']}"), change)
        assert patch.status_code == 403
    member = await req(client, world.pm_member, "GET", _url(world))
    assert member.status_code == 403
    lead = (await req(client, world.lead, "GET", _url(world))).json()
    assert (lead["can_edit"], lead["open_count"], lead["limit"]) == (True, 1, 5)


async def test_at_most_five_open_or_communicated_items(
    client: httpx.AsyncClient, world: World
) -> None:
    items = [await add(client, world, f"Item {n}") for n in range(5)]
    communicated = await req(
        client,
        world.lead,
        "PATCH",
        _url(world, f"/{items[0]['id']}"),
        {"version": 1, "state": "communicated"},
    )
    assert communicated.status_code == 200
    sixth = await req(client, world.lead, "POST", _url(world), {"text": "6", "type": "nudge"})
    assert sixth.status_code == 409
    assert sixth.json()["error"]["code"] == "ATTENTION_LIMIT"
    # resolving one frees a place
    resolved = await req(
        client, world.lead, "POST", _url(world, f"/{items[1]['id']}/resolve"), {"version": 1}
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["resolved_by"]["id"] == str(world.lead.id)
    await add(client, world, "Item 6", "client_answer")


async def test_a_resolved_item_is_final(client: httpx.AsyncClient, world: World) -> None:
    item = await add(client, world, "Chase the client's answer", "client_answer")
    url = _url(world, f"/{item['id']}")
    done = await req(client, world.lead, "POST", f"{url}/resolve", {"version": 1})
    assert done.json()["state"] == "resolved"
    version = done.json()["version"]
    for method, path, body in (
        ("PATCH", url, {"version": version, "text": "again"}),
        ("PATCH", url, {"version": version, "state": "open"}),
        ("POST", f"{url}/resolve", {"version": version}),
        ("DELETE", url, None),
    ):
        response = await req(client, world.lead, method, path, body)
        assert response.status_code == 409, (method, response.text)
        assert response.json()["error"]["code"] == "ITEM_RESOLVED"
    # resolving through PATCH is not possible either
    other = await add(client, world, "Another")
    bad = await req(
        client,
        world.lead,
        "PATCH",
        _url(world, f"/{other['id']}"),
        {"version": 1, "state": "resolved"},
    )
    assert bad.status_code == 422


async def test_resolved_items_show_for_14_days_then_only_in_the_history(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    old = await add(client, world, "Old")
    new = await add(client, world, "New")
    still_open = await add(client, world, "Open")
    for item in (old, new):
        await req(client, world.lead, "POST", _url(world, f"/{item['id']}/resolve"), {"version": 1})
    await session.execute(
        update(AttentionItem)
        .where(AttentionItem.id == old["id"])
        .values(resolved_at=datetime.now(UTC) - timedelta(days=15))
    )
    await session.commit()
    recent = (await req(client, world.manager, "GET", _url(world))).json()
    assert [i["id"] for i in recent["items"]] == [still_open["id"], new["id"]]
    assert recent["open_count"] == 1
    everything = (
        await req(client, world.manager, "GET", _url(world), include_resolved="all")
    ).json()
    assert [i["id"] for i in everything["items"]] == [still_open["id"], new["id"], old["id"]]


async def test_every_change_is_in_the_history_and_managers_are_notified(
    client: httpx.AsyncClient, world: World
) -> None:
    item = await add(client, world, "Nudge the design team", "nudge")
    url = _url(world, f"/{item['id']}")
    changed = await req(
        client,
        world.lead,
        "PATCH",
        url,
        {"version": 1, "text": "Nudge design about the logo", "state": "communicated"},
    )
    assert changed.status_code == 200, changed.text
    await req(client, world.lead, "POST", f"{url}/resolve", {"version": changed.json()["version"]})
    history = (await req(client, world.manager, "GET", f"{url}/history")).json()["items"]
    assert [(h["action"], h["actor"]["id"], h["before"], h["after"]) for h in history] == [
        (
            "created",
            str(world.lead.id),
            None,
            {"text": "Nudge the design team", "type": "nudge", "state": "open"},
        ),
        (
            "updated",
            str(world.lead.id),
            {"text": "Nudge the design team", "state": "open"},
            {"text": "Nudge design about the logo", "state": "communicated"},
        ),
        ("resolved", str(world.lead.id), {"state": "communicated"}, {"state": "resolved"}),
    ]

    inbox = (await req(client, world.manager, "GET", f"{API}/me/notifications")).json()
    added = [n for n in inbox["items"] if n["type"] == "attention_item.added"]
    assert len(added) == 1
    assert added[0]["params"]["code"] == "ATN"
    assert added[0]["params"]["type"] == "nudge"
    lead_inbox = (await req(client, world.lead, "GET", f"{API}/me/notifications")).json()
    assert not [n for n in lead_inbox["items"] if n["type"] == "attention_item.added"]


async def test_removing_an_open_item_archives_it(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    item = await add(client, world, "Typo item")
    url = _url(world, f"/{item['id']}")
    assert (await req(client, world.lead, "DELETE", url)).status_code == 204
    assert (await req(client, world.lead, "GET", url)).status_code == 404
    listed = (await req(client, world.lead, "GET", _url(world), include_resolved="all")).json()
    assert listed["items"] == [] and listed["open_count"] == 0
    kept = await session.get(AttentionItem, item["id"])
    assert kept is not None and kept.archived_at is not None


async def test_invalid_input_is_refused(client: httpx.AsyncClient, world: World) -> None:
    for body in (
        {"text": "", "type": "decision"},
        {"text": "   ", "type": "decision"},
        {"text": "x" * 501, "type": "decision"},
        {"text": "ok", "type": "wish"},
        {"text": "ok", "type": "decision", "state": "resolved"},
    ):
        response = await req(client, world.lead, "POST", _url(world), body)
        assert response.status_code == 422, (body, response.text)


async def test_the_database_keeps_resolved_items_consistent(
    session: AsyncSession, world: World
) -> None:
    with pytest.raises(IntegrityError):
        await session.execute(
            text(
                "INSERT INTO attention_items (project_id, text, item_type, state, created_by) "
                "VALUES (:p, 'x', 'decision', 'resolved', :u)"
            ),
            {"p": world.project.id, "u": world.lead.id},
        )
    await session.rollback()
