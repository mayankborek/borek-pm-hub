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
from app.milestones.models import Milestone, ProjectPhase
from app.notifications.models import Notification
from app.organisations.models import Organisation, OrganisationAccountManager
from app.preprojects import extract
from app.preprojects.models import PreProject
from app.projects.models import Project
from app.users.models import User
from tests.conftest import make_project, make_user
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
    assert await ids(world.am) == {world.record["id"]}
    assert await ids(world.other_pm) == {other_id}
    # Developer and Client: no tab, no list, no record by direct URL.
    for user in (world.dev, world.client_user):
        assert (await client.get(f"{API}/pre-projects", headers=who(user))).status_code == 403
        assert (await client.get(url(world), headers=who(user))).status_code == 403
    # Someone else's record by direct URL: 403, never the data.
    for user in (world.other_pm, world.other_am):
        denied = await client.get(url(world), headers=who(user))
        assert denied.status_code == 403
        assert "Acme" not in denied.text


async def test_read_only_roles_cannot_edit_and_are_told_so(
    client: httpx.AsyncClient, world: World
) -> None:
    for user, can_edit in (
        (world.manager, True),
        (world.pm, True),
        (world.am, False),
        (world.admin, False),
    ):
        record = (await client.get(url(world), headers=who(user))).json()
        assert record["can_edit"] is can_edit, user.global_role
    for user in (world.am, world.admin):  # no edit controls, and the API says no as well
        patch = await client.patch(
            url(world), headers=who(user), json={"version": 1, "status": "Qualified"}
        )
        assert patch.status_code == 403
        offer = await client.put(
            url(world, "/offer"), headers=who(user), json={"form": {"client": "x"}}
        )
        assert offer.status_code == 403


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


async def test_pm_edits_content_but_only_the_manager_assigns(
    client: httpx.AsyncClient, world: World
) -> None:
    content = await client.patch(
        url(world),
        headers=who(world.pm),
        json={"version": 1, "status": "Qualified", "size_tier": "L"},
    )
    reassign = await client.patch(
        url(world),
        headers=who(world.pm),
        json={"version": 2, "project_manager_id": str(world.other_pm.id)},
    )
    stale = await client.patch(
        url(world), headers=who(world.pm), json={"version": 1, "status": "Won"}
    )
    unknown = await client.patch(
        url(world), headers=who(world.pm), json={"version": 2, "size_tier": "XXL"}
    )

    assert content.status_code == 200, content.text
    assert (content.json()["status"], content.json()["size_tier"]) == ("Qualified", "L")
    assert reassign.status_code == 403
    assert stale.status_code == 409
    assert unknown.status_code == 422  # a value that is not on the picklist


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
        url(world), headers=who(world.pm), json={"version": 1, "status": "Qualified"}
    )
    await client.patch(
        url(world),
        headers=who(world.manager),
        json={"version": 2, "project_manager_id": str(world.other_pm.id)},
    )

    events = (
        await session.scalars(select(AuditEvent).where(AuditEvent.entity_type == "pre_project"))
    ).all()
    seen = {(e.action, e.actor_id) for e in events}
    assert ("pre_project.created", world.manager.id) in seen
    assert ("pre_project.listed", world.pm.id) in seen
    assert ("pre_project.viewed", world.pm.id) in seen
    assert ("pre_project.updated", world.pm.id) in seen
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


# --- CR 2: the Project Offer ----------------------------------------------------------------

FORM = {
    "client": "Acme GmbH",
    "summary": "Connect the order system.",
    "scope": "Interfaces, migration, training.",
    "phases": [
        {"name": "Discovery", "start_date": "2027-03-01", "end_date": "2027-03-31"},
        {"name": "Build", "start_date": "2027-04-01", "end_date": "2027-06-30"},
    ],
    "milestones": [
        {
            "title": "Kick-off done",
            "phase": "Discovery",
            "due_date": "2027-03-05",
            "deliverable": "Minutes",
        },
        {"title": "Go-live", "phase": "Build", "due_date": "2027-06-28", "deliverable": None},
    ],
}


async def save(
    client: httpx.AsyncClient, world: World, user: User | None = None, version: int | None = None
) -> dict[str, Any]:
    response = await client.put(
        url(world, "/offer"), headers=who(user or world.pm), json={"form": FORM, "version": version}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_every_save_is_a_new_version_and_older_ones_stay(
    client: httpx.AsyncClient, world: World
) -> None:
    first = await save(client, world)
    second = await save(client, world, world.manager, first["offer"]["version"])

    offer = second["offer"]
    assert [v["number"] for v in offer["versions"]] == [2, 1]  # newest first, both still there
    assert offer["status"] == "draft"
    pdf_v1 = await client.get(f"{API}/offers/{offer['id']}/versions/1/pdf", headers=who(world.pm))
    assert pdf_v1.status_code == 200 and pdf_v1.content.startswith(b"%PDF")
    stale = await client.put(
        url(world, "/offer"),
        headers=who(world.pm),
        json={"form": FORM, "version": first["offer"]["version"]},
    )
    assert stale.status_code == 409


async def test_status_flow_and_the_create_button_only_for_an_accepted_offer(
    client: httpx.AsyncClient, world: World
) -> None:
    offer = (await save(client, world))["offer"]

    async def move(status: str, user: User | None = None) -> httpx.Response:
        current = (await client.get(url(world, "/offer"), headers=who(world.pm))).json()["offer"]
        return await client.post(
            url(world, "/offer/status"),
            headers=who(user or world.pm),
            json={"version": current["version"], "status": status},
        )

    assert (await move("accepted")).status_code == 409  # Draft cannot jump to Accepted
    assert (await move("sent")).status_code == 200
    sent = (await client.get(url(world, "/offer"), headers=who(world.pm))).json()["offer"]
    assert sent["can_create_project"] is False  # not for a Sent offer
    assert (
        await client.get(url(world, "/create-project"), headers=who(world.pm))
    ).status_code == 409
    assert (await move("accepted")).status_code == 200
    accepted = (await client.get(url(world, "/offer"), headers=who(world.pm))).json()["offer"]
    assert accepted["can_create_project"] is True and accepted["can_edit"] is False
    # An accepted offer cannot change any more.
    locked = await client.put(url(world, "/offer"), headers=who(world.pm), json={"form": FORM})
    assert locked.status_code == 409
    # Only the record's PM sees the button; the Manager edits offers but cannot create projects.
    as_manager = (await client.get(url(world, "/offer"), headers=who(world.manager))).json()[
        "offer"
    ]
    assert as_manager["can_create_project"] is False
    assert (
        await client.get(url(world, "/create-project"), headers=who(world.manager))
    ).status_code == 403
    assert offer["id"] == accepted["id"]


async def accept(client: httpx.AsyncClient, world: World) -> None:
    await save(client, world)
    for status in ("sent", "accepted"):
        version = (await client.get(url(world, "/offer"), headers=who(world.pm))).json()["offer"][
            "version"
        ]
        moved = await client.post(
            url(world, "/offer/status"),
            headers=who(world.pm),
            json={"version": version, "status": status},
        )
        assert moved.status_code == 200, moved.text


async def test_create_project_from_a_created_offer_makes_exactly_its_phases_and_milestones(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await accept(client, world)
    preview = (await client.get(url(world, "/create-project"), headers=who(world.pm))).json()
    assert [p["name"] for p in preview["phases"]] == ["Discovery", "Build"]
    assert (preview["start_date"], preview["target_end_date"]) == ("2027-03-01", "2027-06-30")

    created = await client.post(
        url(world, "/create-project"), headers=who(world.pm), json={**preview, "code": "acme-erp"}
    )

    assert created.status_code == 201, created.text
    project_id = created.json()["project_id"]
    phases = (
        await session.scalars(select(ProjectPhase).where(ProjectPhase.project_id == project_id))
    ).all()
    milestones = (
        await session.scalars(select(Milestone).where(Milestone.project_id == project_id))
    ).all()
    assert sorted(p.name for p in phases) == ["Build", "Discovery"]
    assert sorted(m.name for m in milestones) == ["Go-live", "Kick-off done"]
    project = await session.get(Project, project_id)
    assert project is not None and project.project_type == "external"  # a client deal
    organisation = await session.get(Organisation, project.client_organisation_id)
    assert organisation is not None and organisation.name == "Acme GmbH"  # made with the project
    by_name = {p.id: p.name for p in phases}
    assert {m.name: by_name[m.phase_id] for m in milestones} == {
        "Kick-off done": "Discovery",
        "Go-live": "Build",
    }
    # Both link to each other, and the offer moved to the project.
    record = (await client.get(url(world), headers=who(world.pm))).json()
    assert record["project_id"] == project_id
    offer = (await client.get(url(world, "/offer"), headers=who(world.pm))).json()["offer"]
    assert offer["project_id"] == project_id and offer["pre_project_id"] == world.record["id"]
    on_project = await client.get(f"{API}/projects/{project_id}/offer", headers=who(world.manager))
    assert on_project.json()["offer"]["id"] == offer["id"]
    assert ("offer.project_created", world.pm.id) in {
        (e.action, e.actor_id) for e in (await session.scalars(select(AuditEvent))).all()
    }
    again = await client.post(
        url(world, "/create-project"), headers=who(world.pm), json={**preview, "code": "acme-2"}
    )
    assert again.status_code == 409  # one project per offer


async def test_a_failed_creation_leaves_nothing_behind(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await accept(client, world)
    as_pm = who(world.pm)  # read before the failed request rolls the shared session back
    await make_project(session, world.pm.id, code="TAKEN")
    preview = (await client.get(url(world, "/create-project"), headers=as_pm)).json()
    before = len((await session.scalars(select(ProjectPhase))).all())

    clash = await client.post(
        url(world, "/create-project"), headers=as_pm, json={**preview, "code": "TAKEN"}
    )

    assert clash.status_code == 409
    assert len((await session.scalars(select(ProjectPhase))).all()) == before
    record = (await client.get(url(world), headers=as_pm)).json()
    assert record["project_id"] is None  # still waiting, nothing half-made


async def test_the_reviewed_preview_is_what_gets_created(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await accept(client, world)
    preview = (await client.get(url(world, "/create-project"), headers=who(world.pm))).json()
    edited = {
        **preview,
        "code": "ACME-1",
        "name": "Acme ERP",
        "phases": preview["phases"][:1],
        "milestones": [m for m in preview["milestones"] if m["phase"] == "Discovery"],
    }

    created = await client.post(url(world, "/create-project"), headers=who(world.pm), json=edited)

    assert created.status_code == 201, created.text
    assert (created.json()["phases"], created.json()["milestones"]) == (1, 1)
    project = await session.get(Project, created.json()["project_id"])
    assert project is not None and project.name == "Acme ERP"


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


async def upload(
    client: httpx.AsyncClient, world: World, name: str, data: bytes, user: User | None = None
) -> httpx.Response:
    return await client.post(
        url(world, "/offer/upload"),
        headers=who(user or world.pm),
        files={"file": (name, data, "application/octet-stream")},
    )


async def test_an_uploaded_word_offer_is_read_for_phases_and_milestones(
    client: httpx.AsyncClient, world: World
) -> None:
    data = _docx(
        ["Project offer Acme", "Phase 1: Discovery 01.03.2027 - 31.03.2027"],
        rows=[
            ["Phase 2", "Build", "01.04.2027", "30.06.2027"],
            ["Milestone", "Go-live", "28.06.2027", "Deliverable: Live system"],
        ],
    )

    response = await upload(client, world, "offer.docx", data)

    assert response.status_code == 201, response.text
    offer = response.json()["offer"]
    found = offer["extraction"]
    assert [p["name"] for p in found["phases"]] == ["Discovery", "Build"]
    assert [
        (m["title"], m["due_date"], m["phase"], m["deliverable"]) for m in found["milestones"]
    ] == [("Go-live", "2027-06-28", "Build", "Live system")]
    assert (
        offer["versions"][0]["source"] == "uploaded" and offer["versions"][0]["has_phases"] is True
    )


async def test_an_uploaded_pdf_is_read_and_one_without_a_plan_gives_nothing_to_review(
    client: httpx.AsyncClient, world: World
) -> None:
    with_plan = await upload(
        client,
        world,
        "offer.pdf",
        _pdf(["Phase 1: Discovery 01.03.2027 - 31.03.2027", "Milestone: Kick-off 05.03.2027"]),
    )
    plain = await upload(
        client, world, "letter.pdf", _pdf(["Dear Sir or Madam,", "thank you for your interest."])
    )

    assert [p["name"] for p in with_plan.json()["offer"]["extraction"]["phases"]] == ["Discovery"]
    assert plain.json()["offer"]["extraction"] is None  # nothing found: the PM fills it in by hand
    assert plain.json()["offer"]["versions"][0]["has_phases"] is False
    assert [v["number"] for v in plain.json()["offer"]["versions"]] == [2, 1]
    file = await client.get(
        f"{API}/offers/{plain.json()['offer']['id']}/versions/1/file", headers=who(world.pm)
    )
    assert file.status_code == 200 and file.content.startswith(b"%PDF")


async def test_only_pdf_and_word_files_are_accepted(
    client: httpx.AsyncClient, world: World
) -> None:
    refused = await upload(client, world, "offer.exe", b"MZ")
    sheet = await upload(client, world, "offer.xlsx", b"PK")

    assert refused.status_code == 415 and sheet.status_code == 415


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


async def test_offer_access_and_audit_on_the_pre_project(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    offer = (await save(client, world))["offer"]
    assert (
        await client.get(url(world, "/offer"), headers=who(world.am))
    ).status_code == 200  # own: view
    assert (await client.get(url(world, "/offer"), headers=who(world.other_pm))).status_code == 403
    for user in (world.dev, world.client_user):
        assert (await client.get(url(world, "/offer"), headers=who(user))).status_code == 403
        assert (
            await client.get(f"{API}/offers/{offer['id']}/versions/1/pdf", headers=who(user))
        ).status_code == 403
    assert (
        await client.get(f"{API}/offers/{offer['id']}/versions/1/pdf", headers=who(world.am))
    ).status_code == 200

    actions = {
        e.action
        for e in (
            await session.scalars(select(AuditEvent).where(AuditEvent.entity_type == "offer"))
        ).all()
    }
    assert {"offer.created", "offer.viewed", "offer.exported"} <= actions


async def test_the_offer_of_a_delivery_project_manager_uploads_pm_and_am_view(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    organisation = Organisation(name="Initech", type="client")
    session.add(organisation)
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=organisation.id, user_id=world.am.id))
    project = await make_project(session, world.pm.id, code="DEL")
    project.client_organisation_id = organisation.id
    project.project_type = "external"
    await session.flush()
    endpoint = f"{API}/projects/{project.id}/offer"

    empty = await client.get(endpoint, headers=who(world.manager))
    first = await client.post(
        f"{endpoint}/upload",
        headers=who(world.manager),
        files={"file": ("offer.pdf", _pdf(["Hello"]), "application/pdf")},
    )
    replaced = await client.post(
        f"{endpoint}/upload",
        headers=who(world.pm),
        files={"file": ("offer-v2.pdf", _pdf(["Hello again"]), "application/pdf")},
    )

    assert empty.json() == {"offer": None, "can_edit": True}
    assert first.status_code == 201 and replaced.status_code == 201, replaced.text
    assert [v["number"] for v in replaced.json()["offer"]["versions"]] == [
        2,
        1,
    ]  # replaced, v1 stays
    assert (await client.get(endpoint, headers=who(world.am))).json()[
        "can_edit"
    ] is False  # view only
    am_upload = await client.post(
        f"{endpoint}/upload",
        headers=who(world.am),
        files={"file": ("x.pdf", _pdf(["x"]), "application/pdf")},
    )
    assert am_upload.status_code == 403
    for user in (world.dev, world.client_user, world.other_pm, world.other_am, world.admin):
        assert (await client.get(endpoint, headers=who(user))).status_code == 403, user.global_role
    file = f"{API}/offers/{replaced.json()['offer']['id']}/versions/2/file"
    assert (await client.get(file, headers=who(world.am))).status_code == 200
    for user in (world.dev, world.client_user, world.other_pm, world.other_am, world.admin):
        assert (await client.get(file, headers=who(user))).status_code == 403, user.global_role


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
    ok = await client.patch(
        url(world), headers=who(world.manager), json={"version": 1, "size_tier": "XXL"}
    )
    assert ok.status_code == 200, ok.text
    assert PreProject.__tablename__ == "pre_projects"


async def test_a_project_code_the_project_refuses_is_a_422_and_leaves_nothing_behind(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await accept(client, world)
    as_pm = who(world.pm)
    preview = (await client.get(url(world, "/create-project"), headers=as_pm)).json()
    before = len((await session.scalars(select(Project))).all())

    refused = await client.post(
        url(world, "/create-project"), headers=as_pm, json={**preview, "code": "my project!"}
    )

    assert refused.status_code == 422, refused.text
    assert len((await session.scalars(select(Project))).all()) == before
    record = (await client.get(url(world), headers=as_pm)).json()
    assert record["project_id"] is None


async def test_an_existing_client_of_the_same_name_is_reused_not_duplicated(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    """The database allows one client per name (unique on lower(name)), so the match is exact."""
    existing = Organisation(name="ACME gmbh", type="client")
    session.add(existing)
    await session.flush()
    existing_id = existing.id
    await accept(client, world)
    as_pm = who(world.pm)
    preview = (await client.get(url(world, "/create-project"), headers=as_pm)).json()

    created = await client.post(
        url(world, "/create-project"), headers=as_pm, json={**preview, "code": "ACME-9"}
    )

    assert created.status_code == 201, created.text
    project = await session.get(Project, created.json()["project_id"])
    assert project is not None and project.client_organisation_id == existing_id
    names = (await session.scalars(select(Organisation.name))).all()
    assert [n.lower() for n in names].count("acme gmbh") == 1
