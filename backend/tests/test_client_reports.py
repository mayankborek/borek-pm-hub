"""Clients generate and send their own reports (final changes, section 5): the five types from the
data the client may see, drafts private to their author, sending to the project team."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.change_requests.models import ChangeRequest
from app.common.enums import GlobalRole
from app.notifications.models import Notification
from app.registers.models import RegisterItem
from app.reporting.models import StatusReport
from tests.conftest import make_task, make_user
from tests.test_acceptance_defects import pdf_text
from tests.test_auth import build_app, client_for
from tests.test_milestones import World, call, day, milestone, ok, phase
from tests.test_pm_role_rest import world as world  # the fixture

PERIOD = {"period_start": day(-60), "period_end": day(120)}
SETTINGS: dict[str, dict[str, Any]] = {
    "tasks": {"kind": "tasks", **PERIOD},
    "milestones": {"kind": "milestones", **PERIOD},
    "change_requests": {"kind": "change_requests", **PERIOD},
    "project_status": {"kind": "project_status"},
    "other": {"kind": "other", "title": "Our view", "summary": "We are happy so far."},
}
SECRETS = (
    "Hidden milestone",
    "Hidden phase",
    "Secret risk",
    "37 hours",
    "Internal reason",
    "Major",
)


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


def own(w: World) -> str:
    return f"/client/projects/{w.project.id}/own-reports"


def team(w: World) -> str:
    return f"/projects/{w.project.id}/reports"


async def make(client: httpx.AsyncClient, w: World, kind: str = "project_status") -> dict[str, Any]:
    return await ok(client, w.contact, "POST", own(w), SETTINGS[kind])


async def send(
    client: httpx.AsyncClient, w: World, report: dict[str, Any], *audiences: str
) -> dict[str, Any]:
    body = {"version": report["version"], "audiences": list(audiences)}
    return await ok(client, w.contact, "POST", f"{own(w)}/{report['id']}/share", body)


async def fill(client: httpx.AsyncClient, session: AsyncSession, w: World) -> None:
    """Data the client may see next to data they may not."""
    shown = await phase(client, w, "Build", -30, 30, client_visible=True)
    hidden = await phase(client, w, "Hidden phase", -30, 30)
    await milestone(client, w, "Shown milestone", 10, phase_id=shown["id"], client_visible=True)
    await milestone(client, w, "Hidden milestone", 5, phase_id=hidden["id"])
    await milestone(client, w, "Hidden milestone two", 6, phase_id=shown["id"])
    await make_task(session, w.project, w.pm.id, title="Payment page", assignee_id=w.dev.id)
    session.add_all(
        [
            ChangeRequest(
                project_id=w.project.id,
                code="CR-01",
                title="Add Apple Pay",
                description="Please",
                status="approved",
                size="major",
                review_started_at=datetime.now(UTC),
                submitted_by=w.contact.id,
                impact_schedule_value=3,
                impact_schedule_unit="days",
                impact_effort_value=37,
                impact_effort_unit="hours",
                decided_by=w.pm.id,
                decided_at=datetime.now(UTC),
            ),
            RegisterItem(
                project_id=w.project.id,
                kind="risk",
                code="R-01",
                title="Secret risk",
                probability="high",
                impact="high",
                status="open",
                created_by=w.pm.id,
            ),
            StatusReport(
                project_id=w.project.id,
                rag="amber",
                summary="Published words",
                report_date=datetime.now(UTC).date(),
                state="published",
                published_at=datetime.now(UTC),
                published_by=w.pm.id,
                created_by=w.pm.id,
            ),
            StatusReport(
                project_id=w.project.id,
                rag="red",
                summary="Internal reason",
                report_date=datetime.now(UTC).date(),
                state="draft",
                created_by=w.pm.id,
            ),
        ]
    )
    await session.flush()


@pytest.mark.parametrize("kind", SETTINGS)
async def test_a_client_generates_downloads_and_sends_every_type_without_internal_data(
    client: httpx.AsyncClient, session: AsyncSession, world: World, kind: str
) -> None:
    w = world
    await fill(client, session, w)

    report = await make(client, w, kind)
    sent = await send(client, w, report, "project_manager")
    pdf = await call(client, w.contact, "GET", f"{own(w)}/{report['id']}/pdf")
    for_pm = await ok(client, w.pm, "GET", f"{team(w)}/{report['id']}")
    pm_pdf = await call(client, w.pm, "GET", f"{team(w)}/{report['id']}/pdf")

    assert (report["kind"], report["shared_with"], report["from_client"]) == (kind, [], True)
    assert sent["shared_with"] == ["project_manager"]
    assert (pdf.status_code, pm_pdf.status_code) == (200, 200)
    everything = [str(report), str(for_pm), pdf_text(pdf.content), pdf_text(pm_pdf.content)]
    for secret in SECRETS:
        assert not any(secret in text for text in everything), secret


async def test_the_task_report_has_the_same_list_as_the_pms(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    await fill(client, session, w)

    mine = await make(client, w, "tasks")
    pms = await ok(client, w.pm, "POST", team(w), SETTINGS["tasks"])

    assert mine["content"].pop("document") is None  # the Borek page is the team's
    assert pms["content"].pop("document")
    assert mine["content"] == pms["content"]
    assert mine["content"]["tables"][0]["rows"][0][2] == "Mia Chen"


async def test_the_other_types_show_what_the_portal_shows(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    await fill(client, session, w)

    milestones = (await make(client, w, "milestones"))["content"]
    requests = (await make(client, w, "change_requests"))["content"]["tables"][0]
    sections = {s["key"]: s for s in (await make(client, w))["content"]["sections"]}

    assert [r[0].split(" · ")[1] for t in milestones["tables"] for r in t["rows"]] == [
        "Shown milestone"
    ]
    assert [k["value"] for k in milestones["kpis"] if k["key"] == "total"] == ["1"]
    assert "Size" not in requests["columns"] and requests["rows"][0][0] == "CR-01 · Add Apple Pay"
    assert "Alex Morgan" not in str(requests["rows"])  # who at Borek decided is not shown
    assert list(sections) == ["overall", "schedule", "scope", "delivery"]
    assert sections["overall"]["status"] == "At risk"  # as published, not the internal verdict
    assert [r[0].split(" ", 1)[-1] for r in sections["schedule"]["table"]["rows"]] == [
        "Build",
        "Shown milestone",
    ]


async def test_a_milestone_hidden_later_leaves_the_clients_own_reports(
    client: httpx.AsyncClient, world: World
) -> None:
    w = world
    m = await milestone(client, w, "Later hidden", 10, client_visible=True)
    made = [await make(client, w, kind) for kind in ("milestones", "project_status")]

    await ok(
        client,
        w.pm,
        "PATCH",
        f"/projects/{w.project.id}/milestones/{m['id']}",
        {"version": m["version"], "client_visible": False},
    )

    for report in made:
        assert "Later hidden" in str(report)
        after = await ok(client, w.contact, "GET", f"{own(w)}/{report['id']}")
        pdf = await call(client, w.contact, "GET", f"{own(w)}/{report['id']}/pdf")
        assert "Later hidden" not in str(after) and "Later hidden" not in pdf_text(pdf.content)


async def test_a_draft_is_visible_to_its_author_only(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    colleague = await make_user(session, GlobalRole.CLIENT)
    colleague.organisation_id = w.contact.organisation_id
    await session.flush()
    report = await make(client, w)

    for person in (w.pm, w.am, w.manager):
        assert (await ok(client, person, "GET", team(w)))["total"] == 0
        for tail in ("", "/pdf"):
            response = await call(client, person, "GET", f"{team(w)}/{report['id']}{tail}")
            assert response.status_code == 404
    assert (await ok(client, colleague, "GET", own(w)))["items"] == []
    assert (await call(client, colleague, "GET", f"{own(w)}/{report['id']}")).status_code == 404
    assert [r["id"] for r in (await ok(client, w.contact, "GET", own(w)))["items"]] == [
        report["id"]
    ]


async def test_only_the_chosen_recipients_are_notified_and_can_open_the_report(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    people = {"project_manager": w.pm, "account_manager": w.am, "manager": w.manager}
    for role in people:
        report = await send(client, w, await make(client, w), role)
        notified = set(
            await session.scalars(
                select(Notification.recipient_id).where(Notification.entity_id == report["id"])
            )
        )
        assert notified == {people[role].id}
        for other, person in people.items():
            response = await call(client, person, "GET", f"{team(w)}/{report['id']}")
            assert response.status_code == (200 if other == role else 404), (role, other)


async def test_the_team_reads_a_clients_report_but_never_changes_it(
    client: httpx.AsyncClient, world: World
) -> None:
    w = world
    report = await send(client, w, await make(client, w), "project_manager")
    one = f"{team(w)}/{report['id']}"

    refused = [
        await call(client, w.pm, "PUT", one, {"version": 2, "kind": "project_status"}),
        await call(client, w.pm, "POST", f"{one}/share", {"version": 2, "audiences": []}),
        await call(client, w.pm, "DELETE", one),
    ]

    assert [r.json()["error"]["code"] for r in refused] == ["CLIENT_REPORT"] * 3


async def test_the_client_edits_a_draft_stops_sharing_and_deletes(
    client: httpx.AsyncClient, world: World
) -> None:
    w = world
    draft = await make(client, w)
    one = f"{own(w)}/{draft['id']}"
    edited = await ok(
        client, w.contact, "PUT", one, {"version": draft["version"], **SETTINGS["other"]}
    )
    sent = await send(client, w, edited, "manager")
    locked = await call(
        client, w.contact, "PUT", one, {"version": sent["version"], **SETTINGS["other"]}
    )
    stopped = await send(client, w, sent)
    unseen = await call(client, w.manager, "GET", f"{team(w)}/{draft['id']}")
    again = await send(client, w, stopped, "manager")
    await ok(client, w.contact, "DELETE", one)

    assert (edited["kind"], edited["title"]) == ("other", "Our view")
    assert locked.json()["error"]["code"] == "REPORT_SHARED"
    assert unseen.status_code == 404 and again["shared_with"] == ["manager"]
    assert (await call(client, w.contact, "GET", one)).status_code == 404
    assert (await call(client, w.manager, "GET", f"{team(w)}/{draft['id']}")).status_code == 404


async def test_recipients_and_filters_are_limited_to_the_project(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    await fill(client, session, w)
    options_path = f"/client/projects/{w.project.id}/report-options"
    before = await ok(client, w.contact, "GET", options_path)
    w.am.is_active = False
    await session.flush()
    after = await ok(client, w.contact, "GET", options_path)
    report = await make(client, w)
    share = f"{own(w)}/{report['id']}/share"

    nobody = await call(
        client, w.contact, "POST", share, {"version": 1, "audiences": ["account_manager"]}
    )
    to_client = await call(
        client, w.contact, "POST", share, {"version": 1, "audiences": ["client"]}
    )
    stranger = await call(
        client,
        w.contact,
        "POST",
        own(w),
        {**SETTINGS["tasks"], "filters": {"assignee_ids": [str(w.manager.id)]}},
    )
    narrowed = await ok(
        client,
        w.contact,
        "POST",
        own(w),
        {**SETTINGS["tasks"], "filters": {"assignee_ids": [str(w.dev.id)]}},
    )

    assert before["recipients"] == ["project_manager", "account_manager", "manager"]
    assert [a["name"] for a in before["assignees"]] == ["Mia Chen"]
    assert after["recipients"] == ["project_manager", "manager"]
    assert nobody.json()["error"]["code"] == "NO_RECIPIENT"
    assert (to_client.status_code, stranger.status_code) == (422, 422)
    assert narrowed["content"]["tables"][0]["total_rows"] == 1


async def test_a_client_never_reaches_another_organisations_project(
    client: httpx.AsyncClient, world: World
) -> None:
    w = world
    for project in (w.internal,):
        path = f"/client/projects/{project.id}/own-reports"
        for method, body in (("GET", None), ("POST", SETTINGS["project_status"])):
            assert (await call(client, w.contact, method, path, body)).status_code == 404
    assert (await call(client, w.pm, "GET", own(w))).status_code == 403


async def test_the_team_cannot_pick_the_project_manager_as_recipient(
    client: httpx.AsyncClient, world: World
) -> None:
    w = world
    report = await ok(client, w.pm, "POST", team(w), {"kind": "project_status"})
    response = await call(
        client,
        w.pm,
        "POST",
        f"{team(w)}/{report['id']}/share",
        {"version": 1, "audiences": ["project_manager"]},
    )
    assert response.status_code == 422  # leads read every report of the team anyway
