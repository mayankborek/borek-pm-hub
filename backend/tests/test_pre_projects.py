"""Pre-Projects (CR 1) and the Project Offer (CR 2): who sees what, the audit trail, the PM
notification, versions, the status flow and "Create project from offer"."""

# ruff: noqa: F811

import io
import zipfile
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access_policy.models import RolePermissionSetting
from app.audit.models import AuditEvent
from app.common.borek_pdf import BorekPdf
from app.common.enums import GlobalRole
from app.notifications.models import Notification
from app.preprojects import extract
from app.preprojects.models import PreProject
from app.users.models import User
from tests.conftest import make_user
from tests.test_auth import HEADER, build_app, client_for

API = "/api/v1"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


def who(user: User) -> dict[str, str]:
    return {HEADER: str(user.id)}


class World:
    manager: User
    pm: User
    other_pm: User
    am: User
    other_am: User
    dev: User
    admin: User
    client_user: User
    record: dict[str, Any]


@pytest_asyncio.fixture
async def world(session: AsyncSession, client: httpx.AsyncClient) -> World:
    w = World()
    w.manager = await make_user(session, GlobalRole.MANAGER)
    w.pm = await make_user(session, GlobalRole.PM)
    w.other_pm = await make_user(session, GlobalRole.PM)
    w.am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    w.other_am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    w.dev = await make_user(session, GlobalRole.DEVELOPER)
    w.admin = await make_user(session, GlobalRole.ADMIN)
    w.client_user = await make_user(session, GlobalRole.CLIENT)
    created = await client.post(
        f"{API}/pre-projects",
        headers=who(w.manager),
        json={
            "client_name": "Acme GmbH",
            "contact_name": "Erika Muster",
            "contact_position": "CTO",
            "account_manager_id": str(w.am.id),
            "project_manager_id": str(w.pm.id),
            "problem_statement": "Orders get lost between systems.",
            "project_type": "Fixed price",
            "size_tier": "M",
            "decision_date": "2027-02-01",
            "second_meeting_date": "2027-01-15",
        },
    )
    assert created.status_code == 201, created.text
    w.record = created.json()
    return w


def url(w: World, tail: str = "") -> str:
    return f"{API}/pre-projects/{w.record['id']}{tail}"


# --- CR 1: who sees what --------------------------------------------------------------------


async def test_each_role_sees_exactly_its_records_and_nothing_else_by_url(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    other = await client.post(
        f"{API}/pre-projects",
        headers=who(world.manager),
        json={
            "client_name": "Globex",
            "account_manager_id": str(world.other_am.id),
            "project_manager_id": str(world.other_pm.id),
        },
    )
    other_id = other.json()["id"]

    async def ids(user: User) -> set[str]:
        response = await client.get(f"{API}/pre-projects", headers=who(user))
        assert response.status_code == 200, response.text
        return {r["id"] for r in response.json()["items"]}

    everything = {world.record["id"], other_id}
    assert await ids(world.manager) == everything
    assert await ids(world.admin) == everything  # all, for configuration
    assert await ids(world.pm) == {world.record["id"]}
    assert await ids(world.am) == everything  # the same as the Manager (CR 1)
    assert await ids(world.other_am) == everything
    assert await ids(world.other_pm) == {other_id}
    # Developer and Client: no tab, no list, no record by direct URL.
    for user in (world.dev, world.client_user):
        assert (await client.get(f"{API}/pre-projects", headers=who(user))).status_code == 403
        assert (await client.get(url(world), headers=who(user))).status_code == 403
    # Someone else's record by direct URL: 403, never the data.
    denied = await client.get(url(world), headers=who(world.other_pm))
    assert denied.status_code == 403
    assert "Acme" not in denied.text


async def test_the_details_are_locked_and_only_the_manager_assigns_the_pm(
    client: httpx.AsyncClient, world: World
) -> None:
    for user in (world.pm, world.am, world.admin):
        record = (await client.get(url(world), headers=who(user))).json()
        assert record["can_assign"] is False, user.global_role
        refused = await client.patch(
            url(world),
            headers=who(user),
            json={"version": 1, "project_manager_id": str(world.other_pm.id)},
        )
        assert refused.status_code == 403, user.global_role

    as_manager = who(world.manager)
    assert (await client.get(url(world), headers=as_manager)).json()["can_assign"] is True
    for locked in (
        {"client_name": "Other"},
        {"problem_statement": "x"},
        {"size_tier": "L"},
        {"decision_date": "2027-03-01"},
        {"account_manager_id": str(world.other_am.id)},
        {"status": "Won"},
    ):
        body = {"version": 1, "project_manager_id": str(world.other_pm.id), **locked}
        refused = await client.patch(url(world), headers=as_manager, json=body)
        assert refused.status_code == 422, locked
    body = {"version": 1, "project_manager_id": str(world.other_pm.id)}
    assigned = await client.patch(url(world), headers=as_manager, json=body)
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["project_manager"]["id"] == str(world.other_pm.id)
    stale = await client.patch(url(world), headers=as_manager, json=body)
    assert stale.status_code == 409


async def test_the_detail_header_has_every_field(client: httpx.AsyncClient, world: World) -> None:
    record = (await client.get(url(world), headers=who(world.manager))).json()

    assert record["client_name"] == "Acme GmbH"
    assert (record["contact_name"], record["contact_position"]) == ("Erika Muster", "CTO")
    assert record["account_manager"]["id"] == str(world.am.id)
    assert record["project_manager"]["id"] == str(world.pm.id)
    assert record["problem_statement"] == "Orders get lost between systems."
    assert (record["project_type"], record["size_tier"]) == ("Fixed price", "M")
    assert (record["decision_date"], record["second_meeting_date"]) == ("2027-02-01", "2027-01-15")
    assert record["status"] == "New"


async def test_assigning_the_pm_notifies_the_am_and_the_pm_and_is_audited(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    created = (
        await session.scalars(
            select(Notification).where(Notification.type == "pre_project.assigned")
        )
    ).all()
    assert {n.recipient_id for n in created} == {world.am.id, world.pm.id}

    changed = await client.patch(
        url(world),
        headers=who(world.manager),
        json={"version": 1, "project_manager_id": str(world.other_pm.id)},
    )
    assert changed.status_code == 200, changed.text

    after = (
        await session.scalars(
            select(Notification).where(Notification.type == "pre_project.assigned")
        )
    ).all()
    new = [n for n in after if n.id not in {c.id for c in created}]
    assert {n.recipient_id for n in new} == {world.am.id, world.other_pm.id, world.pm.id}
    # The notification can be read by its recipient and links to the record.
    inbox = (await client.get(f"{API}/me/notifications", headers=who(world.am))).json()
    assert any(
        n["type"] == "pre_project.assigned" and n["entity_id"] == world.record["id"]
        for n in inbox["items"]
    )


async def test_every_view_edit_and_assignment_is_in_the_audit_log(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await client.get(f"{API}/pre-projects", headers=who(world.pm))
    await client.get(url(world), headers=who(world.pm))
    await client.patch(
        url(world),
        headers=who(world.manager),
        json={"version": 1, "project_manager_id": str(world.other_pm.id)},
    )

    events = (
        await session.scalars(select(AuditEvent).where(AuditEvent.entity_type == "pre_project"))
    ).all()
    seen = {(e.action, e.actor_id) for e in events}
    assert ("pre_project.created", world.manager.id) in seen
    assert ("pre_project.listed", world.pm.id) in seen
    assert ("pre_project.viewed", world.pm.id) in seen
    assert ("pre_project.pm_assigned", world.manager.id) in seen
    assigned = next(
        e
        for e in events
        if e.action == "pre_project.pm_assigned" and e.actor_id == world.manager.id
    )
    assert assigned.before["project_manager_id"] == str(world.pm.id)
    assert assigned.after["project_manager_id"] == str(world.other_pm.id)
    assert all(e.at is not None for e in events)  # with a timestamp


async def test_the_administrator_can_switch_the_tab_off_for_a_role(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    session.add(
        RolePermissionSetting(role="account_manager", permission="pre_projects", enabled=False)
    )
    await session.flush()

    assert (await client.get(f"{API}/pre-projects", headers=who(world.am))).status_code == 403
    assert (await client.get(url(world), headers=who(world.am))).status_code == 403
    assert (
        await client.get(url(world), headers=who(world.pm))
    ).status_code == 200  # others unchanged


def _docx(lines: list[str], rows: list[list[str]] | None = None) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paragraphs = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
    table = "".join(
        "<w:tr>"
        + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in row)
        + "</w:tr>"
        for row in rows or []
    )
    body = f"{paragraphs}<w:tbl>{table}</w:tbl>" if rows else paragraphs
    document = (
        f'<?xml version="1.0"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def _pdf(lines: list[str]) -> bytes:
    pdf = BorekPdf()
    pdf.add_page()
    for line in lines:
        pdf.paragraph(line)
    return bytes(pdf.output())


def test_the_reader_finds_phases_and_milestones_in_plain_lines() -> None:
    found = extract.parse(
        [
            "Phase 1 - Analyse  2027-01-04 to 2027-01-29",
            "Meilenstein 1: Abnahme Konzept, 29.01.2027",
            "Some other text 12.12.2027",
        ]
    )

    assert found is not None
    assert [(p.name, p.start_date.isoformat()) for p in found.phases] == [("Analyse", "2027-01-04")]
    assert [(m.title, m.phase) for m in found.milestones] == [("Abnahme Konzept", "Analyse")]
    assert extract.parse(["nothing to see"]) is None


async def test_pre_project_picklists_use_the_administrators_values(
    client: httpx.AsyncClient, world: World
) -> None:
    options = (await client.get(f"{API}/pre-projects/options", headers=who(world.manager))).json()
    assert options["statuses"][0] == "New" and "XL" in options["size_tiers"]
    added = await client.post(
        f"{API}/admin/picklists/pre_project_size/values",
        headers=who(world.admin),
        json={"value": "XXL"},
    )
    assert added.status_code == 201, added.text
    after = (await client.get(f"{API}/pre-projects/options", headers=who(world.manager))).json()
    assert after["size_tiers"] == ["XXL"]  # the saved list replaces the built-in start values
    ok = await client.post(
        f"{API}/pre-projects",
        headers=who(world.manager),
        json={"client_name": "Sized", "size_tier": "XXL"},
    )
    assert ok.status_code == 201, ok.text
    assert PreProject.__tablename__ == "pre_projects"
