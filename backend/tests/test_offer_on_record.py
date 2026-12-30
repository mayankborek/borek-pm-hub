"""`POST /pre-projects/{id}/offer/from-file` (CR 1): the offer of a Pre-Project that is there
already, made by hand or by Borek Pitch. The extraction service is mocked:
nothing here reaches OpenAI."""

# ruff: noqa: F811

import asyncio
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import inspect, select, update

from app.core import storage
from app.preprojects.ai_extract import OfferReadError, OfferReadFailure
from app.preprojects.models import (
    OfferStatus,
    PreProject,
    PreProjectDocument,
    ProjectOffer,
    ProjectOfferVersion,
)
from app.preprojects.schemas import OfferExtraction
from app.projects.models import Project
from tests.test_auth import HEADER
from tests.test_from_offer import API, World, _older, pdf, reading, world  # noqa: F401
from tests.test_offer_assignment import client_of, warned
from tests.test_offer_editing import BUILD, CONCEPT, DESIGN, FOUND, GAPS, GO_LIVE, MISSING, Draft
from tests.test_offer_sending import code, send

Sent = httpx.Response


async def record(world: World, **more: Any) -> str:
    made = await world.client.post(
        API,
        headers={HEADER: str(world.ids["manager"])},
        json={
            "client_name": "Nordwind AG",
            "contact_name": "Kim Example",
            "problem_statement": "Orders by phone",
            "account_manager_id": str(world.ids["am"]),
            "size_tier": "M",
            "status": "Qualified",
        }
        | more,
    )
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


async def add(
    world: World,
    record_id: str,
    who: str = "am",
    data: bytes | None = None,
    name: str = "Offer.pdf",
) -> Sent:
    return await world.client.post(
        f"{API}/{record_id}/offer/from-file",
        headers={HEADER: str(world.ids[who])},
        files={"file": (name, pdf() if data is None else data, "application/pdf")},
    )


async def row(world: World, record_id: str) -> dict[str, Any]:
    async with world.sessions() as s:
        found = await s.get(PreProject, uuid.UUID(record_id))
        return {c.key: getattr(found, c.key) for c in inspect(PreProject).column_attrs}


async def draft_on(world: World, record_id: str, found: OfferExtraction = FOUND) -> Draft:
    world.result = reading(found)
    assert (await add(world, record_id)).status_code == 201
    return Draft(world, record_id, (await world.offer(record_id))["version"])


@pytest.mark.parametrize("pitch", [False, True], ids=["by-hand", "borek-pitch"])
@pytest.mark.parametrize("who", ["am", "manager"])
async def test_the_offer_is_added_and_the_record_stays(world: World, who: str, pitch: bool) -> None:
    acme = await client_of(world, "Nordwind AG", "am")
    pm = str(world.ids["pm"])
    record_id = await record(
        world,
        client_organisation_id=acme,
        project_manager_id=pm,
        **({"source_ref": "pitch-77"} if pitch else {}),
    )
    kept = await world.client.post(
        f"{API}/{record_id}/documents",
        headers={HEADER: str(world.ids["manager"])},
        files={"file": ("brief.txt", b"Brief", "text/plain")},
    )
    assert kept.status_code == 201, kept.text
    before, history = await row(world, record_id), await world.audit()
    assert (await world.get(f"/{record_id}/offer", who))["can_add"] is True

    seen: list[Any] = []

    async def while_reading() -> None:
        seen.append((await world.get(""))["items"][0])

    world.during, world.result = while_reading, reading(FOUND)
    response = await add(world, record_id, who, name="Nordwind_v1.pdf")
    assert response.status_code == 201, response.text
    answer = response.json()
    assert (answer["id"], answer["offer_status"]) == (record_id, "reading")
    assert (answer["client_name"], answer["made_from_offer"]) == ("Nordwind AG", False)
    assert (seen[0]["offer_status"], seen[0]["client_name"]) == ("reading", "Nordwind AG")

    assert await row(world, record_id) == before
    assert before["source_ref"] == ("pitch-77" if pitch else None)
    assert [await world.count(m) for m in (PreProject, ProjectOffer, PreProjectDocument)] == [1] * 3
    state = await world.get(f"/{record_id}/offer")
    offer = state["offer"]
    assert (offer["status"], offer["current_version"], state["can_add"]) == ("draft", 1, False)
    assert [p["name"] for p in offer["draft"]["phases"]] == ["Design", "Build"]
    # The known client is kept, and the difference is said.
    assert offer["draft"]["client"] == "Nordwind AG"
    assert offer["reading"]["client"] == "Acme GmbH"
    assert "“Acme GmbH”" in warned(offer)["client_differs"]
    assert offer["can_send"] is True

    version = await world.version()
    assert OfferExtraction.model_validate(version.extraction) == FOUND
    assert storage.path_for(version.storage_key or "").read_bytes() == pdf()
    events = await world.audit()
    assert {e.id for e in history} <= {e.id for e in events}
    added = [e for e in events if e.id not in {h.id for h in history}]
    assert [e.action for e in added if e.action.startswith("offer.")] == [
        "offer.uploaded",
        "offer.read",
    ]
    assert {e.actor_id for e in added if e.action.startswith("offer.")} == {world.ids[who]}


async def test_who_may_upload(world: World, tmp_path: Path) -> None:
    record_id = await record(world, project_manager_id=str(world.ids["pm"]))
    for who in ("pm", "admin", "dev"):
        assert (await add(world, record_id, who)).status_code == 403
    for who in ("pm", "admin"):
        assert (await world.get(f"/{record_id}/offer", who))["can_add"] is False
    assert (await add(world, str(uuid.uuid4()))).status_code == 404
    assert (await add(world, record_id, name="offer.docx")).status_code == 415
    assert (await add(world, record_id, data=b"")).status_code == 422
    assert (await world.count(ProjectOffer), list(tmp_path.iterdir()), world.calls) == (0, [], [])


async def test_repeated_and_simultaneous_uploads(world: World, tmp_path: Path) -> None:
    record_id = await record(world)
    world.during = lambda: asyncio.sleep(0.3)
    same = await asyncio.gather(
        *(add(world, record_id, who) for who in ("am", "manager", "am", "manager"))
    )
    assert sorted(a.status_code for a in same) == [200, 200, 200, 201]
    assert {a.json()["id"] for a in same} == {record_id}
    assert (await add(world, record_id)).status_code == 200  # also once it is a draft
    assert (len(world.calls), len(list(tmp_path.iterdir()))) == (1, 1)
    # The same file on the overview finds this offer too, instead of making another record.
    uploader = str((await world.version()).created_by)
    again = await world.upload(next(n for n, i in world.ids.items() if str(i) == uploader))
    assert (again.status_code, again.json()["id"]) == (200, record_id)

    other = await record(world, client_name="Two offers")
    different = await asyncio.gather(*(add(world, other, data=pdf(f"No. {i}")) for i in range(3)))
    assert sorted(a.status_code for a in different) == [201, 409, 409]
    refused = next(a for a in different if a.status_code == 409)
    assert code(refused) == (409, "OFFER_EXISTS")
    assert (await world.offer(other))["current_version"] == 1


async def test_the_form_and_a_file_at_the_same_moment(world: World) -> None:
    record_id = await record(world)
    form = {
        "project_name": "Portal",
        "project_code": "POR",
        "team": [str(world.ids["dev"])],
        "phases": [{k: v for k, v in DESIGN.items() if k != "saved_index"}],
        "milestones": [{k: v for k, v in CONCEPT.items() if k != "saved_index"}],
    }
    by_form = world.client.put(
        f"{API}/{record_id}/offer",
        headers={HEADER: str(world.ids["manager"])},
        json={"form": form},
    )
    answers = await asyncio.gather(by_form, add(world, record_id))
    assert sorted(a.status_code for a in answers)[1] == 409, [a.text for a in answers]
    assert (await world.count(ProjectOffer), await world.count(ProjectOfferVersion)) == (1, 1)


async def test_a_failure_is_repeated_or_gets_another_file(world: World, tmp_path: Path) -> None:
    record_id = await record(world)
    before = await row(world, record_id)
    world.result = OfferReadError(OfferReadFailure.UNREADABLE)
    assert (await add(world, record_id)).status_code == 201
    state = await world.get(f"/{record_id}/offer")
    assert (state["offer"]["status"], state["can_add"]) == ("failed", True)
    assert (await world.get(f"/{record_id}/offer", "admin"))["can_add"] is False
    listed = (await world.get(""))["items"][0]
    assert (listed["client_name"], listed["made_from_offer"]) == ("Nordwind AG", False)

    # Somebody else repeats it: read once more, still one version.
    assert (await add(world, record_id, "manager")).status_code == 200
    assert ((await world.offer(record_id))["current_version"], len(world.calls)) == (1, 2)
    # On the overview the same person's file belongs to this record as well, which stays the same.
    assert (await world.upload()).json()["id"] == record_id

    world.result = reading(FOUND)
    better = await add(world, record_id, "manager", data=pdf("Readable"), name="Scan2.pdf")
    assert better.status_code == 200, better.text
    offer = await world.offer(record_id)
    assert (offer["status"], offer["current_version"]) == ("draft", 2)
    assert [v["file_name"] for v in offer["versions"]] == ["Scan2.pdf", "Offer.pdf"]
    assert offer["draft"]["client"] == "Nordwind AG"
    assert await row(world, record_id) == before
    assert len(list(tmp_path.iterdir())) == 2
    old = await world.client.get(
        f"/api/v1/offers/{offer['id']}/versions/1/file", headers={HEADER: str(world.ids["am"])}
    )
    assert old.content == pdf()
    reads = [e for e in await world.audit() if e.action == "offer.read"]
    assert [e.actor_id for e in reads] == [world.ids["manager"]]  # whose file it is


async def test_an_interrupted_reading_can_be_repeated(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_id = await record(world)

    async def server_stops(*_: Any) -> None: ...

    with monkeypatch.context() as m:
        m.setattr("app.preprojects.offer_reading.read_in_background", server_stops)
        assert (await add(world, record_id)).status_code == 201
    await _older(world)
    assert (await add(world, record_id)).status_code == 200
    assert (await world.offer(record_id))["status"] == "draft"


async def test_a_database_failure_leaves_nothing(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_id = await record(world)

    async def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("no database")

    with monkeypatch.context() as m:
        m.setattr("app.preprojects.service._commit", broken)
        with pytest.raises(RuntimeError):
            await add(world, record_id)
    assert (await world.count(ProjectOffer), list(tmp_path.iterdir())) == (0, [])
    assert (await add(world, record_id)).status_code == 201


@pytest.mark.parametrize("status", [s for s in OfferStatus if s != OfferStatus.FAILED])
async def test_an_offer_is_never_replaced(
    world: World, tmp_path: Path, status: OfferStatus
) -> None:
    record_id = await record(world)
    await draft_on(world, record_id)
    async with world.sessions() as s:
        await s.execute(update(ProjectOffer).values(status=status.value))
        await s.commit()
    before, calls = (await world.version()).form, len(world.calls)
    refused = await add(world, record_id, "manager", data=pdf("Another"))
    final = status in (OfferStatus.LOCKED, OfferStatus.SENT, OfferStatus.ACCEPTED)
    assert code(refused) == (409, "OFFER_LOCKED" if final else "OFFER_EXISTS")
    assert (await world.version()).form == before
    async with world.sessions() as s:
        assert await s.scalar(select(ProjectOffer.status)) == status.value
    assert (len(world.calls), len(list(tmp_path.iterdir()))) == (calls, 1)


async def test_edit_send_and_accept_work_as_for_every_offer(world: World) -> None:
    record_id = await record(world, source_ref="pitch-1")
    draft = await draft_on(world, record_id, GAPS)
    # Incomplete is fine from AI and refused when saved by hand; the client was known before.
    assert (await world.offer(record_id))["can_send"] is False
    assert await draft.refused(summary="x") == MISSING
    offer = await draft.save(
        project_name="Portal", phases=[DESIGN, BUILD], milestones=[CONCEPT, GO_LIVE], client=None
    )
    assert (await row(world, record_id))["client_name"] == "Nordwind AG"  # not the file's name
    offer = await draft.save(client="Nordwind Holding AG")  # changed on purpose
    assert (await row(world, record_id))["client_name"] == "Nordwind Holding AG"
    assert offer["send_check"]["ready"] is True

    sent = await send(draft)
    assert sent.status_code == 200, sent.text
    accepted = await world.client.post(
        f"{API}/{record_id}/offer/accept",
        headers={HEADER: str(world.ids["pm"])},
        json={"version": sent.json()["offer"]["version"]},
    )
    assert accepted.status_code == 201, accepted.text
    after = await row(world, record_id)
    assert (str(after["project_id"]), after["source_ref"]) == (
        accepted.json()["project_id"],
        "pitch-1",
    )
    assert (await world.count(PreProject), await world.count(Project)) == (1, 1)
    assert code(await add(world, record_id)) == (409, "OFFER_LOCKED")
