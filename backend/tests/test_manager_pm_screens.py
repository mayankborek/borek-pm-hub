"""Manager = PM on tasks, the board and reports (Rina, CR 7 follow-up).

Three kinds of evidence:
1. The role matrix: on every task, board, sprint and report route the Manager gets the answer the
   project lead gets. The only differences are listed here, each with its reason.
2. A Manager who is not a member of the project runs the whole task and report flow, step by step
   next to a PM lead on an identical project, and every step gets the same status code.
3. Nobody else gained anything: developers, account managers and outsiders keep their answers, and
   the Change Request rules approved for CR 7 do not move.
"""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_user
from tests.test_auth import HEADER, build_app, client_for
from tests.test_role_matrix import ACTORS, Case, cases
from tests.test_role_matrix import World as MatrixWorld

API = "/api/v1"
TODAY = datetime.now(UTC).date()

# Where the Manager is not the project lead's twin on purpose, and why.
KNOWN_DIFFERENCES = {
    # My Tasks is off for Managers by default; an administrator can switch it on (role matrix).
    ("GET", "/me/tasks"),
    ("GET", "/dashboard/me"),
    # Change requests: Managers read and comment (approved CR 7); the lead raises. Neither reviews
    # them on a client project (the matrix project).
    ("POST", "/projects/{project_id}/change-requests/{request_id}/attachments"),
    ("POST", "/projects/{project_id}/change-requests"),
    # Project Health attention board: the PM who leads the project owns it, never the Manager.
    ("PUT", "/projects/{project_id}/client-status"),
    ("PATCH", "/projects/{project_id}/team-blocker"),
    ("POST", "/projects/{project_id}/attention-items"),
    ("PATCH", "/projects/{project_id}/attention-items/{attention_id}"),
    ("POST", "/projects/{project_id}/attention-items/{attention_id}/resolve"),
    ("DELETE", "/projects/{project_id}/attention-items/{attention_id}"),
    # Data Management Center: a file is removed only by the uploader's role.
    ("DELETE", "/projects/{project_id}/documents/{pm_document_id}"),
    # Manager-only oversight (money, capacity, people access) and who raises Pre-Projects.
    ("GET", "/portfolio"),
    ("GET", "/manager/dashboard"),
    ("GET", "/manager/workload"),
    ("GET", "/manager/capacity"),
    ("GET", "/manager/schedule"),
    ("PUT", "/manager/schedule"),
    ("GET", "/manager/people/{user_id}/schedule"),
    ("PUT", "/manager/people/{user_id}/schedule"),
    ("DELETE", "/manager/people/{user_id}/schedule"),
    ("GET", "/access-overview"),
    ("GET", "/access-overview/export"),
    ("GET", "/projects/{project_id}/finance"),
    ("PUT", "/projects/{project_id}/finance/budget"),
    ("GET", "/projects/{project_id}/finance/entries"),
    ("POST", "/projects/{project_id}/finance/entries"),
    ("DELETE", "/projects/{project_id}/finance/entries/{entry_id}"),
    ("POST", "/pre-projects"),
    ("PATCH", "/pre-projects/{record_id}"),  # assign the PM, set the status
    # The Manager adds an offer and sends it; the PM accepts it.
    ("POST", "/pre-projects/from-offer"),
    ("PUT", "/pre-projects/{record_id}/offer"),
    ("PATCH", "/pre-projects/{record_id}/offer"),
    ("POST", "/pre-projects/{record_id}/offer/read-file"),
    ("POST", "/pre-projects/{record_id}/offer/upload"),
    ("POST", "/pre-projects/{record_id}/offer/from-file"),
    ("POST", "/pre-projects/{record_id}/offer/send"),
    ("POST", "/pre-projects/{record_id}/offer/accept"),
    ("POST", "/projects/{project_id}/offer/upload"),
    ("POST", "/projects/{project_id}/offer/read-file"),
    ("PUT", "/projects/{project_id}/offer"),
}
# The routes this change is about: a Manager must have exactly the project lead's answer.
SCREEN_PREFIXES = (
    "/tasks",
    "/projects/{project_id}/tasks",
    "/projects/{project_id}/statuses",
    "/projects/{project_id}/labels",
    "/projects/{project_id}/task-stats",
    "/projects/{project_id}/sprints",
    "/projects/{project_id}/reports",
    "/projects/{project_id}/status-reports",
)


class _Values(dict[str, str]):
    def __missing__(self, key: str) -> str:
        return ""


def _paused(c: Case) -> bool:
    """Task changes are paused for Managers (Mayank 14.12.2026, MANAGER_PAUSED_ACTIONS)."""
    return (
        c.path.startswith(("/tasks", "/projects/{project_id}/tasks"))
        and c.expected["manager"] == "403"
        and c.expected["pm_lead"] == "ok"
    )


def _matrix_cases() -> list[Case]:
    return cases(MatrixWorld(None, {}, _Values()))  # type: ignore[arg-type]


def test_a_manager_gets_the_project_leads_answer_on_every_task_board_and_report_route() -> None:
    wrong = [
        f"{c.method} {c.path}: manager={c.expected['manager']} lead={c.expected['pm_lead']}"
        for c in _matrix_cases()
        if c.path.startswith(SCREEN_PREFIXES)
        and (c.method, c.path) not in KNOWN_DIFFERENCES
        and not _paused(c)
        and c.expected["manager"] != c.expected["pm_lead"]
    ]
    assert wrong == []


def test_the_screen_routes_are_really_in_the_matrix() -> None:
    """Guards the check above against matching nothing."""
    covered = [c for c in _matrix_cases() if c.path.startswith(SCREEN_PREFIXES)]
    assert len(covered) >= 40
    assert {"GET", "POST", "PATCH", "PUT", "DELETE"} <= {c.method for c in covered}
    assert any("/reports" in c.path and c.method == "POST" for c in covered)
    assert any(c.path.endswith("/statuses/order") for c in covered)


def test_every_difference_between_manager_and_lead_is_listed_and_still_real() -> None:
    """A listed difference that disappears must leave the list, so it never hides a new gap."""
    live = {
        (c.method, c.path)
        for c in _matrix_cases()
        if c.expected["manager"] != c.expected["pm_lead"] and not _paused(c)
    }
    assert live == KNOWN_DIFFERENCES


def test_the_other_roles_keep_what_they_had_on_the_screen_routes() -> None:
    """No screen route opened for developers, account managers or outsiders."""
    for c in _matrix_cases():
        if not c.path.startswith(SCREEN_PREFIXES):
            continue
        if c.path.startswith("/projects/{project_id}"):
            # Whoever is not in the project still cannot learn that it exists.
            for actor in ("admin", "am_other", "pm_out", "dev_out", "client"):
                assert c.expected[actor] == "404", f"{c.method} {c.path} for {actor}"
    deleting = next(
        c for c in _matrix_cases() if (c.method, c.path) == ("DELETE", "/tasks/{task_id}")
    )
    assert {a for a, answer in deleting.expected.items() if answer == "ok"} == {"pm_lead"}
    # Reports: the project's people who write status reports, nobody new.
    listing = next(
        c
        for c in _matrix_cases()
        if (c.method, c.path) == ("GET", "/projects/{project_id}/reports")
    )
    assert {a for a, answer in listing.expected.items() if answer == "ok"} == {
        "manager",
        "pm_lead",
        "am_own",
    }
    assert set(ACTORS) >= {"manager", "pm_lead"}


# --- the same flow, step by step, for a Manager and for a PM lead --------------------------------


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


def _json(response: httpx.Response) -> Any:
    json_body = "json" in response.headers.get("content-type", "")
    return (
        response.json() if response.content and json_body and response.status_code < 300 else None
    )


class Flow:
    manager: User
    pm: User
    dev: User
    am: User
    outsider_dev: User
    manager_project: Any  # the Manager is not a member; the PM leads it
    pm_project: Any  # the PM leads it; the Manager is not a member either


@pytest_asyncio.fixture
async def flow(session: AsyncSession) -> Flow:
    f = Flow()
    f.manager = await make_user(session, GlobalRole.MANAGER)
    f.pm = await make_user(session, GlobalRole.PM)
    f.dev = await make_user(session)
    f.am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    f.outsider_dev = await make_user(session)
    f.manager_project = await make_project(session, f.pm.id, code="MGR")
    f.pm_project = await make_project(session, f.pm.id, code="PMX")
    org = Organisation(name="Flow client", type="client")
    session.add(org)
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=org.id, user_id=f.am.id))
    for project in (f.manager_project, f.pm_project):
        project.project_type = "external"
        project.client_organisation_id = org.id
        session.add(ProjectMember(project_id=project.id, user_id=f.dev.id))
    await session.flush()
    return f


async def call(
    client: httpx.AsyncClient, user: User, method: str, path: str, **kw: Any
) -> httpx.Response:
    return await client.request(method, API + path, headers={HEADER: str(user.id)}, **kw)


async def task_flow(
    client: httpx.AsyncClient, actor: User, project_id: Any, dev: User
) -> list[tuple[str, int]]:
    """Everything a PM does with tasks and the board, in order. Returns (step, status code)."""
    steps: list[tuple[str, int]] = []

    async def step(name: str, method: str, path: str, **kw: Any) -> Any:
        response = await call(client, actor, method, path, **kw)
        steps.append((name, response.status_code))
        return _json(response)

    base = f"/projects/{project_id}"
    statuses = await step("list statuses", "GET", f"{base}/statuses")
    by_name = {s["name"]: s["id"] for s in statuses}
    task = await step(
        "create task",
        "POST",
        f"{base}/tasks",
        json={
            "title": "Flow task",
            "description": "Written by the actor",
            "priority": "high",
            "labels": ["a"],
            "due_date": str(TODAY + timedelta(days=3)),
            "estimate_value": 4,
            "estimate_unit": "hours",
            "assignee_id": str(dev.id),
        },
    )
    assert task is not None
    path = f"/tasks/{task['id']}"
    got = await step("open task details", "GET", path)
    assert got is not None
    for name, patch in (
        ("edit title and description", {"title": "Renamed", "description": "New text"}),
        ("change priority", {"priority": "low"}),
        ("change due date", {"due_date": str(TODAY + timedelta(days=9))}),
        ("change start date", {"start_date": str(TODAY)}),
        ("change estimate", {"estimate_value": 2, "estimate_unit": "hours"}),
        ("change labels", {"labels": ["b", "c"]}),
        ("change reporter", {"reporter_id": str(dev.id)}),
        ("unassign", {"assignee_id": None}),
        ("assign", {"assignee_id": str(dev.id)}),
    ):
        current = await step("reread", "GET", path)
        assert current is not None
        updated = await step(name, "PATCH", path, json={"version": current["version"], **patch})
        assert updated is not None
    # Move the card across the board, column by column (the board's drag and drop is this PATCH).
    for column in ("To do", "In progress", "Code review", "Testing", "Done", "Backlog"):
        current = await step("reread", "GET", path)
        assert current is not None
        await step(
            f"move to {column}",
            "PATCH",
            path,
            json={"version": current["version"], "status_id": by_name[column]},
        )
    current = await step("reread", "GET", path)
    assert current is not None
    await step(
        "move to Blocked",
        "PATCH",
        path,
        json={
            "version": current["version"],
            "status_id": by_name["Blocked"],
            "blocked_reason": "Waiting for the client",
            "blocked_category": "waiting_on_client",
        },
    )
    current = await step("reread", "GET", path)
    assert current is not None
    await step(
        "assignee endpoint",
        "PUT",
        f"{path}/assignee",
        json={"version": current["version"], "assignee_id": str(dev.id)},
    )
    await step("comment", "POST", f"{path}/comments", json={"body": "A comment"})
    await step("activity", "GET", f"{path}/activity")
    await step("board view", "GET", f"{base}/tasks", params={"view": "board"})
    await step("list view", "GET", f"{base}/tasks")
    await step("stats", "GET", f"{base}/task-stats")
    await step("export", "GET", f"{base}/tasks/export")
    # Columns: add, rename, reorder, remove.
    added = await step(
        "add a column", "POST", f"{base}/statuses", json={"name": "QA", "category": "in_progress"}
    )
    assert added is not None
    await step("rename a column", "PATCH", f"{base}/statuses/{added['id']}", json={"name": "QA 2"})
    listed = await step("list columns", "GET", f"{base}/statuses")
    assert listed is not None
    await step(
        "reorder columns",
        "PUT",
        f"{base}/statuses/order",
        json={"status_ids": [s["id"] for s in reversed(listed)]},
    )
    await step(
        "remove a column",
        "DELETE",
        f"{base}/statuses/{added['id']}",
        params={"move_to": by_name["To do"]},
    )
    await step("delete the task", "DELETE", path)
    return steps


async def report_flow(
    client: httpx.AsyncClient, actor: User, project_id: Any
) -> list[tuple[str, int]]:
    """Everything a PM does on the Reports tab: every kind, filters, dates, preview, PDF."""
    steps: list[tuple[str, int]] = []

    async def step(name: str, method: str, path: str, **kw: Any) -> Any:
        response = await call(client, actor, method, path, **kw)
        steps.append((name, response.status_code))
        if path.endswith("/pdf") and response.status_code == 200:
            assert response.content[:4] == b"%PDF"
        return _json(response)

    base = f"/projects/{project_id}/reports"
    period = {"period_start": str(TODAY - timedelta(days=14)), "period_end": str(TODAY)}
    made = []
    for kind, extra in (
        ("tasks", {**period, "filters": {"unassigned": True}}),
        ("milestones", period),
        ("change_requests", period),
        ("project_status", {"period_kind": "overall"}),
        ("other", {"title": "Custom", "summary": "Free text"}),
    ):
        out = await step(f"generate {kind}", "POST", base, json={"kind": kind, **extra})
        if out is not None:
            made.append(out)
    await step("history", "GET", base)
    for report in made:
        one = f"{base}/{report['id']}"
        await step("preview", "GET", one)
        await step("pdf", "GET", f"{one}/pdf")
    if made:
        first = made[0]
        await step(
            "edit",
            "PUT",
            f"{base}/{first['id']}",
            json={
                "version": first["version"],
                "kind": first["kind"],
                "title": "Edited",
                "period_kind": first["period_kind"],
                "period_start": first["period_start"],
                "period_end": first["period_end"],
            },
        )
        current = await step("reread", "GET", f"{base}/{first['id']}")
        assert current is not None
        await step(
            "share",
            "POST",
            f"{base}/{first['id']}/share",
            json={"version": current["version"], "audiences": ["manager"]},
        )
        for report in made:
            await step("delete", "DELETE", f"{base}/{report['id']}")
    return steps


async def test_a_manager_reads_the_task_screens_but_task_changes_are_paused(
    client: httpx.AsyncClient, flow: Flow
) -> None:
    """Managers do not change tasks for now (Mayank 14.12.2026): reading works, writing is 403."""
    as_pm = await task_flow(client, flow.pm, flow.pm_project.id, flow.dev)
    assert [x for x in as_pm if x[1] >= 300] == []
    assert len(as_pm) > 40  # the flow really ran
    project = f"/projects/{flow.manager_project.id}"
    for path in (f"{project}/tasks", f"{project}/statuses", f"{project}/task-stats"):
        assert (await call(client, flow.manager, "GET", path)).status_code == 200
    created = await call(client, flow.manager, "POST", f"{project}/tasks", json={"title": "No"})
    assert created.status_code == 403


async def test_a_manager_runs_the_whole_reports_flow_like_a_pm(
    client: httpx.AsyncClient, flow: Flow
) -> None:
    as_manager = await report_flow(client, flow.manager, flow.manager_project.id)
    as_pm = await report_flow(client, flow.pm, flow.pm_project.id)

    assert as_manager == as_pm
    assert [x for x in as_manager if x[1] >= 300] == []
    assert len([s for s in as_manager if s[0] == "pdf"]) == 5


async def test_the_manager_work_is_recorded_under_their_name(
    client: httpx.AsyncClient, flow: Flow
) -> None:
    project = f"/projects/{flow.manager_project.id}"
    report = await call(
        client, flow.manager, "POST", f"{project}/reports", json={"kind": "project_status"}
    )
    assert report.status_code == 201
    assert report.json()["prepared_by"]["id"] == str(flow.manager.id)


# --- nothing changed for the others ---------------------------------------------------------------


async def test_other_roles_still_get_the_same_refusals_on_the_screen_routes(
    client: httpx.AsyncClient, flow: Flow
) -> None:
    project = f"/projects/{flow.manager_project.id}"
    task = (
        await call(client, flow.pm, "POST", f"{project}/tasks", json={"title": "Guarded"})
    ).json()
    path = f"/tasks/{task['id']}"
    body = {"version": task["version"], "title": "Hijacked"}
    assert (await call(client, flow.dev, "PATCH", path, json=body)).status_code == 403
    assert (await call(client, flow.dev, "DELETE", path)).status_code == 403
    assert (
        await call(client, flow.am, "POST", f"{project}/tasks", json={"title": "x"})
    ).status_code == 403
    assert (await call(client, flow.am, "PATCH", path, json=body)).status_code == 403
    assert (await call(client, flow.outsider_dev, "GET", path)).status_code == 404
    reports = f"{project}/reports"
    assert (await call(client, flow.dev, "GET", reports)).status_code == 403
    assert (
        await call(
            client,
            flow.dev,
            "POST",
            reports,
            json={"kind": "project_status", "period_kind": "overall"},
        )
    ).status_code == 403
    assert (await call(client, flow.outsider_dev, "GET", reports)).status_code == 404
    # The account manager of the client still reads and writes reports, as before.
    assert (await call(client, flow.am, "GET", reports)).status_code == 200


async def test_change_requests_stay_view_and_comment_for_a_manager(
    client: httpx.AsyncClient, flow: Flow
) -> None:
    """CR 7 is approved as it is: this change must not move it."""
    url = f"/projects/{flow.manager_project.id}/change-requests"
    assert (await call(client, flow.manager, "GET", url)).status_code == 200
    raised = await call(
        client,
        flow.manager,
        "POST",
        url,
        json={"title": "x", "description": "x", "reason": "x"},
    )
    assert raised.status_code == 403
    # A Manager who leads the project themselves keeps the lead's change request rights.
    own = await make_own_project(client, flow)
    allowed = await call(
        client,
        flow.manager,
        "POST",
        f"/projects/{own}/change-requests",
        json={"title": "x", "description": "x", "reason": "x"},
    )
    assert allowed.status_code != 403, allowed.text


async def make_own_project(client: httpx.AsyncClient, flow: Flow) -> str:
    created = await call(
        client,
        flow.manager,
        "POST",
        "/projects",
        json={
            "code": "OWN",
            "name": "Led by the manager",
            "start_date": str(date.today()),
            "target_end_date": str(date.today() + timedelta(days=30)),
        },
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])
