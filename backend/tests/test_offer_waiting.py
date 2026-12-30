"""The offers that wait for a PM (the badge in the sidebar) and the notifications of sending and
accepting (CR 1). The extraction service is mocked: nothing here reaches OpenAI."""

# ruff: noqa: F811

import asyncio
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from app.common.enums import GlobalRole
from app.notifications.models import Notification
from app.preprojects.models import OfferStatus, ProjectOffer
from app.preprojects.service import NOTIFICATION_SETTING
from tests.test_auth import HEADER
from tests.test_from_offer import API, World, world  # noqa: F401
from tests.test_offer_acceptance import accept, sent
from tests.test_offer_assignment import person
from tests.test_offer_editing import drafted
from tests.test_offer_sending import send, told

ME = "/api/v1/me/notifications"


async def call(world: World, who: str, path: str, method: str = "GET") -> httpx.Response:
    return await world.client.request(method, path, headers={HEADER: str(world.ids[who])})


async def waiting(world: World, who: str = "pm") -> int:
    response = await call(world, who, f"{API}/waiting-offers")
    assert response.status_code == 200, response.text
    return response.json()["waiting"]  # type: ignore[no-any-return]


async def inbox(world: World, who: str) -> list[dict[str, Any]]:
    return (await call(world, who, ME)).json()["items"]  # type: ignore[no-any-return]


async def test_the_count_follows_sending_and_accepting(world: World) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    draft = await drafted(world)
    assert await waiting(world) == 0
    draft.version = (await send(draft)).json()["offer"]["version"]
    second = await sent(world)
    third = await drafted(world)
    assert (await send(third, pm="Other PM")).status_code == 200

    audited = len(await world.audit())
    for who, count in (("pm", 2), ("Other PM", 1), ("am", 0), ("manager", 0), ("admin", 0)):
        assert await waiting(world, who) == count, who
    assert (await call(world, "dev", f"{API}/waiting-offers")).status_code == 403
    assert len(await world.audit()) == audited  # asking is not logged

    # Reading the notifications is not accepting the offers.
    assert (await call(world, "pm", f"{ME}/read-all", "POST")).json()["marked"] == 2
    assert await waiting(world) == 2

    assert (await accept(draft)).status_code == 201
    assert await waiting(world) == 1
    assert (await accept(draft)).status_code == 409
    assert await waiting(world) == 1
    assert (await accept(second)).status_code == 201
    assert (await waiting(world), await waiting(world, "Other PM")) == (0, 1)


@pytest.mark.parametrize("status", [s for s in OfferStatus if s != OfferStatus.SENT])
async def test_only_a_sent_offer_waits(world: World, status: OfferStatus) -> None:
    await sent(world)
    async with world.sessions() as s:
        await s.execute(update(ProjectOffer).values(status=status.value))
        await s.commit()
    assert await waiting(world) == 0


async def test_everyone_is_told_once_and_only_after_it_worked(world: World) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    draft = await drafted(world)
    assert (await accept(draft, "manager")).status_code == 403
    assert await told(world, "offer.accepted") == []
    answers = await asyncio.gather(*(send(draft, "manager") for _ in range(3)))
    assert sorted(a.status_code for a in answers) == [200, 409, 409]
    [ok] = [a for a in answers if a.status_code == 200]
    draft.version = ok.json()["offer"]["version"]
    [note] = await inbox(world, "pm")
    assert (note["type"], note["entity_type"], note["entity_id"], note["project"]) == (
        "offer.sent",
        "pre_project",
        draft.id,
        None,
    )
    assert note["actor"]["id"] == str(world.ids["manager"])
    assert note["params"]["client"] == "Acme GmbH"

    # Another PM neither sees it nor marks it as read.
    assert await inbox(world, "Other PM") == []
    assert (await call(world, "Other PM", f"{ME}/{note['id']}/read", "POST")).status_code == 404

    answers = await asyncio.gather(*(accept(draft) for _ in range(3)))
    assert sorted(a.status_code for a in answers) == [201, 409, 409]
    # The Manager who sent it is a sender and a Manager: still one notification.
    assert sorted(await told(world, "offer.accepted")) == sorted(
        [world.ids["manager"], world.ids["am"]]
    )
    assert await told(world, "offer.sent") == [world.ids["pm"]]
    record = await world.get(f"/{draft.id}", "manager")
    async with world.sessions() as s:
        accepted = (
            await s.scalars(select(Notification).where(Notification.type == "offer.accepted"))
        ).all()
    assert {(n.entity_type, str(n.entity_id)) for n in accepted} == {("pre_project", draft.id)}
    project = await call(world, "manager", f"/api/v1/projects/{record['project_id']}")
    assert {n.params["project"] for n in accepted} == {project.json()["code"]}


async def test_the_sender_can_be_told_from_the_others(world: World) -> None:
    """One notification for everybody; `sent_by` says for whom it is "your project offer"."""
    await person(world, "Other AM")
    draft = await drafted(world)
    draft.version = (await send(draft, "Other AM")).json()["offer"]["version"]
    assert (await accept(draft)).status_code == 201
    for who in ("Other AM", "am", "manager"):
        [note] = [n for n in await inbox(world, who) if n["type"] == "offer.accepted"]
        assert note["params"] == {
            "code": note["params"]["code"],
            "client": "Acme GmbH",
            "project": note["params"]["project"],
            "name": "Acme order portal",
            "sent_by": str(world.ids["Other AM"]),
        }
        assert (note["entity_type"], note["entity_id"]) == ("pre_project", draft.id)
        assert note["actor"]["id"] == str(world.ids["pm"])
    # It is for the notification only: the audit entry stays as it was.
    [change] = [
        e
        for e in await world.audit()
        if e.action == "offer.status_changed" and (e.after or {})["status"] == "accepted"
    ]
    assert set(change.after or {}) == {"status", "project", "name"}


async def test_who_switched_it_off_is_not_told(world: World) -> None:
    draft = await sent(world)
    response = await world.client.put(
        "/api/v1/me/notification-settings",
        headers={HEADER: str(world.ids["am"])},
        json={"settings": {NOTIFICATION_SETTING: False}},
    )
    assert response.status_code == 200, response.text
    assert (await accept(draft)).status_code == 201
    assert await told(world, "offer.accepted") == [world.ids["manager"]]
