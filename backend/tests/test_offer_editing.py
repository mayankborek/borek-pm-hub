"""`PATCH /pre-projects/{id}/offer` (CR 1): the draft is edited and checked before it is sent.
The extraction service is mocked: nothing here reaches OpenAI."""

# ruff: noqa: F811

import asyncio
from typing import Any

import httpx
import pytest
from sqlalchemy import update

from app.core import storage
from app.preprojects import offer_editing
from app.preprojects.ai_extract import OfferReadError, OfferReadFailure
from app.preprojects.models import OfferStatus, ProjectOffer
from app.preprojects.schemas import OfferDraft, OfferExtraction, OfferForm
from tests.test_auth import HEADER
from tests.test_from_offer import API, World, pdf, reading, world  # noqa: F401

FOUND = OfferExtraction.model_validate(
    {
        "project_name": "Acme order portal",
        "client": "Acme GmbH",
        "phases": [
            {"name": "Design", "start": "2027-03-01", "end": "2027-03-31", "page": 3},
            {"name": "Build", "start": "2027-04-01", "end": "2027-06-30", "page": 4},
        ],
        "milestones": [
            {"name": "Concept", "due": "2027-03-31", "phase": "Design", "page": 5},
            {
                "name": "Go-live",
                "due": "2027-06-30",
                "phase": "Build",
                "acceptance": "Live",
                "page": 6,
            },
        ],
        "client_contacts": [{"name": "Kim Example", "role": "Key user"}],
    }
)
DESIGN = {"saved_index": 0, "name": "Design", "start_date": "2027-03-01", "end_date": "2027-03-31"}
BUILD = {"saved_index": 1, "name": "Build", "start_date": "2027-04-01", "end_date": "2027-06-30"}
CONCEPT = {"saved_index": 0, "title": "Concept", "due_date": "2027-03-31", "phase": "Design"}
GO_LIVE = {
    "saved_index": 1,
    "title": "Go-live",
    "due_date": "2027-06-30",
    "phase": "Build",
    "deliverable": "Live",
}
PROJECT_NAME = "Add a project name."
DUE_DATE = "Every milestone needs a due date."
PHASE_DATES = "Every phase needs a start and an end date, and the end can’t be before the start."


class Draft:
    """An uploaded offer that was read."""

    def __init__(self, world: World, record_id: str, version: int) -> None:
        self.world, self.id, self.version = world, record_id, version

    async def patch(self, who: str = "am", **body: Any) -> httpx.Response:
        response = await self.world.client.patch(
            f"{API}/{self.id}/offer",
            headers={HEADER: str(self.world.ids[who])},
            json={"version": self.version} | body,
        )
        if response.status_code == 200:
            self.version = response.json()["offer"]["version"]
        return response

    async def save(self, who: str = "am", **body: Any) -> Any:
        response = await self.patch(who, **body)
        assert response.status_code == 200, response.text
        return response.json()["offer"]

    async def refused(self, **body: Any) -> dict[str, str]:
        response = await self.patch(**body)
        assert response.status_code == 422, response.text
        return {d["field"]: d["message"] for d in response.json()["error"]["details"]}


async def drafted(world: World, found: OfferExtraction = FOUND) -> Draft:
    world.result = reading(found)
    record_id = (await world.upload()).json()["id"]
    return Draft(world, record_id, (await world.offer(record_id))["version"])


def rows(offer: Any, kind: str, *names: str) -> list[tuple[Any, ...]]:
    return [tuple(row[n] for n in names) for row in offer["draft"][kind]]


def problems(offer: Any) -> dict[str, str]:
    return {i["field"]: i["message"] for i in offer["send_check"]["issues"]}


async def test_an_edit_changes_the_draft_and_nothing_else(world: World) -> None:
    draft = await drafted(world)
    before = await world.version()
    first = await world.offer(draft.id)
    assert (first["can_edit"], first["send_check"]) == (
        True,
        {"ready": True, "issues": [], "warnings": []},
    )
    assert first["versions"][0]["edited_by"] is None

    offer = await draft.save(
        "manager",
        project_name=" Acme portal ",
        client="Acme Handels GmbH",
        summary="A portal.",
        description=None,
        start_date="2027-02-01",
        client_contacts=[
            {"name": "Kim Example", "role": "Sponsor"},
            {"name": "Robin New"},
            {"name": " "},
        ],
    )
    assert offer["draft"]["project_name"] == "Acme portal"
    assert (offer["draft"]["start_date"], offer["draft"]["end_date"]) == (
        "2027-02-01",
        "2027-06-30",
    )
    assert rows(offer, "client_contacts", "name", "role") == [
        ("Kim Example", "Sponsor"),
        ("Robin New", None),
    ]
    assert offer["draft"]["phases"] == first["draft"]["phases"]  # not sent: not changed
    assert (offer["status"], offer["current_version"]) == ("draft", 1)
    assert offer["version"] == first["version"] + 1
    assert offer["versions"][0]["edited_by"]["id"] == str(world.ids["manager"])
    assert offer["versions"][0]["edited_at"] is not None
    # The overview shows the client of the offer.
    assert (await world.get(""))["items"][0]["client_name"] == "Acme Handels GmbH"

    after = await world.version()
    assert after.extraction == before.extraction and after.extraction is not None
    assert OfferExtraction.model_validate(after.extraction) == FOUND
    assert (after.storage_key, after.created_by) == (before.storage_key, before.created_by)
    assert storage.path_for(after.storage_key or "").read_bytes() == pdf()
    event = next(e for e in await world.audit() if e.action == "offer.edited")
    assert event.actor_id == world.ids["manager"]
    assert (event.before or {})["client"] == "Acme GmbH"
    assert set(event.after or {}) == {
        "project_name",
        "client",
        "summary",
        "start_date",
        "client_contacts",
    }

    # Saving what is there already is not an edit.
    same = await draft.save("am", client="Acme Handels GmbH")
    assert same["version"] == offer["version"]
    assert same["versions"][0]["edited_by"]["id"] == str(world.ids["manager"])


async def test_rows_are_added_edited_and_removed_with_their_pages(world: World) -> None:
    draft = await drafted(world)
    offer = await draft.save(
        phases=[
            BUILD | {"name": "Development", "description": "All of it"},
            {
                "saved_index": None,
                "name": "Care",
                "start_date": "2027-07-01",
                "end_date": "2027-07-31",
            },
            {"saved_index": None, "name": "  "},
        ],
        milestones=[
            {"saved_index": None, "title": "Handover", "due_date": "2027-07-31", "phase": "care"},
            {"saved_index": None, "title": " ", "deliverable": "Dropped, so it needs no date"},
            GO_LIVE | {"title": "Launch", "phase": "Development", "deliverable": "Orders arrive"},
            CONCEPT,  # its phase was removed
        ],
    )
    assert rows(offer, "phases", "name", "description", "page") == [
        ("Development", "All of it", 4),
        ("Care", None, None),
    ]
    assert rows(offer, "milestones", "title", "phase", "deliverable", "page") == [
        ("Concept", None, None, 5),
        ("Launch", "Development", "Orders arrive", 6),
        ("Handover", "Care", None, None),
    ]
    offer = await draft.save(phases=[], milestones=[], client_contacts=[])
    assert [offer["draft"][k] for k in ("phases", "milestones", "client_contacts")] == [[], [], []]
    # A page can not be made up.
    refused = await draft.refused(phases=[{"saved_index": None, "name": "X", "page": 7}])
    assert "phases.0.page" in refused


async def test_milestones_follow_their_phase(world: World) -> None:
    draft = await drafted(world)
    # Only the phases are sent, with their names swapped: every milestone stays with its phase.
    offer = await draft.save(phases=[DESIGN | {"name": "Build"}, BUILD | {"name": "Design"}])
    assert rows(offer, "milestones", "title", "phase") == [
        ("Concept", "Build"),
        ("Go-live", "Design"),
    ]
    # The milestones still say the old name of the phase that is renamed now.
    offer = await draft.save(
        phases=[DESIGN | {"name": "Analysis"}, BUILD | {"name": "Design"}],
        milestones=[CONCEPT | {"phase": "Build"}, GO_LIVE | {"phase": "Design"}],
    )
    assert rows(offer, "milestones", "title", "phase") == [
        ("Concept", "Analysis"),
        ("Go-live", "Design"),
    ]
    offer = await draft.save(phases=[BUILD | {"name": "Design"}])
    assert rows(offer, "milestones", "title", "phase") == [("Concept", None), ("Go-live", "Design")]


GAPS = OfferExtraction.model_validate(
    FOUND.model_dump(mode="json")
    | {
        "project_name": None,
        "client": None,
        "phases": [
            {"name": "Design", "start": "2027-03-01", "page": 3},
            {"name": "Build", "end": "2027-06-30", "page": 4},
        ],
        "milestones": [
            {"name": "Concept", "due": "2027-03-31", "phase": "Design", "page": 5},
            {"name": "Go-live", "phase": "Build", "acceptance": "Live", "page": 6},
        ],
    }
)
MISSING = {
    "project_name": PROJECT_NAME,
    "phases.0.end_date": PHASE_DATES,
    "phases.1.start_date": PHASE_DATES,
    "milestones.1.due_date": DUE_DATE,
}


async def test_ai_may_leave_gaps_an_edit_may_not(world: World) -> None:
    draft = await drafted(world, GAPS)
    offer = await world.offer(draft.id)
    assert (offer["status"], offer["can_edit"], offer["can_send"]) == ("draft", True, False)
    assert problems(offer) == MISSING | {"client": "Add the client."}
    assert offer["draft"]["phases"][0]["end_date"] is None  # nothing is filled in

    # The whole draft counts, whatever the edit is about, and also when it changes nothing.
    for body in ({}, {"summary": "A portal."}, {"client_contacts": []}):
        assert await draft.refused(**body) == MISSING, body
    named = {k: v for k, v in MISSING.items() if k != "project_name"}
    assert await draft.refused(project_name="Portal") == named
    # Rows are counted as sent, those of the other list as saved.
    assert await draft.refused(
        project_name="Portal", phases=[{"saved_index": None, "name": " "}, DESIGN, BUILD]
    ) == {"milestones.1.due_date": DUE_DATE}

    offer = await draft.save(
        project_name="Portal", phases=[DESIGN, BUILD], milestones=[CONCEPT, GO_LIVE]
    )
    # The client is needed for sending, not for saving.
    assert problems(offer) == {"client": "Add the client."}
    assert rows(offer, "milestones", "title", "phase", "page") == [
        ("Concept", "Design", 5),
        ("Go-live", "Build", 6),
    ]
    assert OfferExtraction.model_validate((await world.version()).extraction) == GAPS
    offer = await draft.save(client="Acme")
    assert offer["send_check"] == {"ready": True, "issues": [], "warnings": []}
    form = OfferForm.model_validate(offer["draft"])  # what is ready is a complete offer
    assert form.client == "Acme"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"project_name": None}, {"project_name": PROJECT_NAME}),
        ({"project_name": "  \t "}, {"project_name": PROJECT_NAME}),
        ({"phases": [DESIGN | {"start_date": None}, BUILD]}, {"phases.0.start_date": PHASE_DATES}),
        ({"phases": [DESIGN, BUILD | {"end_date": None}]}, {"phases.1.end_date": PHASE_DATES}),
        (
            {"phases": [DESIGN, BUILD, {"saved_index": None, "name": "Care"}]},
            {"phases.2.start_date": PHASE_DATES, "phases.2.end_date": PHASE_DATES},
        ),
        ({"milestones": [CONCEPT | {"due_date": None}]}, {"milestones.0.due_date": DUE_DATE}),
        (  # everything at once, next to what was refused before
            {
                "project_name": "",
                "phases": [DESIGN | {"end_date": "2027-02-01"}, BUILD | {"name": "design"}],
                "milestones": [CONCEPT | {"phase": "Nowhere"}, GO_LIVE | {"due_date": None}],
            },
            {
                "project_name": PROJECT_NAME,
                "phases.0.end_date": PHASE_DATES,
                "phases.1.name": "Two phases have the same name.",
                "milestones.0.phase": "Milestone “Concept”: the phase “Nowhere” is not in the "
                "list.",
                "milestones.1.due_date": DUE_DATE,
            },
        ),
    ],
)
async def test_a_refused_edit_saves_nothing(
    world: World, body: dict[str, Any], expected: dict[str, str]
) -> None:
    draft = await drafted(world)
    before, offer = await world.version(), await world.offer(draft.id)
    edits = [e.action for e in await world.audit()].count("offer.edited")
    # What would be fine alone is not saved either.
    response = await draft.patch("manager", summary="Lost", account_manager_id=None, **body)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert {d["field"]: d["message"] for d in error["details"]} == expected
    after = await world.version()
    assert (after.form, after.extraction, after.edited_by) == (before.form, before.extraction, None)
    now = await world.offer(draft.id)
    assert (now["version"], now["status"]) == (offer["version"], "draft")
    assert now["assignment"] == offer["assignment"]
    assert [e.action for e in await world.audit()].count("offer.edited") == edits == 0
    await draft.save(summary="With the version from before")


async def test_a_reversed_phase_from_ai_has_to_be_put_right(world: World) -> None:
    phases = [{"name": "Design", "start": "2027-05-01", "end": "2027-04-01"}]
    draft = await drafted(
        world, OfferExtraction.model_validate({"project_name": "Portal", "phases": phases})
    )
    assert await draft.refused(summary="x") == {"phases.0.end_date": PHASE_DATES}
    # Optional things stay optional, and warnings do not stop anything.
    offer = await draft.save(phases=[DESIGN], start_date="2027-03-10", end_date=None)
    assert [w["field"] for w in offer["send_check"]["warnings"] if "phases" in w["field"]] == [
        "phases.0.start_date"
    ]
    offer = await draft.save(phases=[], milestones=[])
    assert offer["draft"]["phases"] == offer["draft"]["milestones"] == []


async def test_contradictions_are_refused(world: World) -> None:
    draft = await drafted(world)
    assert await draft.refused(
        start_date="2027-07-01",
        phases=[DESIGN | {"end_date": "2027-02-01"}, BUILD | {"name": "design"}],
    ) == {
        "end_date": "The project can’t end before it starts.",
        "phases.0.end_date": PHASE_DATES,
        "phases.1.name": "Two phases have the same name.",
    }
    assert await draft.refused(milestones=[CONCEPT | {"phase": "Nowhere"}]) == {
        "milestones.0.phase": "Milestone “Concept”: the phase “Nowhere” is not in the list."
    }
    for body, field in (
        ({"start_date": "March 2027"}, "start_date"),
        ({"phases": [DESIGN | {"start_date": "2027-02-30"}]}, "phases.0.start_date"),
        ({"phases": [DESIGN, DESIGN | {"name": "Again"}]}, "phases.1.saved_index"),
        ({"milestones": [CONCEPT | {"saved_index": 2}]}, "milestones.0.saved_index"),
        ({"milestones": [{"title": "No index"}]}, "milestones.0.saved_index"),
        ({"phases": None}, "phases"),
        ({"status": "sent"}, "status"),
    ):
        assert field in await draft.refused(**body), body
    offer = await world.offer(draft.id)
    assert offer["version"] == draft.version and offer["draft"]["phases"][0]["page"] == 3


def test_what_ai_read_wrong_is_reported_not_refused() -> None:
    read = OfferDraft.from_extraction(
        OfferExtraction.model_validate(
            {
                "start_date": "2027-05-01",
                "end_date": "2027-04-01",
                "phases": [
                    {"name": "Build", "start": "2027-05-01", "end": "2027-04-01"},
                    {"name": "build"},
                ],
            }
        )
    )
    found = {(i.field, i.issue) for i in offer_editing.issues(read)}
    assert found == {
        ("project_name", "missing"),
        ("client", "missing"),
        ("end_date", "before_start"),
        ("phases.0.end_date", "before_start"),
        ("phases.1.start_date", "missing"),
        ("phases.1.end_date", "missing"),
        ("phases.1.name", "duplicate"),
    }


async def test_only_account_managers_and_managers_edit(world: World) -> None:
    draft = await drafted(world)
    for who in ("pm", "admin", "dev"):
        assert (await draft.patch(who, summary="x")).status_code == 403
    assert (await draft.save("manager", summary="By the Manager"))["can_edit"] is True
    seen = await world.get(f"/{draft.id}/offer", "admin")
    assert seen["offer"]["can_edit"] is False


@pytest.mark.parametrize("status", [s for s in OfferStatus if s != OfferStatus.DRAFT])
async def test_only_a_draft_can_be_edited(world: World, status: OfferStatus) -> None:
    draft = await drafted(world)
    before = (await world.version()).form
    async with world.sessions() as s:
        await s.execute(update(ProjectOffer).values(status=status.value))
        await s.commit()
    refused = await draft.patch(summary="Too late")
    unread = status in (OfferStatus.READING, OfferStatus.FAILED)
    assert (refused.status_code, refused.json()["error"]["code"]) == (
        409,
        "OFFER_NOT_READ" if unread else "OFFER_LOCKED",
    )
    assert (await world.version()).form == before


async def test_a_failed_offer_and_a_record_without_one(world: World) -> None:
    world.result = OfferReadError(OfferReadFailure.UNREADABLE)
    record_id = (await world.upload()).json()["id"]
    assert (await world.offer(record_id))["send_check"] is None
    made = await world.client.post(
        API, headers={HEADER: str(world.ids["manager"])}, json={"client_name": "By hand"}
    )
    assert made.status_code == 201
    assert (await Draft(world, made.json()["id"], 1).patch(summary="x")).status_code == 404


async def test_parallel_edits_do_not_overwrite_each_other(world: World) -> None:
    draft = await drafted(world)
    version = draft.version
    answers = await asyncio.gather(
        *(
            Draft(world, draft.id, version).patch(who, summary=f"By {who}")
            for who in ("am", "manager", "am")
        )
    )
    assert sorted(a.status_code for a in answers) == [200, 409, 409]
    saved = next(a for a in answers if a.status_code == 200).json()["offer"]
    lost = next(a for a in answers if a.status_code == 409).json()["error"]
    assert lost["code"] == "VERSION_CONFLICT"
    assert (await world.offer(draft.id))["draft"]["summary"] == saved["draft"]["summary"]
    assert (await draft.patch(summary="Old version")).status_code == 409
