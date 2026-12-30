"""Regression tests for the UI acceptance findings (BF-AT-01 ... BF-AT-19, 15.12.2026).

Each test reproduces the defect first seen in the browser, through the API the browser uses:
client project access (01), hidden milestones and staff details in client reports and their
PDFs (02, 14), the one progress rule in Project Health (03, 04, 11), the Backlog import (07),
Task and Milestone report content (08, 09), the Active projects counter (10), hidden phases (13)
and the single Labels column of the exports (17).
"""

import io
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest_asyncio
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole
from app.notifications.models import Notification
from app.projects.models import Project
from tests.conftest import make_project, make_task, make_user
from tests.test_auth import HEADER, build_app, client_for
from tests.test_milestones import World, call, day, milestone, ok, phase
from tests.test_milestones import world as world  # the fixture, with its Acme client contact

TODAY = datetime.now(UTC).date()


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


def pdf_text(data: bytes) -> str:
    """The text of every page on one line (a long cell wraps in the PDF)."""
    return " ".join(
        " ".join(page.extract_text().split()) for page in PdfReader(io.BytesIO(data)).pages
    )


async def sibling(session: AsyncSession, w: World, code: str, same_org: bool) -> Project:
    """Another external project: of the client's organisation, or of someone else's."""
    project = await make_project(session, w.pm.id, code)
    project.project_type = "external"
    project.client_organisation_id = (
        w.contact.organisation_id if same_org else w.other.client_organisation_id
    )
    await session.flush()
    return project


# --- BF-AT-01: a client reaches the projects of their own organisation, never another's --------
# (decision 16.12.2026: organisation-wide access stays; per-project assignment is not required)


async def test_a_client_sees_the_projects_of_their_organisation_and_no_other(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    same_org = await sibling(session, w, "DEL", same_org=True)
    foreign = await sibling(session, w, "FOR", same_org=False)

    portal = await ok(client, w.contact, "GET", "/client/portal")
    reached = {}
    for name, project in (("own", w.project), ("same org", same_org), ("other org", foreign)):
        for tail in ("", "/roadmap", "/change-requests", "/shared-reports"):
            reached[name, tail] = (
                await call(client, w.contact, "GET", f"/client/projects/{project.id}{tail}")
            ).status_code

    assert [p["code"] for p in portal["projects"]] == ["DEL", "WEB"]
    assert all(code == 200 for (name, _), code in reached.items() if name != "other org")
    assert all(code == 404 for (name, _), code in reached.items() if name == "other org")


async def test_a_client_gets_no_notifications_of_another_organisations_project(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    foreign = await sibling(session, w, "FOR", same_org=False)
    for project in (w.project, foreign):
        session.add(
            Notification(
                recipient_id=w.contact.id,
                type="project_report.shared",
                setting="reports",
                project_id=project.id,
                entity_type="project_report",
                entity_id=project.id,
                params={},
            )
        )
    await session.flush()

    found = await ok(client, w.contact, "GET", "/me/notifications")

    assert [n["project"]["code"] for n in found["items"]] == ["WEB"]


async def test_the_client_api_is_not_the_staff_api(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    other_project = await sibling(session, w, "DEL", same_org=True)

    for project in (w.project, other_project):
        for path in ("", "/tasks", "/milestones", "/reports", "/task-stats"):
            response = await call(client, w.contact, "GET", f"/projects/{project.id}{path}")
            assert response.status_code in (403, 404), (project.code, path, response.status_code)


# --- BF-AT-02 / BF-AT-13 / BF-AT-14: what a shared report may show a client ---------------------


async def shared_report(
    client: httpx.AsyncClient, w: World, kind: str, audiences: list[str] | None = None
) -> dict[str, Any]:
    body = {
        "kind": kind,
        "period_kind": "custom",
        "period_start": day(-60),
        "period_end": day(120),
    }
    report = await ok(client, w.pm, "POST", f"/projects/{w.project.id}/reports", body)
    return await ok(
        client,
        w.pm,
        "POST",
        f"/projects/{w.project.id}/reports/{report['id']}/share",
        {"version": report["version"], "audiences": audiences or ["client"]},
    )


async def client_report(client: httpx.AsyncClient, w: World, report_id: str) -> dict[str, Any]:
    path = f"/client/projects/{w.project.id}/shared-reports/{report_id}"
    return await ok(client, w.contact, "GET", path)


async def client_pdf(client: httpx.AsyncClient, w: World, report_id: str) -> str:
    path = f"/client/projects/{w.project.id}/shared-reports/{report_id}/pdf"
    response = await call(client, w.contact, "GET", path)
    assert response.status_code == 200
    return pdf_text(response.content)


def milestone_rows(content: dict[str, Any]) -> list[list[str]]:
    return [row for table in content["tables"] for row in table["rows"]]


async def test_a_shared_milestone_report_hides_hidden_milestones_and_phases(
    client: httpx.AsyncClient, world: World
) -> None:
    w = world
    shown = await phase(client, w, "Foundation", -30, 30, client_visible=True)
    secret = await phase(client, w, "Internal preparation", -30, 30)
    await milestone(
        client, w, "Technical foundation", 10, phase_id=shown["id"], client_visible=True
    )
    await milestone(client, w, "Internal audit preparation", 12, phase_id=secret["id"])
    await milestone(client, w, "Hidden but in a shown phase", 14, phase_id=shown["id"])
    await milestone(
        client, w, "Visible under a hidden phase", 16, phase_id=secret["id"], client_visible=True
    )
    report = await shared_report(client, w, "milestones")

    staff = await ok(client, w.pm, "GET", f"/projects/{w.project.id}/reports/{report['id']}")
    seen = await client_report(client, w, report["id"])
    text = await client_pdf(client, w, report["id"])

    # Staff keep every phase and milestone; the stored report is not rewritten.
    assert {"Internal audit preparation", "Hidden but in a shown phase"} <= {
        r[0].split(" · ", 1)[1] for r in milestone_rows(staff["content"])
    }
    # The client reads only what is visible to them now, with neutral grouping.
    names = [r[0].split(" · ", 1)[1] for r in milestone_rows(seen["content"])]
    assert sorted(names) == ["Technical foundation", "Visible under a hidden phase"]
    headings = [t["heading"] for t in seen["content"]["tables"]]
    assert not any("Internal preparation" in h for h in headings)
    assert "Milestones" in headings
    assert [k["value"] for k in seen["content"]["kpis"] if k["key"] == "total"] == ["2"]
    for leaked in ("Internal audit", "Internal preparation", "Hidden but in a shown"):
        assert leaked not in text
        assert leaked not in str(seen)
    assert "Technical foundation" in text


async def test_visibility_is_read_when_the_client_reads_not_when_the_report_was_made(
    client: httpx.AsyncClient, world: World
) -> None:
    w = world
    first = await milestone(client, w, "Later hidden", 10, client_visible=True)
    report = await shared_report(client, w, "milestones")
    before = await client_report(client, w, report["id"])

    await ok(
        client,
        w.pm,
        "PATCH",
        f"/projects/{w.project.id}/milestones/{first['id']}",
        {"version": first["version"], "client_visible": False},
    )
    after = await client_report(client, w, report["id"])
    text = await client_pdf(client, w, report["id"])

    assert len(milestone_rows(before["content"])) == 1
    assert milestone_rows(after["content"]) == []
    assert "Later hidden" not in text and "Later hidden" not in str(after)


async def test_a_shared_task_report_shows_the_client_the_task_list(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    w.dev.name = "Mia Chen"
    await make_task(
        session, w.project, w.pm.id, title="Rotate the credentials", assignee_id=w.dev.id
    )
    await make_task(session, w.project, w.pm.id, status="Done", title="Payment page")
    report = await shared_report(client, w, "tasks")

    staff = await ok(client, w.pm, "GET", f"/projects/{w.project.id}/reports/{report['id']}")
    seen = await client_report(client, w, report["id"])
    text = await client_pdf(client, w, report["id"])

    # The same list as the team's, with status and assignee (final changes, section 5; it
    # replaces the counts-only view of BF-AT-14).
    assert seen["content"].pop("document") is None  # the Borek page is the team's
    assert staff["content"].pop("document")
    assert seen["content"] == staff["content"]
    for shown in ("Rotate the credentials", "Payment page", "Mia Chen"):
        assert shown in text
        assert shown in str(seen)


# --- BF-AT-08 / BF-AT-09: the Task and Milestone reports carry the required data ----------------


async def test_the_task_report_has_priority_and_the_overdue_count(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    await make_task(session, w.project, w.pm.id, title="Late one", due_date=TODAY - timedelta(2))
    await make_task(
        session, w.project, w.pm.id, status="Done", title="Done late", due_date=TODAY - timedelta(5)
    )
    await make_task(session, w.project, w.pm.id, title="Later", due_date=TODAY + timedelta(5))
    body = {
        "kind": "tasks",
        "period_kind": "custom",
        "period_start": day(-30),
        "period_end": day(30),
    }

    report = await ok(client, w.pm, "POST", f"/projects/{w.project.id}/reports", body)
    table = report["content"]["tables"][0]
    kpis = {k["key"]: k["value"] for k in report["content"]["kpis"]}

    assert table["columns"] == ["Task", "Status", "Assignee", "Priority", "Due"]
    assert {row[3] for row in table["rows"]} <= {"Highest", "High", "Medium", "Low", "Lowest"}
    assert (kpis["total"], kpis["completed"], kpis["remaining"], kpis["overdue"]) == (
        "3",
        "1",
        "2",
        "1",
    )
    pdf = await call(client, w.pm, "GET", f"/projects/{w.project.id}/reports/{report['id']}/pdf")
    assert "PRIORITY" in pdf_text(pdf.content).upper()


async def test_the_milestone_report_groups_by_phase_and_uses_the_roadmap_words(
    client: httpx.AsyncClient, world: World
) -> None:
    w = world
    design = await phase(client, w, "Design", -30, -1)
    build = await phase(client, w, "Build", 0, 60)
    await milestone(
        client, w, "Design signed off", -10, phase_id=design["id"], deliverable="UI kit"
    )
    await milestone(client, w, "Alpha", 20, phase_id=build["id"])
    await milestone(client, w, "Loose", 25)
    body = {
        "kind": "milestones",
        "period_kind": "custom",
        "period_start": day(-60),
        "period_end": day(90),
    }

    report = await ok(client, w.pm, "POST", f"/projects/{w.project.id}/reports", body)
    roadmap = await ok(client, w.pm, "GET", f"/projects/{w.project.id}/roadmap")
    tables = report["content"]["tables"]
    rows = {r[0].split(" · ", 1)[1]: r for t in tables for r in t["rows"]}

    assert [t["heading"].split(" · ")[0] for t in tables] == [
        "Design",
        "Build",
        "Milestones without a phase",
    ]
    assert "Deliverable" in tables[0]["columns"]
    assert rows["Design signed off"][1] == "Late" and rows["Design signed off"][5] == "UI kit"
    assert rows["Alpha"][1] == "Ahead" and rows["Loose"][1] == "Ahead"
    assert [m["name"] for p in roadmap["phases"] for m in p["milestones"]] == [
        "Design signed off",
        "Alpha",
    ]


# --- BF-AT-03 / BF-AT-04 / BF-AT-11: one progress rule everywhere ------------------------------


async def test_progress_falls_back_to_tasks_in_every_view_when_there_are_no_milestones(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    for n in range(5):
        await make_task(session, w.project, w.pm.id, status="Done" if n == 0 else "To do")
    pid = w.project.id

    stats = await ok(client, w.pm, "GET", f"/projects/{pid}/task-stats")
    health = await ok(client, w.pm, "GET", f"/projects/{pid}/health-report")
    manager = await make_user(session, GlobalRole.MANAGER)
    portfolio = await ok(client, manager, "GET", "/portfolio-health")
    roadmap = await ok(client, w.pm, "GET", f"/projects/{pid}/roadmap")
    card = await ok(client, manager, "GET", "/portfolio?page_size=50")
    seen = await ok(client, w.contact, "GET", f"/client/projects/{pid}/roadmap")

    assert stats["overall_progress"] == 20
    assert health["schedule"]["overall_progress"] == 20
    schedule = next(s for s in health["sections"] if s["key"] == "schedule")
    assert {f["label"]: f["value"] for f in schedule["facts"]}["Overall progress"] == "20%"
    assert next(p for p in portfolio["projects"] if p["code"] == "WEB")["progress"] == 20
    assert roadmap["overall_progress"] == 20 and seen["overall_progress"] == 20
    assert next(p for p in card["items"] if p["code"] == "WEB")["overall_progress"] == 20


async def test_progress_with_milestones_and_without_anything(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    empty = await ok(client, w.pm, "GET", f"/projects/{w.project.id}/health-report")
    await milestone(client, w, "Only one", 10)
    without_tasks = await ok(client, w.pm, "GET", f"/projects/{w.project.id}/health-report")
    # Progress counts every task of the project, linked to a milestone or not.
    await make_task(session, w.project, w.pm.id, status="Done")
    await make_task(session, w.project, w.pm.id)
    withs = await ok(client, w.pm, "GET", f"/projects/{w.project.id}/health-report")

    assert empty["schedule"]["overall_progress"] is None
    assert without_tasks["schedule"]["overall_progress"] is None
    assert withs["schedule"]["overall_progress"] == 50


async def test_the_health_screen_and_its_pdf_draw_the_same_sections(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    await make_task(session, w.project, w.pm.id, status="Done")
    await make_task(session, w.project, w.pm.id)

    health = await ok(client, w.pm, "GET", f"/projects/{w.project.id}/health-report")
    response = await call(client, w.pm, "GET", f"/projects/{w.project.id}/health-report/pdf")
    text = pdf_text(response.content).upper()

    assert [s["key"] for s in health["sections"]] == [
        "overall",
        "schedule",
        "scope",
        "delivery",
        "risks",
        "client",
    ]
    for section in health["sections"]:
        assert section["title"].upper() in text
        for fact in section["facts"]:
            assert fact["label"].upper() in text
    assert "COMPLETED" in text and "1 OF 2" in text
    assert "50%" in text  # Overall progress: 1 of 2 tasks, the same number as the screen


async def test_the_manager_dashboard_counts_active_projects_and_shows_both_progress_values(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    manager = await make_user(session, GlobalRole.MANAGER)
    planned = await make_project(session, w.pm.id, "PLN")
    planned.status = "planned"
    w.project.status = "active"
    await session.flush()

    dashboard = await ok(client, manager, "GET", "/manager/dashboard")
    cards = await ok(client, manager, "GET", "/portfolio?stage=active&page_size=50")

    assert dashboard["kpis"]["active_projects"] == 1  # WEB; the planned PLN is not delivery yet
    one = next(p for p in cards["items"] if p["code"] == "WEB")
    assert {"overall_progress", "progress"} <= set(one)  # the dynamic and the published value


# --- BF-AT-07 / BF-AT-17: Backlog import and the export columns --------------------------------


async def test_imported_tasks_land_in_backlog(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    w = world
    csv_file = (
        "Summary;Description;Priority;Due date\n"
        "Import me;From a file;high;2027-01-20\n"
        "Second;;;\n"
        ";no title;;\n"
    )

    response = await client.post(
        f"/api/v1/projects/{w.project.id}/tasks/import",
        params={"dry_run": "false"},
        headers={HEADER: str(w.pm.id)},
        files={"file": ("tasks.csv", csv_file.encode(), "text/csv")},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == 2 and len(body["failures"]) == 1
    tasks = await ok(client, w.pm, "GET", f"/projects/{w.project.id}/tasks?page_size=50")
    assert {t["status"]["name"] for t in tasks["items"]} == {"Backlog"}
    imported = next(t for t in tasks["items"] if t["title"] == "Import me")
    assert imported["priority"] == "high" and imported["due_date"] == "2027-01-20"
    assert response.json()["unknown_statuses"] == {}
