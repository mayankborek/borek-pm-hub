"""The Project Offer: locked on save, sent to the PM, accepted (which creates the project); and
what is locked on the project: its details, and the phases and milestones of the offer."""

# ruff: noqa: F811

import asyncio
import json
import uuid
from datetime import date
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.access_policy.models import RolePermissionSetting
from app.audit.models import AuditEvent
from app.change_requests.models import ChangeRequest
from app.common.enums import GlobalRole
from app.core.config import get_settings
from app.core.errors import AppError
from app.milestones.models import Milestone, ProjectPhase
from app.notifications.models import Notification
from app.organisations.models import Organisation, OrganisationAccountManager
from app.preprojects import extract, service
from app.preprojects.models import PreProject, ProjectOffer, ProjectOfferVersion
from app.projects.models import Project, ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_user
from tests.test_pre_projects import (  # noqa: F401
    API,
    World,
    _docx,
    _pdf,
    client,
    url,
    who,
    world,
)

WARNING = "Changes to scope or dates go through a change request."


def plan(*team: User, code: str = "acme-erp") -> dict[str, Any]:
    return {
        "project_name": "Acme ERP",
        "project_code": code,
        "team": [str(u.id) for u in team],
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


async def put(
    client: httpx.AsyncClient,
    w: World,
    user: User,
    form: dict[str, Any],
    version: int | None = None,
) -> httpx.Response:
    return await client.put(
        url(w, "/offer"), headers=who(user), json={"form": form, "version": version}
    )


async def upload(
    client: httpx.AsyncClient, w: World, user: User, name: str, data: bytes, form: dict[str, Any]
) -> httpx.Response:
    return await client.post(
        url(w, "/offer/upload"),
        headers=who(user),
        files={"file": (name, data, "application/octet-stream")},
        data={"form": json.dumps(form)},
    )


async def step(
    client: httpx.AsyncClient, w: World, user: User, action: str, version: int, **extra: Any
) -> httpx.Response:
    return await client.post(
        url(w, f"/offer/{action}"), headers=who(user), json={"version": version, **extra}
    )


async def state(client: httpx.AsyncClient, w: World, user: User) -> dict[str, Any]:
    response = await client.get(url(w, "/offer"), headers=who(user))
    assert response.status_code == 200, response.text
    return response.json()


async def sent(client: httpx.AsyncClient, w: World, form: dict[str, Any] | None = None) -> int:
    """An offer that waits for the PM; returns its version."""
    saved = await put(client, w, w.am, form or plan(w.dev))
    assert saved.status_code == 200, saved.text
    out = await step(client, w, w.am, "send", saved.json()["offer"]["version"])
    assert out.status_code == 200, out.text
    return int(out.json()["offer"]["version"])


async def accepted(client: httpx.AsyncClient, w: World) -> dict[str, Any]:
    out = await step(client, w, w.pm, "accept", await sent(client, w))
    assert out.status_code == 201, out.text
    return out.json()


# --- who adds an offer, and what it must hold ---------------------------------------------------


async def test_the_account_manager_and_the_manager_add_offers_nobody_else(
    client: httpx.AsyncClient, world: World
) -> None:
    empty = await state(client, world, world.am)
    assert (empty["offer"], empty["can_add"], empty["missing"]) == (None, True, True)
    assert (await state(client, world, world.pm))["can_add"] is False
    for user in (
        world.pm,
        world.other_pm,
        world.admin,
        world.dev,
        world.client_user,
    ):
        assert (await put(client, world, user, plan(world.dev))).status_code == 403
        denied = await upload(client, world, user, "o.pdf", _pdf(["x"]), plan(world.dev))
        assert denied.status_code == 403
    saved = await put(client, world, world.manager, plan(world.dev))
    assert saved.status_code == 200, saved.text
    offer = saved.json()["offer"]
    assert offer["status"] == "locked"
    assert offer["form"]["project_code"] == "ACME-ERP"
    assert offer["form"]["client"] == "Acme GmbH"  # always the Pre-Project's
    assert [p["id"] for p in offer["team"]] == [str(world.dev.id)]
    pdf = await client.get(f"{API}/offers/{offer['id']}/versions/1/pdf", headers=who(world.am))
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


async def test_the_administrator_can_switch_adding_offers_off(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    session.add(
        RolePermissionSetting(
            role="account_manager", permission="add_project_offers", enabled=False
        )
    )
    await session.flush()
    assert (await state(client, world, world.am))["can_add"] is False
    assert (await put(client, world, world.am, plan(world.dev))).status_code == 403


@pytest.mark.parametrize(
    "gap",
    [
        {"project_name": " "},
        {"project_code": "no spaces!"},
        {"team": []},
        {"phases": [], "milestones": plan()["milestones"][:0]},
        {"milestones": []},
    ],
)
async def test_an_offer_with_a_gap_is_refused(
    client: httpx.AsyncClient, session: AsyncSession, world: World, gap: dict[str, Any]
) -> None:
    refused = await put(client, world, world.am, plan(world.dev) | gap)
    assert refused.status_code == 422, refused.text
    in_file = await upload(client, world, world.am, "o.pdf", _pdf(["x"]), plan(world.dev) | gap)
    assert in_file.status_code == 422, in_file.text
    assert (await session.scalars(select(ProjectOffer))).all() == []


async def test_code_and_team_must_be_usable(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    am, manager = who(world.am), who(world.manager)
    client_user, dev = world.client_user, world.dev
    form, wrong_team = plan(dev), plan(client_user)
    await make_project(session, world.pm.id, code="ACME-ERP")
    await session.commit()
    taken = await client.put(url(world, "/offer"), headers=am, json={"form": form})
    assert (taken.status_code, taken.json()["error"]["code"]) == (409, "DUPLICATE_CODE")
    await session.rollback()  # as the app does at the end of a request; tests share one session
    team = await client.put(
        url(world, "/offer"), headers=am, json={"form": wrong_team | {"project_code": "FREE"}}
    )
    assert team.status_code == 422
    await session.rollback()
    # A code another waiting offer holds is taken as well.
    other = await client.post(f"{API}/pre-projects", headers=manager, json={"client_name": "Two"})
    first = await client.put(
        f"{API}/pre-projects/{other.json()['id']}/offer",
        headers=manager,
        json={"form": form | {"project_code": "HELD"}},
    )
    assert first.status_code == 200, first.text
    held = await client.put(
        url(world, "/offer"), headers=am, json={"form": form | {"project_code": "held"}}
    )
    assert held.status_code == 409


async def test_a_file_is_read_first_then_saved_with_the_completed_form(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    data = _docx(
        ["Project offer Acme", "Phase 1: Discovery 01.03.2027 - 31.03.2027"],
        rows=[
            ["Phase 2", "Build", "01.04.2027", "30.06.2027"],
            ["Milestone", "Go-live", "28.06.2027", "Deliverable: Live system"],
        ],
    )

    async def read(name: str, content: bytes) -> httpx.Response:
        return await client.post(
            url(world, "/offer/read-file"),
            headers=who(world.am),
            files={"file": (name, content, "application/octet-stream")},
        )

    found = (await read("offer.docx", data)).json()
    assert [p["name"] for p in found["phases"]] == ["Discovery", "Build"]
    assert [(m["title"], m["phase"], m["deliverable"]) for m in found["milestones"]] == [
        ("Go-live", "Build", "Live system")
    ]
    assert (await session.scalars(select(ProjectOffer))).all() == []  # nothing saved yet
    assert (await read("letter.pdf", _pdf(["Dear Sir or Madam"]))).json() == {
        "phases": [],
        "milestones": [],
    }
    assert (await read("offer.xlsx", b"PK")).status_code == 415
    bad = await upload(client, world, world.am, "offer.exe", b"MZ", plan(world.dev))
    assert bad.status_code == 415

    saved = await upload(client, world, world.am, "offer.docx", data, plan(world.dev) | found)
    assert saved.status_code == 201, saved.text
    offer = saved.json()["offer"]
    newest = offer["versions"][0]
    assert (newest["source"], newest["file_name"]) == ("uploaded", "offer.docx")
    assert (newest["created_by"]["id"], offer["status"]) == (str(world.am.id), "locked")
    file = await client.get(
        f"{API}/offers/{offer['id']}/versions/1/file", headers=who(world.manager)
    )
    assert file.content == data


# --- locked -------------------------------------------------------------------------------------


async def test_no_role_changes_or_replaces_a_saved_offer_at_any_stage(
    client: httpx.AsyncClient, world: World
) -> None:
    async def refused_for_all() -> None:
        for user in (world.manager, world.am, world.other_am):
            again = await put(client, world, user, plan(world.dev, code="OTHER"))
            assert (again.status_code, again.json()["error"]["code"]) == (409, "OFFER_LOCKED")
            assert WARNING in again.json()["error"]["message"]
            replaced = await upload(
                client, world, user, "o.pdf", _pdf(["x"]), plan(world.dev, code="OTHER")
            )
            assert replaced.status_code == 409
        assert (await put(client, world, world.pm, plan(world.dev))).status_code == 403

    saved = (await put(client, world, world.am, plan(world.dev))).json()
    assert saved["can_add"] is False
    await refused_for_all()
    out = await step(client, world, world.am, "send", saved["offer"]["version"])
    await refused_for_all()
    done = await step(client, world, world.pm, "accept", out.json()["offer"]["version"])
    assert done.status_code == 201, done.text
    await refused_for_all()
    assert len((await state(client, world, world.am))["offer"]["versions"]) == 1


# --- the Account Manager and the Manager have the same rights (CR 1) -----------------------------


async def test_every_account_manager_handles_every_offer_like_the_manager(
    client: httpx.AsyncClient, world: World
) -> None:
    """`other_am` is not the Account Manager of the record."""

    async def same_for_both() -> dict[str, Any]:
        seen = await state(client, world, world.manager)
        assert await state(client, world, world.other_am) == seen
        return seen

    assert (await same_for_both())["can_add"] is True
    read = await client.post(
        url(world, "/offer/read-file"),
        headers=who(world.other_am),
        files={"file": ("o.pdf", _pdf(["x"]), "application/pdf")},
    )
    assert read.status_code == 200, read.text
    saved = await upload(client, world, world.other_am, "o.pdf", _pdf(["x"]), plan(world.dev))
    assert saved.status_code == 201, saved.text
    offer = (await same_for_both())["offer"]
    assert (offer["can_send"], offer["can_accept"]) == (True, False)
    out = await step(client, world, world.other_am, "send", offer["version"])
    assert out.status_code == 200, out.text
    offer = (await same_for_both())["offer"]
    assert (offer["status"], offer["can_send"], offer["can_accept"]) == ("sent", False, False)
    again = await step(client, world, world.other_am, "send", offer["version"])
    assert (again.status_code, again.json()["error"]["code"]) == (409, "OFFER_STATUS")


async def test_seeing_every_offer_opens_no_project_and_no_documents(
    client: httpx.AsyncClient, world: World
) -> None:
    stored = await client.post(
        url(world, "/documents"),
        headers=who(world.manager),
        files={"file": ("brief.pdf", b"%PDF-brief", "application/pdf")},
    )
    assert stored.status_code == 201, stored.text
    project = (await accepted(client, world))["project_id"]
    offer = (await state(client, world, world.other_am))["offer"]
    assert (offer["status"], offer["project_id"]) == ("accepted", project)
    pdf = f"{API}/offers/{offer['id']}/versions/1/pdf"
    assert (await client.get(pdf, headers=who(world.other_am))).status_code == 200
    for closed in (
        f"{API}/projects/{project}/offer",
        url(world, "/documents"),
        url(world, f"/documents/{stored.json()['id']}/file"),
    ):
        assert (await client.get(closed, headers=who(world.other_am))).status_code == 403, closed
        assert (await client.get(closed, headers=who(world.am))).status_code in (200, 404), closed
    for closed in (f"{API}/projects/{project}", f"{API}/projects/{project}/milestones"):
        assert (await client.get(closed, headers=who(world.other_am))).status_code in (403, 404)
    listed = await client.get(f"{API}/projects", headers=who(world.other_am))
    assert project not in listed.text


async def test_only_the_assigned_pm_reaches_a_sent_offer(
    client: httpx.AsyncClient, world: World
) -> None:
    version = await sent(client, world)
    offer = (await state(client, world, world.am))["offer"]
    pdf = f"{API}/offers/{offer['id']}/versions/1/pdf"

    async def reach(user: User) -> set[int]:
        calls = [await client.get(u, headers=who(user)) for u in (url(world, "/offer"), pdf)]
        return {c.status_code for c in calls}

    assert (await reach(world.pm), await reach(world.other_pm)) == ({200}, {403})
    for tail in ("read-file", "upload"):
        response = await client.post(
            url(world, f"/offer/{tail}"),
            headers=who(world.pm),
            files={"file": ("o.pdf", _pdf(["x"]), "application/pdf")},
            data={"form": json.dumps(plan(world.dev))},
        )
        assert response.status_code == 403, tail
    # It stays with the PM it was sent to: the record can not be given to another one meanwhile.
    record = (await client.get(url(world), headers=who(world.manager))).json()
    moved = await client.patch(
        url(world),
        headers=who(world.manager),
        json={"version": record["version"], "project_manager_id": str(world.other_pm.id)},
    )
    assert (moved.status_code, moved.json()["error"]["code"]) == (409, "OFFER_SENT")
    assert (await reach(world.pm), await reach(world.other_pm)) == ({200}, {403})
    assert (await step(client, world, world.other_pm, "accept", version)).status_code == 403
    done = await step(client, world, world.pm, "accept", version)
    assert done.status_code == 201, done.text


# --- sending ------------------------------------------------------------------------------------


async def test_the_pm_sees_the_offer_only_after_it_was_sent(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    offer = (await put(client, world, world.am, plan(world.dev))).json()["offer"]
    pdf = f"{API}/offers/{offer['id']}/versions/1/pdf"

    async def listed(user: User) -> tuple[str | None, bool]:
        items = (await client.get(f"{API}/pre-projects", headers=who(user))).json()["items"]
        return items[0]["offer_status"], items[0]["offer_missing"]

    before = await state(client, world, world.pm)
    assert (before["offer"], before["not_sent"], before["missing"]) == (None, True, False)
    assert await listed(world.pm) == (None, False)
    assert await listed(world.am) == ("locked", False)
    assert (await client.get(pdf, headers=who(world.pm))).status_code == 403
    early = await step(client, world, world.pm, "accept", offer["version"])
    assert (early.status_code, early.json()["error"]["code"]) == (409, "OFFER_NOT_SENT")
    assert (await step(client, world, world.pm, "send", offer["version"])).status_code == 403

    assert (await step(client, world, world.am, "send", 99)).status_code == 409
    out = await step(client, world, world.am, "send", offer["version"])
    assert out.status_code == 200, out.text
    after = await state(client, world, world.pm)
    assert (after["offer"]["status"], after["offer"]["can_accept"]) == ("sent", True)
    assert (await client.get(pdf, headers=who(world.pm))).status_code == 200
    told = (
        await session.scalars(select(Notification).where(Notification.type == "offer.sent"))
    ).all()
    assert [n.recipient_id for n in told] == [world.pm.id]


async def test_an_offer_without_a_project_manager_cannot_be_sent(
    client: httpx.AsyncClient, world: World
) -> None:
    offer = (await put(client, world, world.am, plan(world.dev))).json()["offer"]
    as_manager = who(world.manager)
    await client.patch(
        url(world), headers=as_manager, json={"version": 1, "project_manager_id": None}
    )
    nobody = await step(client, world, world.am, "send", offer["version"])
    assert (nobody.status_code, nobody.json()["error"]["code"]) == (409, "NO_PROJECT_MANAGER")
    await client.patch(
        url(world),
        headers=as_manager,
        json={"version": 2, "project_manager_id": str(world.other_pm.id)},
    )
    assert (await step(client, world, world.am, "send", offer["version"])).status_code == 200


# --- accepting ----------------------------------------------------------------------------------


async def test_accepting_creates_the_project_with_exactly_the_offer(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    second = await make_user(session, GlobalRole.DEVELOPER)
    version = await sent(client, world, plan(world.dev, second))
    for user in (world.manager, world.am, world.other_am, world.other_pm, world.admin):
        assert (await step(client, world, user, "accept", version)).status_code == 403

    created = await step(client, world, world.pm, "accept", version)

    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["code"], body["phases"], body["milestones"], body["team"]) == ("ACME-ERP", 2, 2, 2)
    project = await session.get(Project, uuid.UUID(body["project_id"]))
    assert project is not None
    assert (project.name, project.project_type) == ("Acme ERP", "external")
    assert (str(project.start_date), str(project.target_end_date)) == ("2027-03-01", "2027-06-30")
    phases = (
        await session.scalars(select(ProjectPhase).where(ProjectPhase.project_id == project.id))
    ).all()
    names = {p.id: p.name for p in phases}
    assert sorted(names.values()) == ["Build", "Discovery"]
    found = (
        await session.scalars(select(Milestone).where(Milestone.project_id == project.id))
    ).all()
    assert {(m.name, names[m.phase_id], str(m.due_date), m.deliverable) for m in found} == {
        ("Kick-off done", "Discovery", "2027-03-05", "Minutes"),
        ("Go-live", "Build", "2027-06-28", None),
    }
    members = await session.execute(
        select(ProjectMember.user_id, ProjectMember.project_role).where(
            ProjectMember.project_id == project.id
        )
    )
    assert {tuple(m) for m in members.all()} == {
        (world.pm.id, "project_lead"),
        (world.dev.id, "developer"),
        (second.id, "developer"),
    }
    organisation = await session.get(Organisation, project.client_organisation_id)
    assert organisation is not None and organisation.name == "Acme GmbH"
    # The Account Manager can open the project of the client that was made with it.
    opened = await client.get(f"{API}/projects/{project.id}", headers=who(world.am))
    assert opened.status_code == 200

    record = (await client.get(url(world), headers=who(world.pm))).json()
    assert (record["project_id"], record["offer_status"]) == (str(project.id), "accepted")
    on_project = await client.get(f"{API}/projects/{project.id}/offer", headers=who(world.pm))
    assert on_project.json()["offer"]["status"] == "accepted"

    notes = (await session.scalars(select(Notification))).all()
    assert {n.recipient_id for n in notes if n.type == "offer.accepted"} == {
        world.am.id,
        world.manager.id,
    }
    assert {n.recipient_id for n in notes if n.type == "project.member_added"} == {
        world.dev.id,
        second.id,
    }
    actions = {(e.action, e.actor_id) for e in (await session.scalars(select(AuditEvent))).all()}
    assert ("offer.project_created", world.pm.id) in actions


async def test_accepting_twice_creates_one_project(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    version = await sent(client, world)
    assert (await step(client, world, world.pm, "accept", version)).status_code == 201
    for v in (version, version + 1):
        again = await step(client, world, world.pm, "accept", v)
        assert (again.status_code, again.json()["error"]["code"]) == (409, "ALREADY_CREATED")
    assert len((await session.scalars(select(Project))).all()) == 1


async def test_two_clicks_at_the_same_moment_create_one_project(
    client: httpx.AsyncClient, session: AsyncSession, world: World, test_db_url: str
) -> None:
    version = await sent(client, world)
    await session.commit()
    pm_id, record_id = world.pm.id, uuid.UUID(world.record["id"])
    engine = create_async_engine(test_db_url, poolclass=NullPool)
    make = async_sessionmaker(engine, expire_on_commit=False)

    async def click() -> str:
        async with make() as own:
            pm = await own.get(User, pm_id)
            assert pm is not None
            try:
                return (
                    await service.accept_offer(own, pm, record_id, version, get_settings())
                ).code
            except AppError as error:
                return error.code

    results = await asyncio.gather(click(), click(), click())
    await engine.dispose()
    assert sorted(results) == ["ACME-ERP", "ALREADY_CREATED", "ALREADY_CREATED"]
    assert len((await session.scalars(select(Project.id))).all()) == 1


@pytest.mark.parametrize("problem", ["code", "team"])
async def test_a_failed_acceptance_leaves_nothing_behind(
    client: httpx.AsyncClient, session: AsyncSession, world: World, problem: str
) -> None:
    version = await sent(client, world)
    as_pm = who(world.pm)
    if problem == "code":
        await make_project(session, world.pm.id, code="ACME-ERP")
    else:
        world.dev.is_active = False
    await session.commit()

    async def counts() -> list[int]:
        return [
            len((await session.scalars(select(m.id))).all())
            for m in (Project, ProjectPhase, Milestone, ProjectMember, Organisation, Notification)
        ]

    before = await counts()
    failed = await client.post(
        url(world, "/offer/accept"), headers=as_pm, json={"version": version}
    )
    reason = "DUPLICATE_CODE" if problem == "code" else "OFFER_OUTDATED"
    assert (failed.status_code, failed.json()["error"]["code"]) == (409, reason)
    assert await counts() == before
    offer = (await client.get(url(world, "/offer"), headers=as_pm)).json()["offer"]
    assert (offer["status"], offer["project_id"], offer["can_accept"]) == ("sent", None, False)
    why = "project_code" if problem == "code" else "team"
    assert [i["field"] for i in offer["accept_issues"]] == [why]


async def test_an_existing_client_is_reused_and_its_account_managers_stay(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    existing = Organisation(name="ACME gmbh", type="client")
    session.add(existing)
    await session.commit()
    existing_id = existing.id

    project = await session.get(Project, uuid.UUID((await accepted(client, world))["project_id"]))

    assert project is not None and project.client_organisation_id == existing_id
    # Joining the offer never opens the client's other projects to someone new ...
    assert (await session.scalars(select(OrganisationAccountManager))).all() == []
    # ... but the Account Manager still reads the offer they wrote.
    offer = (await state(client, world, world.am))["offer"]
    pdf = await client.get(f"{API}/offers/{offer['id']}/versions/1/pdf", headers=who(world.am))
    assert pdf.status_code == 200


# --- what the offer locks on the project --------------------------------------------------------


async def test_the_project_details_are_locked_status_and_people_are_not(
    client: httpx.AsyncClient, world: World
) -> None:
    path = f"{API}/projects/{(await accepted(client, world))['project_id']}"
    as_pm = who(world.pm)
    project = (await client.get(path, headers=as_pm)).json()
    assert project["made_from_offer"] is True
    for change in (
        {"name": "Other"},
        {"description": "Other"},
        {"start_date": "2027-02-01"},
        {"target_end_date": "2027-12-31"},
        {"type": "internal", "client_organisation_id": None},
        {"client_organisation_id": str(uuid.uuid4())},
        {"status": "active", "name": "Smuggled"},
    ):
        for user in (world.pm, world.manager):
            refused = await client.patch(
                path, headers=who(user), json={"version": project["version"], **change}
            )
            assert refused.status_code == 409, change
            assert refused.json()["error"]["code"] == "PROJECT_DETAILS_LOCKED"
    status = await client.patch(
        path, headers=as_pm, json={"version": project["version"], "status": "active"}
    )
    assert status.status_code == 200, status.text
    added = await client.post(
        f"{path}/members", headers=as_pm, json={"user_id": str(world.other_pm.id)}
    )
    assert added.status_code == 201, added.text


async def test_the_details_of_every_other_project_are_locked_too(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    project = await make_project(session, world.pm.id, code="OWN")
    await session.commit()
    path = f"{API}/projects/{project.id}"
    as_pm = who(world.pm)
    before = (await client.get(path, headers=as_pm)).json()
    assert before["made_from_offer"] is False
    refused = await client.patch(
        path, headers=as_pm, json={"version": before["version"], "name": "New name"}
    )
    assert refused.json()["error"]["code"] == "PROJECT_DETAILS_LOCKED"
    # Its roadmap did not come from an offer, so the PM plans it freely.
    phase = await client.post(
        f"{path}/phases",
        headers=as_pm,
        json={"name": "Build", "start_date": "2027-01-01", "end_date": "2027-02-01"},
    )
    assert phase.status_code == 201, phase.text


async def test_a_code_in_an_offer_is_reserved(client: httpx.AsyncClient, world: World) -> None:
    await sent(client, world)
    taken = await client.post(
        f"{API}/projects",
        headers=who(world.pm),
        json={"code": "ACME-ERP", "name": "Other", "type": "internal"},
    )
    assert (taken.status_code, taken.json()["error"]["code"]) == (409, "DUPLICATE_CODE")


async def approve(
    client: httpx.AsyncClient,
    session: AsyncSession,
    world: World,
    project_id: uuid.UUID,
    **extra: Any,
) -> dict[str, Any]:
    """External projects use the merged workflow: AM assessment, then client approval."""
    project = await session.get(Project, project_id)
    assert project is not None
    world.client_user.organisation_id = project.client_organisation_id
    impact_days = 0
    if extra.get("milestone_id"):
        milestone = await session.get(Milestone, uuid.UUID(extra["milestone_id"]))
        assert milestone is not None
        milestone.client_visible = True
        if extra.get("requested_date"):
            impact_days = (date.fromisoformat(extra["requested_date"]) - milestone.due_date).days
    await session.commit()
    base = f"{API}/projects/{project_id}/change-requests"
    raised = await client.post(
        base,
        headers=who(world.pm),
        json={"title": "Change", "description": "More training.", "reason": "Training"},
    )
    assert raised.status_code == 201, raised.text
    request = raised.json()
    started = await client.post(
        f"{base}/{request['id']}/start-review",
        headers=who(world.am),
        json={"version": request["version"]},
    )
    assert started.status_code == 200, started.text
    assessed = await client.patch(
        f"{base}/{request['id']}",
        headers=who(world.am),
        json={
            "version": started.json()["version"],
            "impact_schedule_value": impact_days,
            "impact_schedule_unit": "days",
            "impact_effort_value": 0,
            "impact_effort_unit": "days",
            "impact_scope": "More training.",
            **extra,
        },
    )
    assert assessed.status_code == 200, assessed.text
    sent = await client.post(
        f"{base}/{request['id']}/send-to-client",
        headers=who(world.am),
        json={"version": assessed.json()["version"]},
    )
    assert sent.status_code == 200, sent.text
    decided = await client.post(
        f"{API}/client/projects/{project_id}/change-requests/{request['id']}/decision",
        headers=who(world.client_user),
        json={"version": sent.json()["version"], "decision": "approved"},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"
    # The scope-edit endpoints use the team's detail shape.
    detail = await client.get(f"{base}/{request['id']}", headers=who(world.pm))
    assert detail.status_code == 200, detail.text
    return detail.json()


async def test_phases_and_milestones_of_the_offer_change_only_with_an_approved_request(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    project_id = uuid.UUID((await accepted(client, world))["project_id"])
    base = f"{API}/projects/{project_id}"
    as_pm = who(world.pm)
    roadmap = (await client.get(f"{base}/roadmap", headers=as_pm)).json()
    build = roadmap["phases"][1]
    go_live = build["milestones"][0]
    phase, milestone = f"{base}/phases/{build['id']}", f"{base}/milestones/{go_live['id']}"
    new_phase = {"name": "Care", "start_date": "2027-07-01", "end_date": "2027-07-31"}
    new_milestone = {"name": "Handover", "due_date": "2027-07-30"}
    open_request = await client.post(
        f"{base}/change-requests",
        headers=as_pm,
        json={"title": "Open", "description": "x", "reason": "x"},
    )

    async def send(
        method: str, path: str, body: dict[str, Any] | None, request: str | None, user: User
    ) -> httpx.Response:
        if body is None:
            params = {"change_request_id": request} if request else {}
            return await client.request(method, path, headers=who(user), params=params)
        extra = {"change_request_id": request} if request else {}
        return await client.request(method, path, headers=who(user), json=body | extra)

    async def fresh(path: str) -> int:
        return int((await client.get(path, headers=as_pm)).json()["version"])

    changes: list[tuple[str, str, dict[str, Any] | None]] = [
        ("POST", f"{base}/phases", new_phase),
        ("PATCH", phase, {"end_date": "2027-07-15"}),
        ("PATCH", phase, {"name": "Other"}),
        ("POST", f"{base}/milestones", new_milestone),
        ("PATCH", milestone, {"due_date": "2027-07-10"}),
        ("PATCH", milestone, {"name": "Other"}),
        ("PATCH", milestone, {"deliverable": "Other"}),
        ("PATCH", milestone, {"phase_id": None}),
        ("DELETE", milestone, None),
        ("DELETE", phase, None),
    ]

    async def versioned(method: str, path: str, body: dict[str, Any] | None) -> Any:
        return {"version": await fresh(path), **(body or {})} if method == "PATCH" else body

    for method, path, body in changes:
        for user in (world.pm, world.manager):
            refused = await send(method, path, await versioned(method, path, body), None, user)
            assert (refused.status_code, refused.json()["error"]["code"]) == (409, "SCOPE_LOCKED")
            assert WARNING in refused.json()["error"]["message"]
        early = await send(
            method,
            path,
            await versioned(method, path, body),
            open_request.json()["id"],
            world.pm,
        )
        assert early.status_code == 422, early.text

    # The PM's daily work is not locked, and sending the unchanged values along is no change.
    daily = await client.patch(
        milestone,
        headers=as_pm,
        json={
            "version": await fresh(milestone),
            "name": "Go-live",
            "owner_id": str(world.dev.id),
            "at_risk": True,
            "client_visible": True,
        },
    )
    assert daily.status_code == 200, daily.text

    request = await approve(client, session, world, project_id)
    for method, path, body in changes:
        allowed = await send(
            method, path, await versioned(method, path, body), request["id"], world.pm
        )
        assert allowed.status_code in (200, 201, 204), allowed.text
        if body == {"due_date": "2027-07-10"}:
            assert allowed.json()["original_due_date"] == "2027-06-28"
    project = (await client.get(base, headers=as_pm)).json()
    assert project["target_end_date"] == "2027-07-30"  # the new milestone's date
    logged = (
        await session.scalars(select(AuditEvent).where(AuditEvent.project_id == project_id))
    ).all()
    named = [e.action for e in logged if (e.after or {}).get("change_request") == request["code"]]
    assert len(named) == len(changes)


@pytest.mark.parametrize(
    ("asked", "end"), [("2027-08-15", "2027-08-15"), ("2027-06-10", "2027-06-30")]
)
async def test_an_approved_change_request_moves_the_locked_end_date_only_later(
    client: httpx.AsyncClient, session: AsyncSession, world: World, asked: str, end: str
) -> None:
    project_id = uuid.UUID((await accepted(client, world))["project_id"])
    go_live = await session.scalar(
        select(Milestone).where(Milestone.project_id == project_id, Milestone.name == "Go-live")
    )
    assert go_live is not None
    await approve(
        client, session, world, project_id, milestone_id=str(go_live.id), requested_date=asked
    )
    as_pm = who(world.pm)
    project = (await client.get(f"{API}/projects/{project_id}", headers=as_pm)).json()
    assert project["target_end_date"] == end
    assert (await session.scalar(select(ChangeRequest.status))) == "approved"


# --- the offer of a project that exists already -------------------------------------------------


async def test_a_file_on_a_delivery_project_is_locked_at_once(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    organisation = Organisation(name="Initech", type="client")
    session.add(organisation)
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=organisation.id, user_id=world.am.id))
    project = await make_project(session, world.pm.id, code="DEL")
    internal = await make_project(session, world.pm.id, code="INT")
    project.client_organisation_id = organisation.id
    project.project_type = "external"
    await session.commit()
    await session.refresh(project)
    endpoint = f"{API}/projects/{project.id}/offer"

    form = {k: plan()[k] for k in ("summary", "scope", "phases", "milestones")}
    document = _docx(
        ["Phase 1: Discovery 01.03.2027 - 31.03.2027"],
        rows=[["Milestone", "Go-live", "28.06.2027", "Deliverable: Live system"]],
    )

    async def send(user: User, body: dict[str, Any] = form) -> httpx.Response:
        return await client.post(
            f"{endpoint}/upload",
            headers=who(user),
            files={"file": ("offer.docx", document, "application/octet-stream")},
            data={"form": json.dumps(body)},
        )

    async def create(user: User) -> httpx.Response:
        return await client.put(endpoint, headers=who(user), json={"form": form})

    async def read(user: User) -> httpx.Response:
        return await client.post(
            f"{endpoint}/read-file",
            headers=who(user),
            files={"file": ("offer.docx", document, "application/octet-stream")},
        )

    empty = (await client.get(endpoint, headers=who(world.am))).json()
    assert (empty["offer"], empty["can_add"], empty["missing"]) == (None, True, True)
    inside = await client.get(f"{API}/projects/{internal.id}/offer", headers=who(world.manager))
    assert inside.json()["missing"] is False  # only client projects need an offer
    for user in (world.pm, world.other_am, world.dev, world.client_user, world.admin):
        for call in (send, create, read):
            assert (await call(user)).status_code == 403, user.global_role
    found = (await read(world.am)).json()
    assert found["phases"] and found["milestones"]  # shown in the form, to complete
    for gap in ({"phases": []}, {"milestones": []}):
        assert (await send(world.am, form | gap)).status_code == 422
    assert (await client.get(endpoint, headers=who(world.am))).json()["missing"] is True
    first = await send(world.am)
    assert first.status_code == 201, first.text
    for user in (world.am, world.manager):
        assert (await send(user)).status_code == 409
        assert (await create(user)).status_code == 409
    seen = (await client.get(endpoint, headers=who(world.pm))).json()
    assert (seen["offer"]["status"], seen["can_add"]) == ("locked", False)
    saved = seen["offer"]["form"]
    assert (saved["client"], saved["project_code"]) == ("Initech", "DEL")
    # What was typed, and the fields only a file read by AI fills.
    assert saved["phases"] == [p | {"description": None, "page": None} for p in form["phases"]]
    assert saved["milestones"] == [m | {"page": None} for m in form["milestones"]]
    details = (await client.get(f"{API}/projects/{project.id}", headers=who(world.pm))).json()
    assert details["made_from_offer"] is False  # the project was not made from this file


async def test_an_offer_can_be_created_for_an_existing_project(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    project = await make_project(session, world.pm.id, code="DEL")
    await session.commit()
    endpoint = f"{API}/projects/{project.id}/offer"
    form = {k: plan()[k] for k in ("phases", "milestones")}
    saved = await client.put(endpoint, headers=who(world.manager), json={"form": form})
    assert saved.status_code == 200, saved.text
    offer = saved.json()["offer"]
    assert (offer["status"], offer["form"]["project_code"]) == ("locked", "DEL")
    pdf = await client.get(f"{API}/offers/{offer['id']}/versions/1/pdf", headers=who(world.pm))
    assert "offer-del-v1.pdf" in pdf.headers["content-disposition"]
    assert (await session.scalars(select(ProjectPhase))).all() == []  # the plan stays as it is


async def test_an_offer_from_before_the_lock_is_completed_once(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    """What migration 0049 leaves: `incomplete`, and a form without the new fields."""
    record = await session.get(PreProject, uuid.UUID(world.record["id"]))
    assert record is not None
    old = ProjectOffer(
        pre_project_id=record.id, status="incomplete", current_version=1, created_by=world.pm.id
    )
    session.add(old)
    await session.flush()
    form = {k: v for k, v in plan().items() if k not in ("project_name", "project_code", "team")}
    session.add(
        ProjectOfferVersion(
            offer_id=old.id,
            number=1,
            source="created",
            form={"client": "Acme GmbH", **form},
            created_by=world.pm.id,
        )
    )
    await session.commit()
    # Never sent, so the PM does not see it.
    hidden = await state(client, world, world.pm)
    assert (hidden["offer"], hidden["not_sent"]) == (None, True)
    unsent = f"{API}/offers/{old.id}/versions/1/pdf"
    assert (await client.get(unsent, headers=who(world.pm))).status_code == 403
    seen = await state(client, world, world.am)
    assert seen["can_add"] is True
    assert seen["offer"]["form"]["project_code"] is None
    pdf = await client.get(f"{API}/offers/{old.id}/versions/1/pdf", headers=who(world.am))
    assert pdf.status_code == 200
    renewed = await put(client, world, world.am, plan(world.dev), seen["offer"]["version"])
    assert renewed.status_code == 200, renewed.text
    offer = renewed.json()["offer"]
    assert (offer["status"], [v["number"] for v in offer["versions"]]) == ("locked", [2, 1])
    again = await put(client, world, world.am, plan(world.dev), offer["version"])
    assert (again.status_code, again.json()["error"]["code"]) == (409, "OFFER_LOCKED")


def test_dates_with_month_names_are_read_in_english_and_german() -> None:
    found = extract.parse(
        [
            "Phase 1: Setup, 1 Mar 2027 to 12 March 2027",
            "Phase 2: Umsetzung, 15. März 2027 bis 16. Dezember 2027",
            "Milestone: Knowledge base connected, 12 Mar 2027",
            "Meilenstein: Übergabe am 16. Dez. 2027",
        ]
    )
    assert found is not None
    assert [(p.name, str(p.start_date), str(p.end_date)) for p in found.phases] == [
        ("Setup", "2027-03-01", "2027-03-12"),
        ("Umsetzung", "2027-03-15", "2027-12-16"),
    ]
    assert [(m.title, str(m.due_date), m.phase) for m in found.milestones] == [
        ("Knowledge base connected", "2027-03-12", "Setup"),
        ("Übergabe", "2027-12-16", "Umsetzung"),
    ]
