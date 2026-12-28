"""Change requests of client projects (Final Changes 6): the Account Manager assesses, the client
approves, and only that approval moves a milestone. Internal projects: test_change_requests.py.
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.access_policy.models import ProjectPermissionSetting
from app.audit.models import AuditEvent
from app.change_requests.models import ChangeRequest
from app.common.enums import GlobalRole
from app.core.database import get_session
from app.notifications import events
from app.notifications.models import Notification
from app.organisations.models import Organisation, OrganisationAccountManager
from app.project_reports.content import change_requests_content
from app.projects.models import Project, ProjectMember
from app.users.models import User
from scripts.check_account_managers import clients_without_account_manager
from tests.conftest import make_user
from tests.test_auth import build_app, client_for
from tests.test_change_requests import (
    IMPACT,
    World,
    call,
    client,
    client_crs,
    crs,
    day,
    inside,
    milestone,
    ok,
    raise_move,
    review,
    world,
)

__all__ = ["client", "inside", "world"]  # fixtures

Json = dict[str, Any]


class Setup:
    """A client project with a request, its people, and people of another client."""

    w: World
    manager: User
    other_am: User
    colleague: User  # same client
    stranger: User  # another client


@pytest_asyncio.fixture
async def s(client: httpx.AsyncClient, session: AsyncSession, world: World) -> Setup:
    found = Setup()
    found.w = world
    found.manager = await make_user(session, GlobalRole.MANAGER, email="boss@borek.example")
    found.other_am = await make_user(session, GlobalRole.ACCOUNT_MANAGER, email="am2@b.example")
    found.colleague = await make_user(session, GlobalRole.CLIENT, email="kim@acme.example")
    found.colleague.organisation_id = world.project.client_organisation_id
    found.stranger = await make_user(session, GlobalRole.CLIENT, email="sam@globex.example")
    found.stranger.organisation_id = world.other.client_organisation_id
    session.add(
        OrganisationAccountManager(
            organisation_id=world.other.client_organisation_id, user_id=found.other_am.id
        )
    )
    await session.commit()
    return found


def staff(w: World, cr: Json, tail: str = "") -> str:
    return f"{crs(w)}/{cr['id']}{tail}"


def portal(w: World, cr: Json, tail: str = "") -> str:
    return f"{client_crs(w)}/{cr['id']}{tail}"


async def assess(client: httpx.AsyncClient, w: World, cr: Json, **changes: Any) -> Json:
    current = await ok(client, w.am, "GET", staff(w, cr))
    result: Json = await ok(
        client,
        w.am,
        "PATCH",
        staff(w, cr),
        {"version": current["version"], **IMPACT, **changes},
    )
    return result


async def send(client: httpx.AsyncClient, w: World, cr: Json) -> Json:
    """Raised -> reviewed, assessed and sent to the client."""
    await review(client, w, cr["id"])
    assessed = await assess(client, w, cr)
    result: Json = await ok(
        client, w.am, "POST", staff(w, cr, "/send-to-client"), {"version": assessed["version"]}
    )
    return result


async def answer(
    client: httpx.AsyncClient, user: User, w: World, cr: Json, decision: str, **extra: Any
) -> httpx.Response:
    body = {"version": cr["version"], "decision": decision, **extra}
    return await call(client, user, "POST", portal(w, cr, "/decision"), body)


def code(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


async def awaiting(client: httpx.AsyncClient, user: User) -> int:
    body = await ok(client, user, "GET", "/client/portal")
    total: int = body["kpis"]["awaiting_input"]
    assert total == sum(p["awaiting_input"] for p in body["projects"])
    return total


async def date_of(client: httpx.AsyncClient, w: World) -> tuple[str, str | None]:
    m = await milestone(client, w, w.shown)
    return m["due_date"], m["original_due_date"]


# --- the whole way ------------------------------------------------------------------------------


async def test_the_date_moves_only_when_the_client_approves(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    w, unmoved = s.w, (day(5), None)
    raised = await raise_move(client, w, 19)
    assert await date_of(client, w) == unmoved
    started = await review(client, w, raised["id"])
    assert started["status"] == "in_review"
    assert await date_of(client, w) == unmoved
    assessed = await assess(client, w, raised)
    assert await date_of(client, w) == unmoved
    sent = await ok(
        client, w.am, "POST", staff(w, raised, "/send-to-client"), {"version": assessed["version"]}
    )
    assert (sent["status"], sent["sent_to_client_at"] is not None) == ("waiting_for_client", True)
    assert await date_of(client, w) == unmoved

    seen = await ok(client, w.contact, "GET", portal(w, raised))
    assert (seen["impact_schedule_value"], seen["impact_schedule_unit"]) == (14, "days")
    assert (seen["requested_date"], seen["impact_scope"]) == (day(19), "Two more review rounds")
    response = await answer(client, w.contact, w, seen, "approved", note="Go ahead")

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"
    assert await date_of(client, w) == (day(19), day(5))
    final = await ok(client, w.pm, "GET", staff(w, raised))
    assert final["decided_by"]["id"] == str(w.contact.id)
    assert final["decided_at"] is not None and final["decision_note"] == "Go ahead"
    trail = {
        e.action: e
        for e in await session.scalars(select(AuditEvent))
        if "change_request" in e.action
    }
    assert set(trail) == {
        "change_request.submitted",
        "change_request.review_started",
        "change_request.updated",
        "change_request.sent_to_client",
        "change_request.approved",
    }
    sent_as = trail["change_request.sent_to_client"].after or {}
    assert (sent_as["schedule"], sent_as["effort"]) == ("14 days", "5 days")
    assert (sent_as["from"], sent_as["to"]) == (day(5), day(19))
    approved = trail["change_request.approved"]
    assert approved.actor_id == w.contact.id
    assert (approved.after or {})["moved"] == {"milestone": "M-01", "from": day(5), "to": day(19)}


async def test_declining_keeps_the_date_and_the_note_is_optional(
    client: httpx.AsyncClient, s: Setup
) -> None:
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))

    declined = await answer(client, s.colleague, w, sent, "declined")

    assert declined.status_code == 200, declined.text
    assert (declined.json()["status"], declined.json()["decision_note"]) == ("declined", None)
    assert await date_of(client, w) == (day(5), None)


async def test_a_request_without_a_milestone(client: httpx.AsyncClient, s: Setup) -> None:
    raised = await ok(
        client, s.w.contact, "POST", client_crs(s.w), {"title": "New page", "description": "x"}
    )
    sent = await send(client, s.w, raised)
    assert (await answer(client, s.w.contact, s.w, sent, "approved")).status_code == 200
    assert await date_of(client, s.w) == (day(5), None)


# --- transitions --------------------------------------------------------------------------------


async def test_steps_cannot_be_skipped_or_repeated(client: httpx.AsyncClient, s: Setup) -> None:
    w = s.w
    raised = await raise_move(client, w, 19)

    # pending: nothing but starting the review
    v = {"version": raised["version"]}
    edit = await call(client, w.am, "PATCH", staff(w, raised), {**v, "impact_scope": "x"})
    early = await call(client, w.am, "POST", staff(w, raised, "/send-to-client"), v)
    assert code(edit) == code(early) == (409, "REVIEW_NOT_STARTED")
    for decision in ("approved", "declined"):
        refused = await answer(client, w.contact, w, raised, decision)
        assert code(refused) == (409, "NOT_WAITING_FOR_CLIENT")

    # in review: the client still can not decide, and the Account Manager can not for them
    started = await review(client, w, raised["id"])
    assert code(await answer(client, w.contact, w, started, "approved")) == (
        409,
        "NOT_WAITING_FOR_CLIENT",
    )
    body = {"version": started["version"], "decision": "approved"}
    assert code(await call(client, w.am, "POST", staff(w, raised, "/decision"), body)) == (
        409,
        "CLIENT_DECIDES",
    )

    # sent: the assessment is frozen
    assessed = await assess(client, w, raised)
    v = {"version": assessed["version"]}
    sent = await ok(client, w.am, "POST", staff(w, raised, "/send-to-client"), v)
    v = {"version": sent["version"]}
    for change in ({"impact_scope": "Less"}, {"requested_date": day(40)}, {"size": "minor"}):
        frozen = await call(client, w.am, "PATCH", staff(w, raised), {**v, **change})
        assert code(frozen) == (409, "WAITING_FOR_CLIENT")
    again = await call(client, w.am, "POST", staff(w, raised, "/send-to-client"), v)
    assert code(again) == (409, "WAITING_FOR_CLIENT")
    restart = await call(client, w.am, "POST", staff(w, raised, "/start-review"), v)
    assert code(restart) == (409, "NOT_PENDING")
    body = {**v, "decision": "approved"}
    bypass = await call(client, w.am, "POST", staff(w, raised, "/decision"), body)
    assert code(bypass) == (409, "CLIENT_DECIDES")
    other_version = await answer(client, w.contact, w, assessed, "approved")
    assert code(other_version) == (409, "VERSION_CONFLICT")  # only what was sent

    # decided: final, also for the other answer
    done = (await answer(client, w.contact, w, sent, "approved")).json()
    for decision in ("approved", "declined"):
        repeated = await answer(client, s.colleague, w, done, decision)
        assert code(repeated) == (409, "CHANGE_REQUEST_CLOSED")
    late = await call(
        client, w.am, "POST", staff(w, raised, "/send-to-client"), {"version": done["version"]}
    )
    assert code(late) == (409, "CHANGE_REQUEST_CLOSED")
    assert await date_of(client, w) == (day(19), day(5))
    # the size may still be set after the decision, as before
    sized = await ok(
        client,
        w.am,
        "PATCH",
        staff(w, raised),
        {"version": done["version"], "size": "major"},
    )
    assert sized["size"] == "major"


async def test_what_must_be_filled_in_before_sending(client: httpx.AsyncClient, s: Setup) -> None:
    w = s.w
    raised = await raise_move(client, w, 19)
    current = await review(client, w, raised["id"])

    async def problems() -> set[tuple[str, str]]:
        now = await ok(client, w.am, "GET", staff(w, raised))
        response = await call(
            client, w.am, "POST", staff(w, raised, "/send-to-client"), {"version": now["version"]}
        )
        assert response.status_code == 422, response.text
        return {(d["field"], d["issue"]) for d in response.json()["error"]["details"]}

    assert await problems() == {
        ("impact_schedule_value", "required"),
        ("impact_effort_value", "required"),
        ("impact_scope", "required"),
    }
    await assess(client, w, raised, impact_scope=None)
    assert await problems() == {("impact_scope", "required")}
    await assess(client, w, raised, requested_date=None)  # a move that would not move anything
    assert await problems() == {("requested_date", "needs_new_date")}
    await assess(client, w, raised, requested_date=day(19), impact_schedule_value=0)
    assert await problems() == {("requested_date", "date_without_impact")}
    await assess(client, w, raised, milestone_id=w.hidden["id"], requested_date=day(19))
    assert await problems() == {("milestone_id", "milestone_not_open")}
    foreign = await ok(
        client,
        w.pm,
        "POST",
        f"/projects/{w.other.id}/milestones",
        {"name": "Theirs", "due_date": day(4), "client_visible": True},
    )
    now = await ok(client, w.am, "GET", staff(w, raised))
    body = {"version": now["version"], "milestone_id": foreign["id"]}
    wrong_project = await call(client, w.am, "PATCH", staff(w, raised), body)
    assert wrong_project.json()["error"]["details"][0]["issue"] == "unknown_milestone"
    # the client's own words stay theirs
    body = {"version": now["version"], "title": "Something else"}
    reworded = await call(client, w.am, "PATCH", staff(w, raised), body)
    assert reworded.json()["error"]["details"][0]["issue"] == "not_editable"
    assert current["title"] == now["title"]


# --- who ----------------------------------------------------------------------------------------


async def test_only_the_clients_own_account_manager_reviews(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    w = s.w
    raised = await raise_move(client, w, 19)
    # neither leading the project nor an administrator's switch changes that
    session.add(
        ProjectMember(project_id=w.project.id, user_id=s.manager.id, project_role="project_lead")
    )
    for user in (w.pm, s.manager):
        session.add(
            ProjectPermissionSetting(
                project_id=w.project.id,
                user_id=user.id,
                permission="approve_decline_change_requests",
                enabled=True,
            )
        )
    await session.commit()

    async def refused(user: User, version: int) -> set[int]:
        v = {"version": version}
        answers = [
            await call(client, user, "POST", staff(w, raised, "/start-review"), v),
            await call(client, user, "PATCH", staff(w, raised), {**v, "impact_scope": "x"}),
            await call(client, user, "PATCH", staff(w, raised), {**v, "size": "minor"}),
            await call(client, user, "POST", staff(w, raised, "/send-to-client"), v),
            *[
                await call(
                    client, user, "POST", staff(w, raised, "/decision"), {**v, "decision": d}
                )
                for d in ("approved", "declined")
            ],
            await answer(client, user, w, {**raised, **v}, "approved"),  # the client's route
        ]
        return {a.status_code for a in answers}

    for user in (w.pm, s.manager, w.dev):
        assert await refused(user, raised["version"]) == {403}
    assert await refused(s.other_am, raised["version"]) == {404, 403}  # 403: the client's route
    sent = await send(client, w, raised)
    for user in (w.pm, s.manager, w.dev):
        assert await refused(user, sent["version"]) == {403}
    for user in (w.pm, s.manager):  # they read and comment
        assert (await ok(client, user, "GET", staff(w, raised)))["impact_effort_value"] == 5
        await ok(client, user, "POST", staff(w, raised, "/comments"), {"body": "Noted"})
    assert await date_of(client, w) == (day(5), None)


async def test_only_the_projects_client_decides(client: httpx.AsyncClient, s: Setup) -> None:
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))
    body = {"version": sent["version"], "decision": "approved"}

    stranger = await answer(client, s.stranger, w, sent, "approved")
    # through the stranger's own project, and by the right client through a wrong project
    through_own = await call(
        client,
        s.stranger,
        "POST",
        f"/client/projects/{w.other.id}/change-requests/{sent['id']}/decision",
        body,
    )
    wrong_project = await call(
        client,
        w.contact,
        "POST",
        f"/client/projects/{w.other.id}/change-requests/{sent['id']}/decision",
        body,
    )
    own_am = await answer(client, w.am, w, sent, "approved")

    assert stranger.status_code == through_own.status_code == wrong_project.status_code == 404
    assert own_am.status_code == 403
    assert (await ok(client, w.pm, "GET", staff(w, sent)))["status"] == "waiting_for_client"


# --- what the client reads ----------------------------------------------------------------------


async def test_the_client_never_reads_effort_nor_a_draft_assessment(
    client: httpx.AsyncClient, s: Setup
) -> None:
    w = s.w
    raised = await raise_move(client, w, 19)

    async def everything(cr: Json) -> list[Any]:
        return [
            await ok(client, w.contact, "GET", path)
            for path in (
                portal(w, cr),
                client_crs(w),
                f"/client/projects/{w.project.id}",
                f"/client/projects/{w.project.id}/roadmap",
                "/client/portal",
                "/me/notifications",
            )
        ]

    await review(client, w, raised["id"])
    await assess(client, w, raised, impact_effort_value=7331)
    draft = await everything(raised)
    assert draft[0]["impact_schedule_value"] is draft[0]["impact_scope"] is None
    assert "Two more review rounds" not in str(draft)

    now = await ok(client, w.am, "GET", staff(w, raised))
    sent = await ok(
        client, w.am, "POST", staff(w, raised, "/send-to-client"), {"version": now["version"]}
    )
    waiting = await everything(raised)
    assert waiting[0]["impact_scope"] == "Two more review rounds"
    assert waiting[4]["updates"][0]["status"] == "waiting_for_client"
    decided = await answer(client, w.contact, w, sent, "approved")
    for body in (*draft, *waiting, decided.json(), *await everything(raised)):
        assert "7331" not in str(body) and "effort" not in str(body)


async def test_the_clients_own_date_is_kept_and_a_proposed_one_is_not_shown_early(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    w = s.w
    raised = await raise_move(client, w, 19)
    page = f"/client/projects/{w.project.id}"

    async def shown() -> set[str | None]:
        """The new date on every page of the client that has one."""
        detail = await ok(client, w.contact, "GET", page)
        roadmap = await ok(client, w.contact, "GET", f"{page}/roadmap")
        stones = [m for p in roadmap["phases"] for m in p["milestones"]]
        stones += roadmap["unphased_milestones"]
        return {
            (await ok(client, w.contact, "GET", portal(w, raised)))["requested_date"],
            (await ok(client, w.contact, "GET", client_crs(w)))["items"][0]["requested_date"],
            *(m["requested_date"] for m in detail["milestones"] if m["id"] == w.shown["id"]),
            *(m["requested_date"] for m in stones if m["id"] == w.shown["id"]),
        }

    assert await shown() == {day(19)}
    await review(client, w, raised["id"])
    now = await assess(client, w, raised, requested_date=day(33))
    # Staff tell the two apart, the client reads only their own, also after a second change.
    assert (now["requested_date"], now["client_requested_date"]) == (day(33), day(19))
    assert now["client_milestone"]["id"] == w.shown["id"]
    assert await shown() == {day(19)}
    now = await assess(client, w, raised, requested_date=day(40))
    assert now["client_requested_date"] == day(19)
    # Neither when the milestone is cleared.
    await assess(client, w, raised, requested_date=None, milestone_id=None)
    assert await shown() == {day(19)}
    now = await assess(client, w, raised, requested_date=day(33), milestone_id=w.shown["id"])

    await ok(client, w.am, "POST", staff(w, raised, "/send-to-client"), {"version": now["version"]})
    assert await shown() == {day(33)}
    sent = await ok(client, w.contact, "GET", portal(w, raised))
    assert sent["client_requested_date"] == day(19)
    assert sent["assessed_due_date"] == w.shown["due_date"]
    assert (await answer(client, w.contact, w, sent, "approved")).status_code == 200
    assert (await date_of(client, w))[0] == day(33)


async def test_a_review_started_before_the_dates_were_kept_hides_the_unknown_one(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    """Nobody knows whose date it is, so the client reads none until the assessment is sent."""
    w = s.w
    raised = await raise_move(client, w, 19)
    await review(client, w, raised["id"])
    await session.execute(
        update(ChangeRequest).values(client_milestone_id=None, client_requested_date=None)
    )
    await session.commit()
    seen = await ok(client, w.contact, "GET", portal(w, raised))
    assert seen["requested_date"] is seen["client_requested_date"] is None
    assert (await ok(client, w.am, "GET", staff(w, raised)))["requested_date"] == day(19)
    now = await assess(client, w, raised)
    await ok(client, w.am, "POST", staff(w, raised, "/send-to-client"), {"version": now["version"]})
    seen = await ok(client, w.contact, "GET", portal(w, raised))
    assert seen["requested_date"] == day(19)


async def test_a_report_shows_the_impact_once_it_was_sent(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    w = s.w
    raised = await raise_move(client, w, 19)
    await review(client, w, raised["id"])
    now = await assess(client, w, raised)
    on = datetime.now(UTC).date()

    async def impact() -> str:
        session.expunge_all()  # read it again
        found = await change_requests_content(session, w.project.id, on, on)
        return found.tables[0].rows[0][5]

    assert await impact() == "Not assessed"
    await ok(client, w.am, "POST", staff(w, raised, "/send-to-client"), {"version": now["version"]})
    assert "14" in await impact()


async def test_the_release_check_lists_clients_without_an_account_manager(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    w = s.w
    await raise_move(client, w, 19)
    second = await raise_move(client, w, 20)
    await review(client, w, second["id"])
    assert await clients_without_account_manager(session) == []
    am = await session.get_one(User, w.am.id)
    am.is_active = False  # an account that can not sign in can not assess
    await session.commit()
    project = await session.get_one(Project, w.project.id)
    rows = await clients_without_account_manager(session)
    assert [tuple(row)[1:] for row in rows if row[1] == project.code] == [
        (project.code, project.name, project.status, 1, 1)
    ]
    project.status = "completed"
    await session.commit()
    assert project.code not in [row[1] for row in await clients_without_account_manager(session)]


async def test_awaiting_your_input_counts_waiting_requests(
    client: httpx.AsyncClient, s: Setup
) -> None:
    w = s.w
    requirement = await ok(
        client,
        w.pm,
        "POST",
        f"/projects/{w.project.id}/requirements",
        {"title": "Sign-in", "description": "x", "acceptance_criteria": ["Works"]},
    )
    await ok(
        client,
        w.pm,
        "POST",
        f"/projects/{w.project.id}/requirements/{requirement['id']}/publish",
        {"version": 1},
    )
    first, second = await raise_move(client, w, 19), await raise_move(client, w, 26)
    await review(client, w, first["id"])
    assert await awaiting(client, w.contact) == 1  # the requirement
    first_sent = await ok(
        client,
        w.am,
        "POST",
        staff(w, first, "/send-to-client"),
        {"version": (await assess(client, w, first))["version"]},
    )
    second_sent = await send(client, w, second)
    assert await awaiting(client, w.contact) == 3
    assert await awaiting(client, s.stranger) == 0

    await answer(client, w.contact, w, first_sent, "declined")
    assert await awaiting(client, w.contact) == 2
    await answer(client, w.contact, w, second_sent, "approved")
    assert await awaiting(client, w.contact) == 1


async def test_staff_views_count_a_waiting_request_as_open(
    client: httpx.AsyncClient, s: Setup
) -> None:
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))
    listed = await ok(client, s.manager, "GET", "/change-requests?status=waiting_for_client")
    assert [i["id"] for i in listed["items"]] == [sent["id"]]
    assert (listed["counts"]["waiting_for_client"], listed["waiting"]) == (1, 1)
    m = await milestone(client, w, w.shown)
    assert (m["requested_date"], m["change_request_code"]) == (day(19), "CR-01")
    report = await ok(
        client,
        w.pm,
        "POST",
        f"/projects/{w.project.id}/reports",
        {
            "kind": "change_requests",
            "period_start": day(-3),
            "period_end": day(3),
            "filters": {"request_statuses": ["waiting_for_client"]},
        },
    )
    assert "Waiting for client" in str(report)


# --- the milestone ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "change", [{"due_date": day(9)}, {"done": True}, {"client_visible": False}, None]
)
async def test_a_changed_milestone_refuses_the_approval(
    client: httpx.AsyncClient, s: Setup, change: Json | None
) -> None:
    """The assessment was made for another state of the milestone (None = archived)."""
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))
    path = f"/projects/{w.project.id}/milestones/{w.shown['id']}"
    if change is None:
        await ok(client, w.pm, "DELETE", path)
    else:
        await ok(client, w.pm, "PATCH", path, {"version": w.shown["version"], **change})
    before = None if change is None else await date_of(client, w)

    refused = await answer(client, w.contact, w, sent, "approved")

    assert code(refused) == (409, "MILESTONE_CHANGED")
    if before is not None:
        assert await date_of(client, w) == before
    # declining still works
    assert (await answer(client, w.contact, w, sent, "declined")).status_code == 200


async def test_an_unrelated_milestone_edit_does_not_block_the_approval(
    client: httpx.AsyncClient, s: Setup
) -> None:
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))
    path = f"/projects/{w.project.id}/milestones/{w.shown['id']}"
    await ok(client, w.pm, "PATCH", path, {"version": w.shown["version"], "name": "Final review"})
    assert (await answer(client, w.contact, w, sent, "approved")).status_code == 200
    assert await date_of(client, w) == (day(19), day(5))


@pytest_asyncio.fixture
async def separate(test_db_url: str) -> AsyncIterator[httpx.AsyncClient]:
    """The app with its own database connection per request, like in production."""
    engine = create_async_engine(test_db_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def own_session() -> AsyncIterator[AsyncSession]:
        async with sessions() as found:
            yield found

    async with sessions() as unused:
        app = build_app(unused)
        app.dependency_overrides[get_session] = own_session
        async with client_for(app) as http:
            yield http
    await engine.dispose()


async def test_a_failing_milestone_change_undoes_the_decision(
    client: httpx.AsyncClient,
    separate: httpx.AsyncClient,
    s: Setup,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))

    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the milestone could not be saved")

    # after the new date was set, and again after the decision was written too
    for name in ("milestone_changed", "change_request_decided"):
        with monkeypatch.context() as patch:
            patch.setattr(events, name, broken)
            failed = await answer(separate, w.contact, w, sent, "approved")
        assert failed.status_code == 500
        after = await ok(separate, w.pm, "GET", staff(w, sent))
        assert (after["status"], after["decided_at"]) == ("waiting_for_client", None)
        assert after["version"] == sent["version"]
        assert await date_of(separate, w) == (day(5), None)
    assert (await answer(separate, w.contact, w, sent, "approved")).status_code == 200
    assert await date_of(separate, w) == (day(19), day(5))


async def test_concurrent_answers_count_once(
    client: httpx.AsyncClient, separate: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))

    answers = await asyncio.gather(
        *(
            answer(separate, user, w, sent, decision)
            for user, decision in (
                (w.contact, "approved"),
                (s.colleague, "approved"),
                (w.contact, "approved"),
                (s.colleague, "declined"),
            )
        )
    )

    assert sorted(a.status_code for a in answers) == [200, 409, 409, 409]
    assert {code(a)[1] for a in answers if a.status_code == 409} == {"CHANGE_REQUEST_CLOSED"}
    winner = next(a for a in answers if a.status_code == 200).json()["status"]
    moved = (day(19), day(5)) if winner == "approved" else (day(5), None)
    assert await date_of(separate, w) == moved
    decisions = await session.scalar(
        select(func.count(AuditEvent.id)).where(
            AuditEvent.action.in_(["change_request.approved", "change_request.declined"])
        )
    )
    told = await session.scalar(
        select(func.count(Notification.id)).where(
            Notification.type == "change_request.decided", Notification.recipient_id == w.am.id
        )
    )
    assert (decisions, told) == (1, 1)


# --- internal projects and existing requests ----------------------------------------------------


async def test_an_internal_project_has_no_client_step(
    client: httpx.AsyncClient, inside: World
) -> None:
    raised = await raise_move(client, inside, 19)
    started = await review(client, inside, raised["id"])
    v = {"version": started["version"]}

    sent = await call(client, inside.pm, "POST", staff(inside, raised, "/send-to-client"), v)
    by_client = await answer(client, inside.contact, inside, started, "approved")
    by_am = await call(
        client, inside.am, "PATCH", staff(inside, raised), {**v, "impact_scope": "x"}
    )

    assert code(sent) == (409, "NOT_A_CLIENT_PROJECT")
    assert by_client.status_code == 404
    assert by_am.status_code == 403
    done = await ok(
        client,
        inside.pm,
        "POST",
        staff(inside, raised, "/decision"),
        {**v, "decision": "approved"},
    )
    assert (done["status"], done["sent_to_client_at"]) == ("approved", None)
    assert await date_of(client, inside) == (day(19), day(5))


async def test_requests_from_before_go_on_and_decided_ones_stay(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    """Rows as the old version left them: one in review with the PM's impact, one accepted."""
    w = s.w
    old: dict[str, Json] = {}
    for name in ("open", "accepted"):
        old[name] = await raise_move(client, w, 19)
        row = await session.get(ChangeRequest, old[name]["id"])
        assert row is not None
        row.status, row.review_started_at = "in_review", row.created_at
        row.impact_schedule_value, row.impact_schedule_unit = 14, "days"
        row.impact_effort_value, row.impact_effort_unit = 3, "days"
        row.impact_scope = "Assessed by the PM"
        if name == "accepted":
            row.status, row.decided_by, row.decided_at = "approved", w.pm.id, row.created_at
        await session.commit()
        await session.refresh(row)
        old[name]["version"] = row.version

    shown = await ok(client, w.contact, "GET", portal(w, old["accepted"]))
    assert (shown["status"], shown["impact_scope"]) == ("approved", "Assessed by the PM")
    assert code(await answer(client, w.contact, w, old["accepted"], "approved")) == (
        409,
        "CHANGE_REQUEST_CLOSED",
    )
    assert await date_of(client, w) == (day(5), None)  # not applied (again)

    v = {"version": old["open"]["version"]}
    sent = await ok(client, w.am, "POST", staff(w, old["open"], "/send-to-client"), v)
    assert (await answer(client, w.contact, w, sent, "approved")).status_code == 200


async def test_project_details_stay_locked_before_and_after_client_decision(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))
    new = Organisation(name="Initech", type="client")
    session.add(new)
    await session.commit()
    path = f"/projects/{w.project.id}"

    async def change(body: Json) -> httpx.Response:
        version = (await ok(client, w.pm, "GET", path))["version"]
        return await call(client, w.pm, "PATCH", path, {"version": version, **body})

    assert code(await change({"client_organisation_id": str(new.id)})) == (
        409,
        "PROJECT_DETAILS_LOCKED",
    )
    internal = await change({"type": "internal", "client_organisation_id": None})
    assert code(internal) == (409, "PROJECT_DETAILS_LOCKED")
    assert code(await change({"name": "Renamed"})) == (409, "PROJECT_DETAILS_LOCKED")
    await answer(client, w.contact, w, sent, "declined")
    assert code(await change({"client_organisation_id": str(new.id)})) == (
        409,
        "PROJECT_DETAILS_LOCKED",
    )


async def test_a_cancelled_project_takes_no_decision(
    client: httpx.AsyncClient, session: AsyncSession, s: Setup
) -> None:
    w = s.w
    sent = await send(client, w, await raise_move(client, w, 19))
    w.project.status = "cancelled"
    await session.commit()
    assert (await answer(client, w.contact, w, sent, "approved")).status_code == 409
    assert await date_of(client, w) == (day(5), None)
