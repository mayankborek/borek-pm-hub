"""`POST /pre-projects/{id}/offer/send` for an offer read by AI (CR 1). Offers locked with the form
are in test_locked_offers.py. The extraction service is mocked: nothing here reaches OpenAI."""

# ruff: noqa: F811

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from app.common.enums import GlobalRole, ProjectRole
from app.core import storage
from app.notifications.models import Notification
from app.organisations.models import Organisation
from app.preprojects.models import OfferStatus, PreProject, ProjectOffer
from app.preprojects.schemas import OfferExtraction
from app.projects.models import Project, ProjectMember
from app.users.models import User
from tests.test_auth import HEADER
from tests.test_from_offer import API, World, pdf, world  # noqa: F401
from tests.test_offer_assignment import client_of, person
from tests.test_offer_editing import FOUND, Draft, drafted


async def send(draft: Draft, who: str = "am", pm: str | None = "pm", **body: Any) -> httpx.Response:
    chosen = {} if pm is None else {"project_manager_id": str(draft.world.ids[pm])}
    return await draft.world.client.post(
        f"{API}/{draft.id}/offer/send",
        headers={HEADER: str(draft.world.ids[who])},
        json={"version": draft.version} | chosen | body,
    )


async def patch_record(draft: Draft, who: str, pm: str | None) -> httpx.Response:
    record = await draft.world.get(f"/{draft.id}", "manager")
    return await draft.world.client.patch(
        f"{API}/{draft.id}",
        headers={HEADER: str(draft.world.ids[who])},
        json={
            "version": record["version"],
            "project_manager_id": str(draft.world.ids[pm]) if pm else None,
        },
    )


def code(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


async def told(world: World, kind: str) -> list[uuid.UUID]:
    async with world.sessions() as s:
        return list(
            await s.scalars(select(Notification.recipient_id).where(Notification.type == kind))
        )


async def untouched(draft: Draft) -> bool:
    """Still the draft it was, with nobody assigned and nobody told."""
    async with draft.world.sessions() as s:
        offer = (await s.scalars(select(ProjectOffer))).one()
        record = (await s.scalars(select(PreProject))).one()
    version = await draft.world.version()
    return (
        (offer.status, offer.version) == ("draft", draft.version)
        and record.project_manager_id is None
        and version.sent_by is None
        and await told(draft.world, "offer.sent") == []
    )


@pytest.mark.parametrize("sender", ["am", "manager"])
async def test_a_draft_is_sent_to_the_chosen_pm(world: World, sender: str) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    draft = await drafted(world)
    offer = await draft.save(summary="Checked", end_date="2027-06-15")
    assert offer["can_send"] is True and offer["send_check"]["warnings"]  # only warnings
    before = await world.version()
    for pm in ("pm", "Other PM"):
        assert (await world.get("", pm))["items"] == []

    response = await send(draft, sender)
    assert response.status_code == 200, response.text
    sent = response.json()["offer"]
    assert (sent["status"], sent["draft"], sent["send_check"]) == ("sent", None, None)
    assert (sent["can_send"], sent["can_edit"]) == (False, False)
    assert sent["form"]["summary"] == "Checked"
    assert sent["assignment"]["project_manager"]["id"] == str(world.ids["pm"])
    assert sent["versions"][0]["sent_by"]["id"] == str(world.ids[sender])
    assert sent["versions"][0]["sent_at"] is not None

    after = await world.version()
    assert (after.form, after.extraction) == (before.form, before.extraction)
    assert OfferExtraction.model_validate(after.extraction) == FOUND
    assert storage.path_for(after.storage_key or "").read_bytes() == pdf()

    # The chosen PM reaches the offer and its file, no other PM does.
    assert (await world.get("", "pm"))["items"][0]["offer_status"] == "sent"
    seen = (await world.get(f"/{draft.id}/offer", "pm"))["offer"]
    assert (seen["status"], seen["can_accept"]) == ("sent", True)
    file = f"/api/v1/offers/{seen['id']}/versions/1/file"
    for pm, status in (("pm", 200), ("Other PM", 403)):
        for path in (f"{API}/{draft.id}", f"{API}/{draft.id}/offer", file):
            got = await world.client.get(path, headers={HEADER: str(world.ids[pm])})
            assert got.status_code == status, (pm, path)
    assert (await world.get("", "Other PM"))["items"] == []

    # The PM hears about the offer once, and not also about the assignment.
    assert await told(world, "offer.sent") == [world.ids["pm"]]
    assert world.ids["pm"] not in await told(world, "pre_project.assigned")
    events = {e.action: e for e in await world.audit()}
    assert events["offer.status_changed"].actor_id == world.ids[sender]
    assert events["offer.status_changed"].after == {
        "status": "sent",
        "project_manager_id": str(world.ids["pm"]),
    }
    assert (events["pre_project.pm_assigned"].before or {})["project_manager_id"] is None

    # Nothing changes it from here on.
    draft.version = sent["version"]
    for who in ("am", "manager"):
        assert code(await draft.patch(who, summary="Too late")) == (409, "OFFER_LOCKED")
        assert code(await send(draft, who)) == (409, "OFFER_STATUS")
    assert (await world.version()).form == before.form
    assert await told(world, "offer.sent") == [world.ids["pm"]]


async def test_who_may_send(world: World) -> None:
    draft = await drafted(world)
    for who in ("pm", "admin", "dev"):
        assert (await send(draft, who)).status_code == 403
    assert await untouched(draft)
    # A PM who is on the record already can not send it to themself either.
    assert (await patch_record(draft, "manager", "pm")).status_code == 200
    assert (await send(draft, "pm")).status_code == 403


async def test_only_an_active_pm_can_be_chosen(world: World) -> None:
    await person(world, "Gone", GlobalRole.PM)
    async with world.sessions() as s:
        await s.execute(update(User).values(is_active=False).where(User.id == world.ids["Gone"]))
        await s.commit()
    draft = await drafted(world)
    world.ids["nobody"] = uuid.uuid4()
    for who in ("Gone", "dev", "am", "manager", "nobody"):
        refused = await send(draft, pm=who)
        assert code(refused) == (422, "VALIDATION_ERROR"), who
        assert refused.json()["error"]["details"][0]["field"] == "project_manager_id"
    assert code(await send(draft, pm=None)) == (409, "NO_PROJECT_MANAGER")
    assert await untouched(draft)


async def test_an_account_manager_assigns_the_pm_only_by_sending(world: World) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    draft = await drafted(world)
    assert (await patch_record(draft, "am", "pm")).status_code == 403
    assert (await draft.patch("am", project_manager_id=str(world.ids["pm"]))).status_code == 422
    assert await untouched(draft)

    # The Manager assigned somebody before. Without a choice the offer goes there, …
    assert (await patch_record(draft, "manager", "pm")).status_code == 200
    # … and with another choice the first PM is told, like at every other change.
    assert (await send(draft, pm="Other PM")).status_code == 200
    assert await told(world, "offer.sent") == [world.ids["Other PM"]]
    assigned = await told(world, "pre_project.assigned")
    assert assigned.count(world.ids["pm"]) == 2 and world.ids["Other PM"] not in assigned
    assert (await world.get("", "pm"))["items"] == []


async def test_the_pm_of_the_record_is_used_when_none_is_chosen(world: World) -> None:
    draft = await drafted(world)
    assert (await patch_record(draft, "manager", "pm")).status_code == 200
    assert (await send(draft, pm=None)).status_code == 200
    assert await told(world, "offer.sent") == [world.ids["pm"]]


async def test_an_incomplete_draft_is_not_sent(world: World) -> None:
    draft = await drafted(world, FOUND.model_copy(update={"project_name": None}))
    acme = await client_of(world, "Acme", "am")
    assert (await world.offer(draft.id))["can_send"] is False
    async with world.sessions() as s:
        await s.execute(update(PreProject).values(client_organisation_id=acme))
        await s.execute(update(Organisation).values(archived_at=datetime.now(UTC)))
        await s.commit()
    refused = await send(draft)
    assert code(refused) == (422, "OFFER_NOT_READY")
    shown = (await world.offer(draft.id))["send_check"]["issues"]
    assert refused.json()["error"]["details"] == shown  # what the page says already
    assert [i["field"] for i in shown] == ["project_name", "client_organisation_id"]
    assert shown[0]["message"] == "Add a project name."
    assert await untouched(draft)


async def test_an_empty_plan_is_sent(world: World) -> None:
    draft = await drafted(world)
    await draft.save(phases=[], milestones=[])
    sent = (await send(draft)).json()["offer"]
    assert (sent["form"]["phases"], sent["form"]["milestones"]) == ([], [])


@pytest.mark.parametrize("status", [OfferStatus.READING, OfferStatus.FAILED])
async def test_an_offer_that_was_not_read_is_not_sent(world: World, status: OfferStatus) -> None:
    draft = await drafted(world)
    async with world.sessions() as s:
        await s.execute(update(ProjectOffer).values(status=status.value))
        await s.commit()
    assert code(await send(draft)) == (409, "OFFER_STATUS")
    assert (await world.offer(draft.id))["status"] == status.value


async def test_a_failure_while_sending_leaves_the_draft(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = await drafted(world)

    async def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("no notifications")

    with monkeypatch.context() as m:
        m.setattr("app.preprojects.service.notify", broken)
        with pytest.raises(RuntimeError):
            await send(draft)
    assert await untouched(draft)
    assert (await send(draft)).status_code == 200


async def test_sending_twice_at_the_same_moment(world: World) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    draft = await drafted(world)
    answers = await asyncio.gather(
        send(draft), send(draft, "manager", "Other PM"), send(draft, "am")
    )
    assert sorted(a.status_code for a in answers) == [200, 409, 409]
    winner = next(a for a in answers if a.status_code == 200).json()["offer"]
    pm = uuid.UUID(winner["assignment"]["project_manager"]["id"])
    assert await told(world, "offer.sent") == [pm]


async def test_editing_and_sending_at_the_same_moment(world: World) -> None:
    for _ in range(3):  # either may be first
        draft = await drafted(world)
        other = Draft(world, draft.id, draft.version)
        edited, sent = await asyncio.gather(other.patch("manager", summary="Late"), send(draft))
        assert sorted((edited.status_code, sent.status_code)) == [200, 409]
        offer = await world.offer(draft.id)
        if sent.status_code == 200:  # without the edit
            assert (offer["status"], offer["form"]["summary"]) == ("sent", None)
        else:  # the sender has to look at the edit first
            assert code(sent) == (409, "VERSION_CONFLICT")
            assert (offer["status"], offer["draft"]["summary"]) == ("draft", "Late")
            assert (await send(other)).status_code == 200


async def test_a_sent_offer_keeps_its_recipient(world: World) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    draft = await drafted(world)
    record = await world.get(f"/{draft.id}", "manager")
    move = world.client.patch(
        f"{API}/{draft.id}",
        headers={HEADER: str(world.ids["manager"])},
        json={"version": record["version"], "project_manager_id": str(world.ids["Other PM"])},
    )
    sent, moved = await asyncio.gather(send(draft), move)
    assert sent.status_code == 200  # to the PM that was chosen, whatever came first
    assert moved.status_code in (200, 409)
    for pm in ("Other PM", None):
        assert code(await patch_record(draft, "manager", pm)) == (409, "OFFER_SENT")
    assert (await patch_record(draft, "manager", "pm")).status_code == 200  # no change
    offer = await world.offer(draft.id)
    assert offer["assignment"]["project_manager"]["id"] == str(world.ids["pm"])


async def _projects(world: World, client_id: str, lead: str, count: int, role: ProjectRole) -> None:
    async with world.sessions() as s:
        for _ in range(count):
            project = Project(
                code=uuid.uuid4().hex[:8].upper(),
                name="Earlier",
                project_type="external",
                client_organisation_id=uuid.UUID(client_id),
                created_by=world.ids["manager"],
            )
            s.add(project)
            await s.flush()
            s.add(ProjectMember(project_id=project.id, user_id=world.ids[lead], project_role=role))
        await s.commit()


async def test_the_pm_who_leads_most_projects_of_the_client_is_suggested(world: World) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    draft = await drafted(world)
    acme, other = await client_of(world, "Acme", "am"), await client_of(world, "Globex", "am")

    async def suggested() -> str | None:
        found = (await world.offer(draft.id))["assignment"]["suggested_project_manager"]
        return found["id"] if found else None

    await _projects(world, other, "Other PM", 3, ProjectRole.PROJECT_LEAD)  # another client
    await _projects(world, acme, "Other PM", 2, ProjectRole.DEVELOPER)  # did not lead them
    await draft.save(client_organisation_id=acme)
    assert await suggested() is None
    await _projects(world, acme, "pm", 1, ProjectRole.PROJECT_LEAD)
    assert await suggested() == str(world.ids["pm"])
    await _projects(world, acme, "Other PM", 1, ProjectRole.PROJECT_LEAD)
    assert await suggested() is None  # a tie
    await _projects(world, acme, "Other PM", 1, ProjectRole.PROJECT_LEAD)
    assert await suggested() == str(world.ids["Other PM"])
    # Somebody who left is not suggested, however many they led.
    async with world.sessions() as s:
        gone = update(User).where(User.id == world.ids["Other PM"])
        await s.execute(gone.values(is_active=False))
        await s.commit()
    assert await suggested() == str(world.ids["pm"])
    # A suggestion is not a choice.
    assert code(await send(draft, pm=None)) == (409, "NO_PROJECT_MANAGER")
