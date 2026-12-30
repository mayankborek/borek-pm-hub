"""CR 1: the content of an offer (AI result, draft, complete offer) and its statuses."""

# ruff: noqa: F811

import uuid
from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.preprojects.models import (
    SENT_TO_PM,
    UNFINISHED,
    OfferStatus,
    PreProject,
    ProjectOffer,
    ProjectOfferVersion,
)
from app.preprojects.schemas import (
    OfferDraft,
    OfferExtraction,
    OfferForm,
    OfferInput,
)
from app.preprojects.service import DEFAULT_VALUES
from tests.test_locked_offers import plan, put, state
from tests.test_pre_projects import World, client, world  # noqa: F401

READ: dict[str, Any] = {
    "project_name": "Acme order portal",
    "client": "Acme GmbH",
    "summary": "A portal for orders.",
    "description": "Orders come by fax today.\nThe portal replaces it.",
    "start_date": "2027-03-01",
    "end_date": "2027-07-15",
    "phases": [
        {
            "name": "Discovery",
            "start": "2027-03-01",
            "end": "2027-03-31",
            "description": "Workshops",
            "page": 12,
        },
        {"name": "Build", "start": "2027-04-01", "end": "2027-06-30", "page": 13},
    ],
    "milestones": [
        {
            "name": "Go-live",
            "due": "2027-06-28",
            "phase": "Build",
            "acceptance": "Orders arrive in the ERP",
            "page": 27,
        }
    ],
    "client_contacts": [{"name": "Kim Example", "role": "Key user"}, {"name": "Sam Example"}],
}


def test_a_full_extraction_becomes_a_draft_with_every_field() -> None:
    draft = OfferDraft.from_extraction(OfferExtraction.model_validate(READ))
    assert draft.model_dump(mode="json") == {
        "project_name": "Acme order portal",
        "client": "Acme GmbH",
        "summary": "A portal for orders.",
        "description": "Orders come by fax today.\nThe portal replaces it.",
        "start_date": "2027-03-01",
        "end_date": "2027-07-15",
        "phases": [
            {
                "name": "Discovery",
                "start_date": "2027-03-01",
                "end_date": "2027-03-31",
                "description": "Workshops",
                "page": 12,
            },
            {
                "name": "Build",
                "start_date": "2027-04-01",
                "end_date": "2027-06-30",
                "description": None,
                "page": 13,
            },
        ],
        "milestones": [
            {
                "title": "Go-live",
                "phase": "Build",
                "due_date": "2027-06-28",
                "deliverable": "Orders arrive in the ERP",
                "page": 27,
            }
        ],
        "client_contacts": [
            {"name": "Kim Example", "role": "Key user"},
            {"name": "Sam Example", "role": None},
        ],
    }
    # Complete, so it is also a valid offer to make a project from.
    assert OfferForm.model_validate(draft.model_dump()).client == "Acme GmbH"


@pytest.mark.parametrize(
    "found",
    [
        {},
        dict.fromkeys(READ),
        {"phases": "none", "milestones": {}, "client_contacts": 3, "client": ["x"], "summary": " "},
    ],
)
def test_nothing_found_stays_empty(found: dict[str, Any]) -> None:
    draft = OfferDraft.from_extraction(OfferExtraction.model_validate(found))
    assert draft.model_dump(exclude_none=True) == {
        "phases": [],
        "milestones": [],
        "client_contacts": [],
    }


def test_odd_values_are_dropped_and_never_guessed() -> None:
    found = OfferExtraction.model_validate(
        {
            "project_name": "Acme\n portal",
            "start_date": "March 2027",
            "end_date": "2027-02-30",
            "phases": [
                {"name": " ", "start": "2027-01-01"},
                {"start": "2027-01-01"},
                "Phase 3",
                {"name": "Build", "start": "01.04.2027", "end": "2027-06-30", "page": "p. 4"},
                {"name": "Test", "start": "20270701", "end": None, "page": 0},
            ],
            "milestones": [
                {"name": "Go-live", "due": "week 26", "phase": "build", "page": True},
                {"name": "Sign-off", "phase": "Handover"},
            ],
            "client_contacts": [{"role": "Key user"}, {"name": "Kim\nExample", "role": 7}],
            "budget": 100,
        }
    )
    draft = OfferDraft.from_extraction(found)
    assert draft.project_name == "Acme portal"
    assert [(p.name, p.start_date, str(p.end_date), p.page) for p in draft.phases] == [
        ("Build", None, "2027-06-30", None),
        ("Test", None, "None", None),
    ]
    # An unknown phase is no phase; the spelling is the phase's own.
    assert [(m.title, m.due_date, m.phase, m.page) for m in draft.milestones] == [
        ("Go-live", None, "Build", None),
        ("Sign-off", None, None, None),
    ]
    assert [(c.name, c.role) for c in draft.client_contacts] == [("Kim Example", None)]
    # The project's dates come from the phases; the original keeps what the offer said: nothing.
    assert (draft.start_date, str(draft.end_date)) == (None, "2027-06-30")
    assert (found.start_date, found.end_date) == (None, None)
    with pytest.raises(ValidationError):  # not complete yet: no dates
        OfferForm.model_validate(draft.model_dump())


def test_rows_stored_before_are_still_read() -> None:
    before_0049 = {
        "client": "Acme",
        "summary": None,
        "scope": "All",
        "phases": [],
        "milestones": [],
    }
    assert OfferForm.model_validate(before_0049).project_code is None
    locked = {"client": "Acme GmbH"} | plan()
    form = OfferForm.model_validate(locked)
    assert (form.phases[0].page, form.description, form.client_contacts) == (None, None, [])
    # The extraction column of uploaded offers has the names of the form.
    old = OfferExtraction.model_validate(locked)
    assert [(p.name, str(p.start)) for p in old.phases][0] == ("Discovery", "2027-03-01")
    first = old.milestones[0]
    assert (first.name, str(first.due), first.acceptance) == (
        "Kick-off done",
        "2027-03-05",
        "Minutes",
    )


def test_saving_with_the_form_takes_the_new_item_fields_but_does_not_need_them() -> None:
    form = plan() | {"team": [str(uuid.uuid4())]}
    OfferInput.model_validate(form)
    # The dialog sends back the items it got from `read-file`, with every field.
    form["phases"][0] |= {"description": None, "page": None}
    form["milestones"][0] |= {"page": 3}
    assert OfferInput.model_validate(form).milestones[0].page == 3
    for bad in ({"page": 0}, {"start_date": None}, {"other": 1}):
        with pytest.raises(ValidationError):
            OfferInput.model_validate(form | {"phases": [form["phases"][0] | bad]})


def test_offer_statuses_are_not_pre_project_statuses() -> None:
    assert {s.value for s in OfferStatus} == {
        "reading", "failed", "draft", "locked", "sent", "accepted", "incomplete",
    }  # fmt: skip
    assert not UNFINISHED & SENT_TO_PM
    administrative = {v.lower() for values in DEFAULT_VALUES.values() for v in values}
    assert not administrative & {s.value for s in OfferStatus}


@pytest.mark.parametrize("status", sorted(UNFINISHED))
async def test_an_unfinished_offer_is_shown_to_the_account_manager_and_not_to_the_pm(
    client: httpx.AsyncClient, world: World, session: AsyncSession, status: str
) -> None:
    record = await session.scalar(
        select(PreProject).where(PreProject.id == uuid.UUID(world.record["id"]))
    )
    assert record is not None
    before = record.status
    offer = ProjectOffer(
        pre_project_id=record.id, status=status, current_version=1, created_by=world.am.id
    )
    session.add(offer)
    await session.flush()
    draft = OfferDraft(client="Acme GmbH", phases=[{"name": "Build", "page": 4}])  # type: ignore[list-item]
    session.add(
        ProjectOfferVersion(
            offer_id=offer.id,
            number=1,
            source="uploaded",
            file_name="offer.pdf",
            form=draft.model_dump(mode="json") if status == "draft" else None,
            created_by=world.am.id,
        )
    )
    await session.commit()

    seen = await state(client, world, world.am)
    assert (seen["offer"]["status"], seen["offer"]["form"]) == (status, None)
    assert (seen["can_add"], seen["offer"]["can_send"], seen["offer"]["can_accept"]) == (False,) * 3
    if status == "draft":
        assert seen["offer"]["draft"]["phases"][0]["start_date"] is None
        assert seen["offer"]["draft"]["phases"][0]["page"] == 4
    else:
        assert seen["offer"]["draft"] is None
    pm = await state(client, world, world.pm)
    assert (pm["offer"], pm["not_sent"], pm["missing"]) == (None, True, False)
    await session.refresh(record)
    assert record.status == before


async def test_a_locked_offer_is_stored_so_that_the_previous_backend_can_read_it(
    client: httpx.AsyncClient, world: World, session: AsyncSession
) -> None:
    saved = await put(client, world, world.am, plan(world.dev))
    assert saved.status_code == 200, saved.text
    assert (saved.json()["offer"]["status"], saved.json()["offer"]["draft"]) == ("locked", None)
    stored = await session.scalar(select(ProjectOfferVersion.form))
    assert stored is not None
    assert set(stored) == {
        "client", "project_name", "project_code", "team",
        "summary", "scope", "phases", "milestones",
    }  # fmt: skip
    assert set(stored["phases"][0]) == {"name", "start_date", "end_date"}
    assert set(stored["milestones"][0]) == {"title", "phase", "due_date", "deliverable"}
    assert OfferForm.model_validate(stored).model_dump(mode="json") == saved.json()["offer"]["form"]
