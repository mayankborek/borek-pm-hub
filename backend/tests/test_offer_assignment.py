"""The client and the Account Manager of an uploaded offer, plans without phases, and warnings
about dates (CR 1, task 1.5.1). The extraction service is mocked: nothing here reaches OpenAI."""

# ruff: noqa: F811

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update

from app.common.enums import GlobalRole, OrganisationType
from app.organisations.models import Organisation, OrganisationAccountManager
from app.preprojects.models import PreProject
from app.preprojects.schemas import OfferExtraction, OfferForm
from app.projects.models import ProjectMember
from app.users.models import User
from tests.test_from_offer import World, reading, world  # noqa: F401
from tests.test_offer_editing import BUILD, CONCEPT, DESIGN, GO_LIVE, Draft, drafted


async def person(world: World, name: str, role: GlobalRole = GlobalRole.ACCOUNT_MANAGER) -> str:
    async with world.sessions() as s:
        user = User(name=name, email=f"{uuid.uuid4().hex[:8]}@test.example", global_role=role.value)
        s.add(user)
        await s.commit()
        world.ids[name] = user.id
        return str(user.id)


async def client_of(
    world: World,
    name: str,
    *managers: str,
    kind: OrganisationType = OrganisationType.CLIENT,
    archived: bool = False,
) -> str:
    async with world.sessions() as s:
        made = Organisation(
            name=name, type=kind.value, archived_at=datetime.now(UTC) if archived else None
        )
        s.add(made)
        await s.flush()
        s.add_all(
            OrganisationAccountManager(organisation_id=made.id, user_id=world.ids[m])
            for m in managers
        )
        await s.commit()
        return str(made.id)


async def from_manager(world: World) -> Draft:
    world.result = reading(OfferExtraction(client="Acme GmbH", project_name="Portal"))
    record_id = (await world.upload("manager")).json()["id"]
    return Draft(world, record_id, (await world.offer(record_id))["version"])


def warned(offer: Any) -> dict[str, str]:
    return {w["issue"]: w["message"] for w in offer["send_check"]["warnings"]}


async def rights(world: World) -> list[Any]:
    """Who follows which client, who is in which project, and how many clients there are."""
    async with world.sessions() as s:
        pairs = select(
            OrganisationAccountManager.organisation_id, OrganisationAccountManager.user_id
        )
        return [
            sorted(map(str, (await s.execute(pairs)).all())),
            await s.scalar(select(func.count(ProjectMember.id))),
            await s.scalar(select(func.count(Organisation.id))),
        ]


async def test_a_client_is_selected_and_the_name_in_the_offer_stays(world: World) -> None:
    draft = await drafted(world)
    acme = await client_of(world, "Acme", "am")
    before = await rights(world)
    offer = await world.offer(draft.id)
    assert offer["assignment"]["client_organisation"] is None
    assert offer["assignment"]["account_manager"]["id"] == str(world.ids["am"])  # the uploader
    assert offer["send_check"]["warnings"] == []  # “Acme” is only similar: nothing is matched

    offer = await draft.save(client_organisation_id=acme)
    assert offer["assignment"]["client_organisation"] == {"id": acme, "name": "Acme"}
    assert offer["assignment"]["can_assign_account_manager"] is False
    assert (offer["draft"]["client"], offer["send_check"]["warnings"]) == ("Acme GmbH", [])
    assert offer["send_check"]["ready"] is True
    assert offer["versions"][0]["edited_by"] is None  # what AI read was not edited
    record = await world.get(f"/{draft.id}")
    assert (record["client_name"], record["client_organisation_id"]) == ("Acme GmbH", acme)
    assert ((await world.version()).extraction or {})["client"] == "Acme GmbH"
    assert await rights(world) == before
    event = next(e for e in await world.audit() if e.action == "pre_project.assignment_changed")
    assert (event.actor_id, event.after) == (world.ids["am"], {"client_organisation_id": acme})

    # It is protected like every other edit, and can be taken back.
    old = Draft(world, draft.id, draft.version - 1)
    assert (await old.patch(client_organisation_id=None)).status_code == 409
    offer = await draft.save(client_organisation_id=None)
    assert offer["assignment"]["client_organisation"] is None


async def test_only_an_active_client_can_be_selected(world: World) -> None:
    draft = await drafted(world)
    for bad in (
        str(uuid.uuid4()),
        await client_of(world, "Old", archived=True),
        await client_of(world, "Borek", kind=OrganisationType.INTERNAL),
    ):
        refused = await draft.refused(client_organisation_id=bad, summary="Not saved")
        assert refused == {"client_organisation_id": "This is not an active client organisation."}
    assert (await world.offer(draft.id))["draft"]["summary"] is None
    acme = await client_of(world, "Acme", "am")
    for who in ("pm", "admin", "dev"):
        assert (await draft.patch(who, client_organisation_id=acme)).status_code == 403

    # Archived after it was selected: this has to be solved before sending.
    await draft.save(client_organisation_id=acme)
    async with world.sessions() as s:
        await s.execute(
            update(Organisation)
            .values(archived_at=datetime.now(UTC))
            .where(Organisation.id == uuid.UUID(acme))
        )
        await s.commit()
    check = (await world.offer(draft.id))["send_check"]
    assert (check["ready"], check["issues"][0]["issue"]) == (False, "unknown_client")


async def test_the_only_account_manager_of_the_client_is_suggested(world: World) -> None:
    draft = await from_manager(world)
    offer = await world.offer(
        draft.id,
    )
    assert offer["assignment"]["account_manager"] is None
    assert set(warned(offer)) == {"no_account_manager"}

    acme = await client_of(world, "Acme", "am")
    before = await rights(world)
    offer = await draft.save("manager", client_organisation_id=acme)
    assert offer["assignment"]["suggested_account_manager"]["id"] == str(world.ids["am"])
    assert offer["assignment"]["account_manager"] is None  # only suggested
    assert offer["assignment"]["can_assign_account_manager"] is True

    chosen = {"account_manager_id": str(world.ids["am"])}
    assert (await draft.patch("am", **chosen)).status_code == 403  # the Manager decides
    offer = await draft.save("manager", **chosen)
    assert offer["assignment"]["account_manager"]["id"] == str(world.ids["am"])
    assert offer["assignment"]["suggested_account_manager"] is None
    assert offer["send_check"]["warnings"] == []
    assert await rights(world) == before


async def test_the_manager_chooses_between_several(world: World) -> None:
    ann, bo = await person(world, "Ann"), await person(world, "Bo")
    away = await person(world, "Away")
    async with world.sessions() as s:
        await s.execute(update(User).values(is_active=False).where(User.id == uuid.UUID(away)))
        await s.commit()
    acme = await client_of(world, "Acme", "Ann", "Bo", "Away")
    draft = await from_manager(world)
    offer = await draft.save("manager", client_organisation_id=acme)
    assert [p["name"] for p in offer["assignment"]["client_account_managers"]] == ["Ann", "Bo"]
    assert offer["assignment"]["suggested_account_manager"] is None
    assert warned(offer)["no_account_manager"].startswith("This client has several")
    assert offer["send_check"]["ready"] is True

    offer = await draft.save("manager", account_manager_id=bo)
    assert (offer["assignment"]["account_manager"]["id"], warned(offer)) == (bo, {})
    for bad in (away, str(world.ids["pm"]), str(uuid.uuid4())):
        response = await draft.patch("manager", account_manager_id=bad)
        assert response.status_code == 422
    assert ann != bo


async def test_conflicts_are_reported_and_nothing_is_changed(world: World) -> None:
    await person(world, "Ann")
    other = await client_of(world, "Acme GmbH", "Ann")
    draft = await drafted(world)
    before = await rights(world)
    # Accepting would use the client of the same name; that is said before, not decided.
    offer = await world.offer(draft.id)
    assert set(warned(offer)) == {"client_exists"}
    assert offer["assignment"]["client_organisation"] is None

    offer = await draft.save(client_organisation_id=other)
    assert offer["assignment"]["account_manager"]["id"] == str(world.ids["am"])  # still
    assert offer["assignment"]["suggested_account_manager"] is None
    assert "will not see the project" in warned(offer)["not_their_client"]
    assert offer["send_check"]["ready"] is True
    async with world.sessions() as s:
        await s.execute(update(User).values(is_active=False).where(User.id == world.ids["am"]))
        await s.commit()
    offer = await world.get(f"/{draft.id}/offer", "manager")
    assert set(warned(offer["offer"])) == {"inactive_account_manager"}
    assert await rights(world) == before
    assert await world.count(PreProject) == 1


async def test_an_archived_client_of_the_same_name_is_reported(world: World) -> None:
    await client_of(world, "acme gmbh", archived=True)
    draft = await drafted(world)
    assert set(warned(await world.offer(draft.id))) == {"client_archived"}


async def test_an_offer_without_phases_and_milestones_is_ready(world: World) -> None:
    draft = await drafted(world)
    offer = await draft.save(phases=[], milestones=[])
    assert offer["send_check"] == {"ready": True, "issues": [], "warnings": []}
    assert (offer["draft"]["phases"], offer["draft"]["milestones"]) == ([], [])
    OfferForm.model_validate(offer["draft"])


async def test_dates_outside_the_project_are_a_warning(world: World) -> None:
    draft = await drafted(world)
    offer = await draft.save(
        start_date="2027-03-15",
        end_date="2027-06-15",
        phases=[DESIGN, BUILD],
        milestones=[CONCEPT, GO_LIVE],
    )
    check = offer["send_check"]
    assert (check["ready"], check["issues"]) == (True, [])
    assert [(w["field"], w["issue"]) for w in check["warnings"]] == [
        ("phases.0.start_date", "outside_project"),
        ("phases.1.end_date", "outside_project"),
        ("milestones.1.due_date", "outside_project"),
    ]
    assert offer["draft"]["phases"][0]["start_date"] == "2027-03-01"  # as it was
    assert offer["draft"]["start_date"] == "2027-03-15"

    # Only one end of the period is known.
    offer = await draft.save(start_date=None)
    assert [w["field"] for w in offer["send_check"]["warnings"]] == [
        "phases.1.end_date",
        "milestones.1.due_date",
    ]
    offer = await draft.save(end_date=None)
    assert offer["send_check"]["warnings"] == []
    # Reversed and invalid dates are still refused.
    assert "end_date" in await draft.refused(start_date="2027-06-01", end_date="2027-05-01")
    assert "end_date" in await draft.refused(end_date="2027-02-30")
