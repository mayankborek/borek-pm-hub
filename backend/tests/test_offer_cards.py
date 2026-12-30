"""The list of Pre-Projects with the cards of its offers (CR 1): what a PM finds waiting, and file,
upload and status for the others. The extraction service is mocked: nothing here reaches OpenAI."""

# ruff: noqa: F811

from typing import Any

from sqlalchemy import event, func, select, update

from app.audit.models import AuditEvent
from app.common.enums import GlobalRole
from app.preprojects.models import OfferStatus, PreProject, ProjectOffer
from tests.test_from_offer import API, FULL, World, pdf, world  # noqa: F401
from tests.test_offer_acceptance import accept, sent
from tests.test_offer_assignment import person
from tests.test_offer_editing import FOUND, drafted, reading
from tests.test_offer_sending import send
from tests.test_offer_waiting import call, waiting


async def cards(world: World, who: str = "pm", more: str = "") -> Any:
    return await world.get(f"?offer_status=sent{more}", who)


async def audited(world: World) -> dict[str, int]:
    async with world.sessions() as s:
        rows = await s.execute(select(AuditEvent.action, func.count()).group_by(AuditEvent.action))
        return {action: count for action, count in rows.all()}


async def test_a_pm_finds_the_offers_that_wait_for_them(world: World) -> None:
    await person(world, "Other PM", GlobalRole.PM)
    first = await sent(world, project_name="First", summary="S" * 500)
    second = await sent(world, project_name="Second")
    other = await drafted(world)
    assert (await send(other, "manager", pm="Other PM")).status_code == 200
    unsent = await drafted(world)
    async with world.sessions() as s:  # the Manager chose the PM already, the offer is not sent
        await s.execute(
            update(PreProject)
            .where(PreProject.id == unsent.id)
            .values(project_manager_id=world.ids["pm"])
        )
        await s.commit()

    found = await cards(world)
    assert [i["id"] for i in found["items"]] == [second.id, first.id]
    assert found["total"] == await waiting(world) == 2
    card = found["items"][1]["offer"]
    assert (card["project_name"], card["client"]) == ("First", "Acme GmbH")
    assert card["summary"] == "S" * 300
    assert card["sent_by"]["id"] == str(world.ids["am"])
    assert card["sent_at"] is not None
    offer = await world.offer(first.id)
    for value in ("start_date", "end_date"):
        assert card[value] == offer["form"][value]
    for value in ("phases", "milestones"):
        assert card[value] == len(offer["form"][value]) > 0

    # Each PM their own, and everybody else by their own rules.
    assert [i["id"] for i in (await cards(world, "Other PM"))["items"]] == [other.id]
    for who in ("manager", "am", "admin"):
        assert (await cards(world, who))["total"] == 3, who
    assert (await call(world, "dev", f"{API}?offer_status=sent")).status_code == 403

    # An accepted offer no longer waits; the record stays in the PM's list.
    assert (await accept(second)).status_code == 201
    assert [i["id"] for i in (await cards(world))["items"]] == [first.id]
    assert {i["id"] for i in (await world.get("", "pm"))["items"]} == {
        first.id,
        second.id,
        unsent.id,
    }


async def test_what_is_not_sent_stays_hidden_from_the_pm(world: World) -> None:
    draft = await drafted(world)
    async with world.sessions() as s:
        await s.execute(update(PreProject).values(project_manager_id=world.ids["pm"]))
        await s.commit()
    for status in OfferStatus:
        async with world.sessions() as s:
            await s.execute(update(ProjectOffer).values(status=status.value))
            await s.commit()
        visible = status in (OfferStatus.SENT, OfferStatus.ACCEPTED)
        [item] = (await world.get("", "pm"))["items"]
        assert (item["offer_status"], item["offer"] is not None, item["offer_missing"]) == (
            status.value if visible else None,
            visible,
            False,
        ), status
        assert (await world.get(f"?offer_status={status.value}", "pm"))["total"] == int(visible)
        [item] = (await world.get(f"?offer_status={status.value}", "am"))["items"]
        assert (item["id"], item["offer_status"]) == (draft.id, status.value)
    assert (await call(world, "pm", f"{API}?offer_status=nonsense")).status_code == 422


async def test_pages_hold_only_waiting_offers(world: World) -> None:
    waiting_ids = []
    for _ in range(3):
        waiting_ids.append((await sent(world)).id)
        await drafted(world)
    pages = [await cards(world, more=f"&page={n}&page_size=2") for n in (1, 2, 3)]
    assert [p["total"] for p in pages] == [3, 3, 3]
    assert [[i["id"] for i in p["items"]] for p in pages] == [
        [waiting_ids[2], waiting_ids[1]],
        [waiting_ids[0]],
        [],
    ]


async def test_cards_cost_the_same_for_one_offer_and_for_many(
    world: World,
) -> None:
    from sqlalchemy.engine import Engine

    statements: list[str] = []

    def note(_c: Any, _cur: Any, statement: str, *_: Any) -> None:
        statements.append(statement)

    async def asked() -> int:
        statements.clear()
        event.listen(Engine, "before_cursor_execute", note)
        try:
            await cards(world)
        finally:
            event.remove(Engine, "before_cursor_execute", note)
        return len(statements)

    await sent(world)
    one = await asked()
    for _ in range(3):
        await sent(world)
    before = await audited(world)
    assert await asked() == one > 0
    after = await audited(world)
    # One entry for looking at the list, none for the offers on it.
    assert after.pop("pre_project.listed") == before.pop("pre_project.listed", 0) + 1
    assert after == before


async def test_the_list_says_which_file_and_whether_the_client_is_known(world: World) -> None:
    known = (await world.upload(name="Known.pdf")).json()
    world.result = type(world.result)(
        FULL.model_copy(update={"client": None}), 2, [], "gpt-6-luna", 1.5, 1200, 340
    )
    unknown = (await world.upload("manager", name="Unknown.pdf")).json()
    bare = await world.client.post(
        API,
        headers={"X-Dev-User-Id": str(world.ids["manager"])},
        json={"client_name": "By hand AG"},
    )
    assert bare.status_code == 201, bare.text
    assert "offer" not in bare.json()  # only the list has it

    listed = await world.get("")
    items = {i["id"]: i for i in listed["items"]}
    assert listed["total"] == 3
    assert items[bare.json()["id"]]["offer"] is None
    card = items[known["id"]]["offer"]
    assert (card["file_name"], card["client"]) == ("Known.pdf", "Acme GmbH")
    assert card["created_by"]["id"] == str(world.ids["am"])
    assert (card["sent_by"], card["sent_at"]) == (None, None)
    item = items[unknown["id"]]
    assert (item["client_name"], item["offer"]["client"]) == ("Unknown", None)
    assert item["offer"]["created_by"]["id"] == str(world.ids["manager"])
    assert item["status"] != item["offer_status"] == "draft"


async def by_hand(world: World, name: str, **values: Any) -> str:
    """A record without an offer, as the Manager adds it."""
    response = await world.client.post(
        API,
        headers={"X-Dev-User-Id": str(world.ids["manager"])},
        json={"client_name": name} | values,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def another(world: World, client: str) -> str:
    """A draft from a file of its own: the same file again would give the record it already has."""
    world.result = reading(FOUND.model_copy(update={"client": client}))
    return str((await world.upload(data=pdf(client))).json()["id"])


async def test_every_status_finds_its_records_and_no_others(world: World) -> None:
    """The filter goes by the status that is shown: of the offer, or without one of the record."""
    offers: dict[str, str] = {}
    for status in OfferStatus:  # locked and incomplete: offers from before CR 1
        offers[status.value] = await another(world, status.value)
        async with world.sessions() as s:
            await s.execute(
                update(ProjectOffer)
                .where(ProjectOffer.pre_project_id == offers[status.value])
                .values(status=status.value)
            )
            await s.commit()
    new = await by_hand(world, "New AG")
    won = await by_hand(world, "Won AG", status="Won")

    for who in ("am", "manager", "admin"):
        for status, record_id in offers.items():
            found = await world.get(f"?offer_status={status}", who)
            assert [(i["id"], i["offer_status"]) for i in found["items"]] == [(record_id, status)]
            assert found["total"] == 1
        none = await world.get("?without_offer=true", who)
        assert ([i["id"] for i in none["items"]], none["total"]) == ([won, new], 2)
        # Every record with an offer has the picklist status New too: none of them is found by it.
        assert [
            i["id"] for i in (await world.get("?without_offer=true&status=New", who))["items"]
        ] == [new]
        assert (await world.get("", who))["total"] == len(offers) + 2
    assert (await world.get("?status=New"))["total"] == len(offers) + 1  # as before


async def test_filter_search_and_pages_go_together(world: World) -> None:
    for n in range(5):
        await another(world, f"Acme {n}")
    await another(world, "Borealis")
    for n in range(3):
        await by_hand(world, f"Acme bare {n}")

    seen: list[str] = []
    for page in (1, 2, 3):
        found = await world.get(f"?offer_status=draft&q=acme&page_size=2&page={page}")
        assert found["total"] == 5
        seen += [i["client_name"] for i in found["items"]]
    assert sorted(seen) == [f"Acme {n}" for n in range(5)]
    last = await world.get("?without_offer=true&status=New&q=acme&page_size=2&page=2")
    assert (last["total"], len(last["items"])) == (3, 1)
    assert (await world.get("?offer_status=sent&q=acme"))["total"] == 0


async def test_an_unsent_offer_counts_as_none_for_the_pm(world: World) -> None:
    unsent = await another(world, "Unsent")
    async with world.sessions() as s:
        await s.execute(update(PreProject).values(project_manager_id=world.ids["pm"]))
        await s.commit()
    delivered = await sent(world)
    await by_hand(world, "Not theirs AG")

    assert (await world.get("?offer_status=draft", "pm"))["total"] == 0
    none = await world.get("?without_offer=true", "pm")
    assert [(i["id"], i["offer_status"], i["offer"]) for i in none["items"]] == [
        (unsent, None, None)
    ]
    found = await world.get("?offer_status=sent", "pm")
    assert [i["id"] for i in found["items"]] == [delivered.id]
    assert (await world.get("", "pm"))["total"] == 2
