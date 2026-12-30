"""Accepting an offer read by AI (CR 1): the delivery project is created from the edited offer.
Offers written with the form are in test_locked_offers.py. The extraction service is mocked:
nothing here reaches OpenAI."""

# ruff: noqa: F811

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, update

from app.audit.models import AuditEvent
from app.common.enums import GlobalRole
from app.core import storage
from app.core.errors import AppError
from app.milestones.models import Milestone, ProjectPhase
from app.notifications.models import Notification
from app.organisations.models import Organisation, OrganisationAccountManager
from app.preprojects import offer_editing
from app.preprojects.models import PreProject, ProjectOffer, ProjectOfferVersion
from app.preprojects.schemas import OfferDraft, OfferExtraction
from app.projects import service as projects
from app.projects.models import Project, ProjectClientContact, ProjectMember
from app.reporting.models import Stakeholder
from app.users.models import User
from tests.test_auth import HEADER
from tests.test_from_offer import API, World, pdf, world  # noqa: F401
from tests.test_offer_assignment import client_of, person
from tests.test_offer_editing import BUILD, CONCEPT, DESIGN, FOUND, GO_LIVE, Draft, drafted
from tests.test_offer_sending import code, send

PROJECTS = "/api/v1/projects"
MADE = (
    Project,
    ProjectMember,
    ProjectPhase,
    Milestone,
    Stakeholder,
    Organisation,
    OrganisationAccountManager,
    User,
    Notification,
    AuditEvent,
)


async def sent(world: World, **edit: Any) -> Draft:
    """An edited offer that waits for the PM."""
    draft = await drafted(world)
    if edit:
        await draft.save(**edit)
    response = await send(draft)
    assert response.status_code == 200, response.text
    draft.version = response.json()["offer"]["version"]
    return draft


async def accept(draft: Draft, who: str = "pm") -> httpx.Response:
    return await draft.world.client.post(
        f"{API}/{draft.id}/offer/accept",
        headers={HEADER: str(draft.world.ids[who])},
        json={"version": draft.version},
    )


async def accepted(draft: Draft) -> dict[str, Any]:
    response = await accept(draft)
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


async def rows(world: World, model: Any, *order: Any) -> list[Any]:
    async with world.sessions() as s:
        return list(await s.scalars(select(model).order_by(*order)))


async def counts(world: World) -> list[int]:
    async with world.sessions() as s:
        return [await s.scalar(select(func.count()).select_from(m)) or 0 for m in MADE]


async def test_the_project_is_made_from_the_edited_offer(world: World) -> None:
    draft = await sent(
        world,
        project_name="Thomas Philipps AI Offer",
        client="Thomas Philipps GmbH",
        summary="A portal.",
        description="Orders come in online.",
        start_date="2027-02-15",
        end_date="2027-07-15",
        phases=[DESIGN | {"description": "Workshops"}, BUILD | {"name": "Development"}],
        milestones=[
            CONCEPT | {"phase": None},
            GO_LIVE | {"phase": "Development", "deliverable": "Orders arrive"},
        ],
        client_contacts=[{"name": "Kim Example", "role": "Sponsor"}, {"name": "Robin New"}],
    )
    before = await world.version()
    users = await world.count(User)
    offer = (await world.get(f"/{draft.id}/offer", "pm"))["offer"]
    assert (offer["can_accept"], offer["accept_issues"]) == (True, [])

    out = await accepted(draft)
    assert out == {
        "project_id": out["project_id"],
        "code": "TPAO",
        "phases": 2,
        "milestones": 2,
        "team": 0,
        "stakeholders": 2,
        "warnings": [],
    }
    [project] = await rows(world, Project)
    assert (project.name, project.project_type, project.status) == (
        "Thomas Philipps AI Offer",
        "external",
        "planned",
    )
    assert project.description == "A portal.\n\nOrders come in online."
    assert (str(project.start_date), str(project.target_end_date)) == ("2027-02-15", "2027-07-15")
    phases = await rows(world, ProjectPhase, ProjectPhase.position)
    assert [(p.name, p.description, str(p.start_date), str(p.end_date)) for p in phases] == [
        ("Design", "Workshops", "2027-03-01", "2027-03-31"),
        ("Development", None, "2027-04-01", "2027-06-30"),
    ]
    milestones = await rows(world, Milestone, Milestone.due_date)
    assert [(m.name, m.phase_id, str(m.due_date), m.deliverable) for m in milestones] == [
        ("Concept", None, "2027-03-31", None),
        ("Go-live", phases[1].id, "2027-06-30", "Orders arrive"),
    ]
    [member] = await rows(world, ProjectMember)
    assert (member.user_id, member.project_role) == (world.ids["pm"], "project_lead")
    people = await rows(world, Stakeholder, Stakeholder.name)
    assert [(p.name, p.role_title, p.organisation, p.email) for p in people] == [
        ("Kim Example", "Sponsor", "Thomas Philipps GmbH", None),
        ("Robin New", None, "Thomas Philipps GmbH", None),
    ]
    assert await world.count(User) == users  # nobody got an account
    assert await world.count(ProjectClientContact) == 0

    # The client is new, and the Account Manager of the offer follows it, as before.
    [client] = await rows(world, Organisation)
    assert (client.name, project.client_organisation_id) == ("Thomas Philipps GmbH", client.id)
    [follower] = await rows(world, OrganisationAccountManager)
    assert follower.user_id == world.ids["am"]

    # The offer is on both, unchanged.
    after = await world.version()
    assert (after.form, after.extraction, after.storage_key, after.sent_at) == (
        before.form,
        before.extraction,
        before.storage_key,
        before.sent_at,
    )
    assert OfferExtraction.model_validate(after.extraction) == FOUND
    assert storage.path_for(after.storage_key or "").read_bytes() == pdf()
    record = await world.get(f"/{draft.id}", "pm")
    assert (record["offer_status"], record["project_id"]) == ("accepted", str(project.id))
    assert record["client_organisation_id"] == str(client.id)
    for who, status in (("pm", 200), ("manager", 200), ("am", 200), ("dev", 403), ("admin", 403)):
        headers = {HEADER: str(world.ids[who])}
        tab = await world.client.get(f"{PROJECTS}/{project.id}/offer", headers=headers)
        assert tab.status_code == status, who
        file = f"/api/v1/offers/{offer['id']}/versions/1/file"
        assert (await world.client.get(file, headers=headers)).status_code == status, who
        if status == 200:
            shown = tab.json()["offer"]
            assert (shown["status"], shown["can_accept"]) == ("accepted", False)
            assert shown["form"]["project_name"] == "Thomas Philipps AI Offer"

    async with world.sessions() as s:
        told = await s.scalars(
            select(Notification.recipient_id).where(Notification.type == "offer.accepted")
        )
        assert set(told) == {world.ids["am"], world.ids["manager"]}
    actions = {e.action for e in await world.audit() if e.actor_id == world.ids["pm"]}
    assert actions >= {
        "project.created",
        "phase.created",
        "milestone.created",
        "stakeholder.added",
        "organisation.created",
        "offer.status_changed",
        "offer.project_created",
    }


async def test_who_may_accept_and_when(world: World) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    draft = await drafted(world)
    record = await world.get(f"/{draft.id}", "manager")
    await world.client.patch(
        f"{API}/{draft.id}",
        headers={HEADER: str(world.ids["manager"])},
        json={"version": record["version"], "project_manager_id": str(world.ids["pm"])},
    )
    assert code(await accept(draft)) == (409, "OFFER_NOT_SENT")
    draft.version = (await send(draft)).json()["offer"]["version"]
    before = await counts(world)
    for who in ("am", "manager", "admin", "dev", "Other PM"):
        assert (await accept(draft, who)).status_code == 403, who
    assert code(await accept(Draft(world, draft.id, 1))) == (409, "VERSION_CONFLICT")
    assert await counts(world) == before


async def test_the_sender_hears_that_it_was_accepted(world: World) -> None:
    await person(world, "Other AM")
    draft = await drafted(world)
    draft.version = (await send(draft, "Other AM")).json()["offer"]["version"]
    await accepted(draft)
    async with world.sessions() as s:
        told = await s.scalars(
            select(Notification.recipient_id).where(Notification.type == "offer.accepted")
        )
        assert set(told) == {world.ids[w] for w in ("am", "manager", "Other AM")}


async def test_accepting_at_the_same_moment_and_again(world: World) -> None:
    draft = await sent(world)
    answers = await asyncio.gather(*(accept(draft) for _ in range(3)))
    assert sorted(a.status_code for a in answers) == [201, 409, 409]
    assert code(await accept(draft)) == (409, "ALREADY_CREATED")
    assert (await world.count(Project), await world.count(Stakeholder)) == (1, 1)


async def test_an_empty_plan_without_dates(world: World) -> None:
    draft = await sent(
        world, phases=[], milestones=[], client_contacts=[], start_date=None, end_date=None
    )
    out = await accepted(draft)
    assert (out["phases"], out["milestones"], out["stakeholders"]) == (0, 0, 0)
    [project] = await rows(world, Project)
    assert (project.start_date, project.target_end_date, project.description) == (None, None, None)
    assert [await world.count(m) for m in (ProjectPhase, Milestone, Stakeholder)] == [0, 0, 0]


# --- the code -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Thomas Philipps AI Offer", "TPAO"),
        ("Acme order portal", "AOP"),
        ("A new portal for all orders", "ANPF"),
        ("Portal", "PORT"),
        ("Übersicht – Änderungen & (Öl)", "UAO"),
        ("E-Commerce 2.0", "EC20"),
        ("X", "PRJ"),
        ("Проект", "PRJ"),
    ],
)
def test_the_code_is_the_first_letters_of_the_name(name: str, expected: str) -> None:
    assert projects.code_from_name(name) == expected


async def test_a_taken_code_gets_a_number(world: World) -> None:
    as_pm = {HEADER: str(world.ids["pm"])}
    for taken in ("TPAO", "TPA2"):
        made = await world.client.post(
            PROJECTS, headers=as_pm, json={"code": taken.lower(), "name": "By hand"}
        )
        assert (made.status_code, made.json()["code"]) == (201, taken)
    draft = await sent(world, project_name="Thomas Philipps AI Offer")
    assert (await accepted(draft))["code"] == "TPA3"
    # Creating by hand still refuses a code that is taken, and makes none up.
    again = await world.client.post(PROJECTS, headers=as_pm, json={"code": "TPA3", "name": "X"})
    assert code(again) == (409, "DUPLICATE_CODE")
    assert (await world.client.post(PROJECTS, headers=as_pm, json={"name": "X"})).status_code == 422


async def test_the_pm_changes_the_generated_code(world: World) -> None:
    draft = await sent(world, project_name="Thomas Philipps AI Offer")
    made = await accepted(draft)
    url, as_pm = f"{PROJECTS}/{made['project_id']}", {HEADER: str(world.ids["pm"])}
    history = [ProjectOfferVersion, ProjectPhase, Milestone, Stakeholder, Notification]
    kept = [await _saved(world, m) for m in history]
    audits = await _saved(world, AuditEvent)
    version = (await world.client.get(url, headers=as_pm)).json()["version"]

    async def change(body: dict[str, Any]) -> httpx.Response:
        return await world.client.patch(url, headers=as_pm, json=body)

    # Two changes of the same version: one is saved, the other hears about it.
    answers = await asyncio.gather(
        *(change({"version": version, "code": c}) for c in ("PORTAL", "SHOP", "WEB", "APP"))
    )
    assert sorted(a.status_code for a in answers) == [200, 409, 409, 409]
    refused = {code(a)[1] for a in answers if a.status_code == 409}
    assert refused == {"VERSION_CONFLICT"}
    new = next(a.json()["code"] for a in answers if a.status_code == 200)

    [project] = await rows(world, Project)
    assert (str(project.id), project.code) == (made["project_id"], new)
    assert [await _saved(world, m) for m in history] == kept
    now = await _saved(world, AuditEvent)
    assert {k: now[k] for k in audits} == audits
    assert len(now) == len(audits) + 1
    # The offer still leads to the project, and its first code is free for the next one.
    state = await world.client.get(f"{API}/{draft.id}/offer", headers=as_pm)
    assert state.json()["offer"]["project_id"] == made["project_id"]
    second = await sent(world, project_name="Thomas Philipps AI Offer")
    assert (await accepted(second))["code"] == "TPAO"


async def _saved(world: World, model: Any) -> dict[Any, dict[str, Any]]:
    return {
        row.id: {c.key: getattr(row, c.key) for c in model.__mapper__.column_attrs}
        for row in await rows(world, model)
    }


async def test_two_projects_want_the_same_code(world: World) -> None:
    as_pm = {HEADER: str(world.ids["pm"])}
    made = [
        (await world.client.post(PROJECTS, headers=as_pm, json={"code": c, "name": c})).json()
        for c in ("ONE", "TWO")
    ]
    answers = await asyncio.gather(
        *(
            world.client.patch(
                f"{PROJECTS}/{p['id']}",
                headers=as_pm,
                json={"version": p["version"], "code": "SAME"},
            )
            for p in made
        )
    )
    assert sorted(a.status_code for a in answers) == [200, 409]
    assert "DUPLICATE_CODE" in [a.json().get("error", {}).get("code") for a in answers]
    codes = {p.code for p in await rows(world, Project)}
    assert "SAME" in codes and len(codes) == 2
    assert [e.action for e in await rows(world, AuditEvent)].count("project.code_changed") == 1


async def test_the_code_in_the_projects_own_offer_does_not_block_it(world: World) -> None:
    as_pm = {HEADER: str(world.ids["pm"])}
    made = await world.client.post(PROJECTS, headers=as_pm, json={"code": "MINE", "name": "M"})
    project_id = made.json()["id"]
    async with world.sessions() as s:
        offer = ProjectOffer(
            project_id=project_id, status="locked", current_version=1, created_by=world.ids["pm"]
        )
        s.add(offer)
        await s.flush()
        s.add(
            ProjectOfferVersion(
                offer_id=offer.id,
                number=1,
                source="created",
                form={"project_code": "MINE"},
                created_by=world.ids["pm"],
            )
        )
        await s.commit()
    url = f"{PROJECTS}/{project_id}"
    for version, value in ((1, "OTHER"), (2, "MINE")):
        changed = await world.client.patch(
            url, headers=as_pm, json={"version": version, "code": value}
        )
        assert (changed.status_code, changed.json()["code"]) == (200, value)
    # For everyone else it stays reserved, as before.
    await world.client.patch(url, headers=as_pm, json={"version": 3, "code": "OTHER"})
    refused = await world.client.post(PROJECTS, headers=as_pm, json={"code": "MINE", "name": "X"})
    assert code(refused) == (409, "DUPLICATE_CODE")


async def test_two_offers_at_the_same_moment(world: World) -> None:
    first, second = await sent(world), await sent(world)
    assert first.id != second.id
    outs = await asyncio.gather(accepted(first), accepted(second))
    assert {o["code"] for o in outs} == {"AOP", "AOP2"}
    assert await world.count(Organisation) == 1  # the same new client, made once


async def test_a_code_taken_in_the_last_moment(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = await sent(world)
    await world.client.post(
        PROJECTS, headers={HEADER: str(world.ids["pm"])}, json={"code": "AOP", "name": "By hand"}
    )
    real, asked = projects.free_code, 0

    async def outdated(*args: Any, **kwargs: Any) -> str:
        nonlocal asked
        asked += 1
        return "AOP" if asked == 1 else await real(*args, **kwargs)

    monkeypatch.setattr(projects, "free_code", outdated)
    assert (await accepted(draft))["code"] == "AOP2"
    assert (asked, await world.count(Project)) == (2, 2)
    assert (await world.count(Organisation), await world.count(Stakeholder)) == (1, 1)


# --- the client ---------------------------------------------------------------------------------


async def test_the_selected_client_is_used(world: World) -> None:
    acme = await client_of(world, "Acme", "am")
    draft = await sent(world, client_organisation_id=acme)
    out = await accepted(draft)
    [project] = await rows(world, Project)
    assert (str(project.client_organisation_id), out["warnings"]) == (acme, [])
    assert (await world.count(Organisation), await world.count(OrganisationAccountManager)) == (
        1,
        1,
    )
    record = await world.get(f"/{draft.id}")
    assert record["client_name"] == "Acme GmbH"  # the legal name of the offer stays


async def test_a_client_of_the_same_name_is_reused_and_nobody_gets_access(world: World) -> None:
    await person(world, "Ann")
    existing = await client_of(world, "ACME gmbh", "Ann")
    await client_of(world, "Acme", "Ann")  # similar is not the same
    out = await accepted(await sent(world))
    [project] = await rows(world, Project)
    assert str(project.client_organisation_id) == existing
    assert await world.count(Organisation) == 2
    assert {f.user_id for f in await rows(world, OrganisationAccountManager)} == {world.ids["Ann"]}
    [warning] = out["warnings"]
    assert warning["issue"] == "not_their_client"
    opened = await world.client.get(
        f"{PROJECTS}/{project.id}", headers={HEADER: str(world.ids["am"])}
    )
    assert opened.status_code in (403, 404)


@pytest.mark.parametrize("linked", [True, False])
async def test_an_archived_client_stops_it(world: World, linked: bool) -> None:
    acme = await client_of(world, "Acme GmbH", "am")
    draft = await sent(world, **({"client_organisation_id": acme} if linked else {}))

    async def archive(at: datetime | None) -> None:
        async with world.sessions() as s:
            await s.execute(update(Organisation).values(archived_at=at))
            await s.commit()

    await archive(datetime.now(UTC))
    offer = (await world.get(f"/{draft.id}/offer", "pm"))["offer"]
    assert offer["can_accept"] is False
    assert offer["accept_issues"][0]["field"] == "client_organisation_id"
    before = await counts(world)
    assert code(await accept(draft)) == (409, "OFFER_OUTDATED")
    assert await counts(world) == before
    await archive(None)
    assert (await world.get(f"/{draft.id}/offer", "pm"))["offer"]["can_accept"] is True
    await accepted(draft)


# --- all or nothing -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "step",
    [
        "app.organisations.service.record_audit",
        "app.milestones.service.create_phase",
        "app.milestones.service.create_milestone",
        "app.reporting.service.create_stakeholder",
        "app.preprojects.service.notify",
        "app.preprojects.service._access_conflict",
    ],
)
@pytest.mark.parametrize("error", [RuntimeError("broken"), AppError(409, "OTHER", "Refused.")])
async def test_a_failure_anywhere_creates_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch, step: str, error: Exception
) -> None:
    draft = await sent(world)
    before, version = await counts(world), await world.version()

    def broken(*_: Any, **__: Any) -> None:
        raise error

    with monkeypatch.context() as m:
        m.setattr(step, broken)
        if isinstance(error, AppError):
            assert code(await accept(draft)) == (409, "OTHER")
        else:
            with pytest.raises(RuntimeError):
                await accept(draft)
    assert await counts(world) == before
    [record] = await rows(world, PreProject)
    assert (record.project_id, record.client_organisation_id) == (None, None)
    after = await world.version()
    assert (after.form, after.storage_key) == (version.form, version.storage_key)
    offer = (await world.get(f"/{draft.id}/offer", "pm"))["offer"]
    assert (offer["status"], offer["project_id"], offer["can_accept"]) == ("sent", None, True)
    assert offer["version"] == draft.version
    await accepted(draft)  # and then it works


def test_a_text_too_long_for_the_project_is_said_before_sending() -> None:
    draft = OfferDraft(project_name="P", client="C", summary="a" * 10_000, description="b" * 9_998)
    assert offer_editing.issues(draft) == []
    draft.description = "b" * 9_999
    assert [(i.field, i.issue) for i in offer_editing.issues(draft)] == [
        ("description", "too_long")
    ]


async def test_a_saved_offer_that_is_not_complete_is_refused(world: World) -> None:
    draft = await sent(world)
    async with world.sessions() as s:
        version = await world.version()
        await s.execute(
            update(type(version)).values(form=(version.form or {}) | {"project_name": None})
        )
        await s.commit()
    assert code(await accept(draft)) == (422, "OFFER_NOT_READY")
    assert (await world.get(f"/{draft.id}/offer", "pm"))["offer"]["can_accept"] is False
    assert await world.count(Project) == 0
    assert uuid.UUID(draft.id)
