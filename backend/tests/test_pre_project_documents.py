"""BF-AT-05 / BF-AT-06: the Manager creates a Pre-Project (can_create, validation, audit,
notifications) and documents on a Pre-Project (upload, list, download) with the role matrix, the
audit trail and the shared upload checks."""

# ruff: noqa: F811

from collections.abc import AsyncIterator

import httpx
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.notifications.models import Notification
from app.users.models import User
from tests.test_auth import build_app, client_for
from tests.test_pre_projects import API, World, who, world  # noqa: F401


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


def docs(w: World, tail: str = "") -> str:
    return f"{API}/pre-projects/{w.record['id']}/documents{tail}"


async def put(
    client: httpx.AsyncClient,
    w: World,
    user: User,
    name: str = "brief.pdf",
    data: bytes = b"%PDF-1",
) -> httpx.Response:
    return await client.post(
        docs(w), headers=who(user), files={"file": (name, data, "application/octet-stream")}
    )


async def actions(session: AsyncSession) -> set[str]:
    return set((await session.scalars(select(AuditEvent.action))).all())


# --- create (BF-AT-05) ------------------------------------------------------------------------


async def test_only_the_manager_is_told_it_can_create(
    client: httpx.AsyncClient, world: World
) -> None:
    flags = {}
    for name in ("manager", "pm", "am", "admin"):
        response = await client.get(f"{API}/pre-projects", headers=who(getattr(world, name)))
        assert response.status_code == 200, name
        flags[name] = response.json()["can_create"]
    assert flags == {"manager": True, "pm": False, "am": False, "admin": False}
    for user in (world.dev, world.client_user):
        assert (await client.get(f"{API}/pre-projects", headers=who(user))).status_code == 403


async def test_create_validates_notifies_and_audits_and_other_roles_cannot(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    body = {
        "client_name": "Initech",
        "project_type": "Retainer",
        "size_tier": "L",
        "status": "Qualified",
        "project_manager_id": str(world.pm.id),
        "account_manager_id": str(world.am.id),
    }
    ok = await client.post(f"{API}/pre-projects", headers=who(world.manager), json=body)
    assert ok.status_code == 201, ok.text
    assert ok.json()["status"] == "Qualified"
    assert "pre_project.created" in await actions(session)
    notified = {
        n.recipient_id
        for n in (
            await session.scalars(
                select(Notification).where(Notification.recipient_id == world.pm.id)
            )
        ).all()
    }
    assert world.pm.id in notified

    for bad in (
        {**body, "client_name": "  "},
        {**body, "project_type": "Nonsense"},
        {**body, "size_tier": "XXL"},
        {**body, "status": "Nonsense"},
        {**body, "project_manager_id": str(world.am.id)},  # not a PM
        {**body, "account_manager_id": str(world.pm.id)},  # not an AM
    ):
        refused = await client.post(f"{API}/pre-projects", headers=who(world.manager), json=bad)
        assert refused.status_code == 422, bad
    for user in (world.pm, world.am, world.admin, world.dev, world.client_user):
        assert (
            await client.post(f"{API}/pre-projects", headers=who(user), json=body)
        ).status_code == 403


# --- documents (BF-AT-06) ---------------------------------------------------------------------


async def test_manager_and_assigned_pm_upload_and_everyone_with_access_lists_and_downloads(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    first = await put(client, world, world.manager, "brief.pdf", b"%PDF-manager")
    second = await put(client, world, world.pm, "notes.txt", b"hello")
    assert first.status_code == 201 and second.status_code == 201, first.text + second.text
    assert first.json()["uploaded_by"]["id"] == str(world.manager.id)

    for user, can_upload in (
        (world.manager, True),
        (world.pm, True),
        (world.am, False),
        (world.admin, False),
    ):
        listed = await client.get(docs(world), headers=who(user))
        assert listed.status_code == 200
        assert listed.json()["can_upload"] is can_upload
        assert {d["file_name"] for d in listed.json()["items"]} == {"brief.pdf", "notes.txt"}
        file = await client.get(docs(world, f"/{first.json()['id']}/file"), headers=who(user))
        assert file.status_code == 200 and file.content == b"%PDF-manager"
        assert file.headers["x-content-type-options"] == "nosniff"

    found = await actions(session)
    assert {
        "pre_project.document_uploaded",
        "pre_project.documents_viewed",
        "pre_project.document_downloaded",
    } <= found
    event = await session.scalar(
        select(AuditEvent).where(AuditEvent.action == "pre_project.document_downloaded")
    )
    assert event is not None and event.actor_id is not None and event.at is not None


async def test_everyone_else_is_refused_by_direct_url(
    client: httpx.AsyncClient, world: World
) -> None:
    uploaded = (await put(client, world, world.manager)).json()
    for user in (world.other_pm, world.other_am, world.dev, world.client_user):
        assert (await client.get(docs(world), headers=who(user))).status_code == 403
        assert (
            await client.get(docs(world, f"/{uploaded['id']}/file"), headers=who(user))
        ).status_code == 403
        assert (await put(client, world, user)).status_code == 403
    # read-only roles can not upload either
    for user in (world.am, world.admin):
        assert (await put(client, world, user)).status_code == 403


async def test_upload_uses_the_shared_checks_and_a_foreign_document_id_is_404(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    assert (await put(client, world, world.pm, "run.exe", b"MZ")).status_code == 415
    assert (await put(client, world, world.pm, "empty.pdf", b"")).status_code == 422
    other = await client.post(
        f"{API}/pre-projects",
        headers=who(world.manager),
        json={"client_name": "Globex", "project_manager_id": str(world.pm.id)},
    )
    mine = (await put(client, world, world.pm)).json()
    wrong = await client.get(
        f"{API}/pre-projects/{other.json()['id']}/documents/{mine['id']}/file",
        headers=who(world.manager),
    )
    assert wrong.status_code == 404
    # the offer workflow is untouched: a document is not an offer version
    offer = await client.get(
        f"{API}/pre-projects/{world.record['id']}/offer", headers=who(world.manager)
    )
    assert offer.json()["offer"] is None
