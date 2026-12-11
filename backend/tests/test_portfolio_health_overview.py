"""Portfolio overview (BE-06): the health verdict per project, the summary and the on-hold list."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import GlobalRole, ProjectRole
from app.milestones.service import today
from app.organisations.models import Organisation, OrganisationAccountManager
from app.portfolio_health.overview import assess
from app.projects.models import Project, ProjectMember
from app.reporting.models import StatusReport
from app.users.models import User
from tests.conftest import make_project, make_task, make_user
from tests.test_auth import HEADER, build_app, client_for
from tests.test_change_request_list import raise_cr

API = "/api/v1"
URL = f"{API}/portfolio-health"
BLOCKED = f"{URL}/blocked-tasks"


# --- the rule on its own ------------------------------------------------------------------------


def verdict(**changes: Any) -> tuple[str, list[str]]:
    facts: dict[str, Any] = {
        "status": "active",
        "rag": None,
        "client_status": "happy",
        "client_stale": False,
        "blocker_status": "no_blockers",
        "blocker_stale": False,
        "no_developer": False,
        "late_milestone_codes": [],
        "progress": None,
        "planned_progress": None,
        "tasks_past_due": 0,
        "attention_items_open": 0,
    }
    health = assess(**{**facts, **changes})
    return health.level.value, [r.code.value for r in health.reasons]


def test_a_project_without_signals_is_on_track() -> None:
    assert verdict() == ("on_track", [])
    assert verdict(rag="green", client_status="neutral", blocker_status="resolved") == (
        "on_track",
        [],
    )


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"rag": "red"}, "rag_red"),
        ({"client_status": "at_risk"}, "client_at_risk"),
        ({"blocker_status": "blocker"}, "blocker"),
        ({"late_milestone_codes": ["M-02"]}, "milestone_late"),
        ({"progress": 40, "planned_progress": 60}, "behind_plan"),
    ],
)
def test_signals_that_need_intervention(changes: dict[str, Any], code: str) -> None:
    assert verdict(**changes) == ("needs_intervention", [code])


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"rag": "amber"}, "rag_amber"),
        ({"blocker_status": "to_discuss"}, "blocker_to_discuss"),
        ({"no_developer": True}, "no_developer"),
        ({"tasks_past_due": 3}, "tasks_past_due"),
        ({"attention_items_open": 1}, "attention_items_open"),
        ({"progress": 50, "planned_progress": 60}, "behind_plan"),
        ({"client_stale": True}, "client_status_stale"),
        ({"blocker_stale": True}, "blocker_status_stale"),
    ],
)
def test_signals_that_need_attention(changes: dict[str, Any], code: str) -> None:
    assert verdict(**changes) == ("needs_attention", [code])


def test_behind_plan_thresholds_and_details() -> None:
    assert verdict(progress=51, planned_progress=60) == ("on_track", [])  # 9 points
    assert verdict(progress=41, planned_progress=60)[0] == "needs_attention"  # 19 points
    health = assess(
        **{
            "status": "active",
            "rag": None,
            "client_status": "happy",
            "client_stale": False,
            "blocker_status": "no_blockers",
            "blocker_stale": False,
            "no_developer": False,
            "late_milestone_codes": ["M-01", "M-03"],
            "progress": 30,
            "planned_progress": 55,
            "tasks_past_due": 4,
            "attention_items_open": 0,
        }
    )
    details = {r.code.value: r.detail for r in health.reasons}
    assert details == {"milestone_late": "M-01, M-03", "behind_plan": "25", "tasks_past_due": "4"}
    # ahead of plan or no dates: never a reason
    assert verdict(progress=90, planned_progress=60) == ("on_track", [])
    assert verdict(progress=None, planned_progress=60) == ("on_track", [])


def test_reasons_are_worst_first_and_closed_projects_have_none() -> None:
    level, codes = verdict(tasks_past_due=1, rag="red", client_stale=True)
    assert level == "needs_intervention"
    assert codes == ["rag_red", "tasks_past_due", "client_status_stale"]
    # "no developer" only matters while the project runs
    assert verdict(no_developer=True, status="planned") == ("on_track", [])
    assert verdict(rag="red", client_status="at_risk", status="completed") == ("on_track", [])


# --- the endpoints ------------------------------------------------------------------------------


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


class World:
    manager: User
    lead: User  # leads RED, AMB, OKK, DON
    other_pm: User  # leads FOR
    dev: User
    am: User  # Account Manager of RED's client
    red: Project  # external, client at risk, late milestone, red report
    amb: Project  # task past due, open attention item, waiting change request
    okk: Project  # board saved, developer, nothing wrong
    don: Project  # completed
    foreign: Project  # planned, board never saved


async def call(
    client: httpx.AsyncClient, user: User, method: str, url: str, body: Any = None
) -> Any:
    response = await client.request(method, url, headers={HEADER: str(user.id)}, json=body)
    assert response.status_code < 300, response.text
    return response.json()


async def save_board(
    client: httpx.AsyncClient, lead: User, project: Project, client_status: str, *, both: bool
) -> None:
    base = f"{API}/projects/{project.id}"
    saved = await call(
        client, lead, "PUT", f"{base}/client-status", {"version": 0, "client_status": client_status}
    )
    if both:
        await call(
            client,
            lead,
            "PATCH",
            f"{base}/team-blocker",
            {"version": saved["version"], "blocker_status": "no_blockers"},
        )


@pytest_asyncio.fixture
async def world(session: AsyncSession, client: httpx.AsyncClient) -> World:
    w = World()
    w.manager = await make_user(session, GlobalRole.MANAGER)
    w.lead = await make_user(session, GlobalRole.PM)
    w.other_pm = await make_user(session, GlobalRole.PM)
    w.dev = await make_user(session)
    w.am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    org = Organisation(name="Acme", type="client")
    session.add(org)
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=org.id, user_id=w.am.id))

    w.red = await make_project(session, w.lead.id, "RED")
    w.red.client_organisation_id = org.id
    w.red.project_type = "external"
    w.amb = await make_project(session, w.lead.id, "AMB")
    w.okk = await make_project(session, w.lead.id, "OKK")
    w.don = await make_project(session, w.lead.id, "DON")
    w.foreign = await make_project(session, w.other_pm.id, "FOR")
    for project in (w.red, w.amb, w.okk):
        project.status = "active"
    w.don.status = "completed"
    w.foreign.status = "planned"
    for project in (w.amb, w.okk):
        session.add(
            ProjectMember(
                project_id=project.id, user_id=w.dev.id, project_role=ProjectRole.DEVELOPER
            )
        )

    on = today()
    yesterday = on - timedelta(days=1)
    now = datetime.now(UTC)
    session.add(
        StatusReport(
            project_id=w.red.id,
            rag="red",
            summary="Late",
            report_date=on,
            state="published",
            published_at=now,
            published_by=w.lead.id,
            created_by=w.lead.id,
        )
    )
    await make_task(
        session,
        w.red,
        w.lead.id,
        status="Blocked",
        title="Wait for logo",
        blocked_reason="Client sends the logo",
        blocked_category="waiting_on_client",
        blocked_at=now - timedelta(days=9),
        assignee_id=w.lead.id,
    )
    await make_task(session, w.amb, w.lead.id, status="To do", due_date=yesterday)
    await make_task(
        session,
        w.amb,
        w.lead.id,
        status="Blocked",
        title="No server",
        blocked_reason="Waiting for IT",
        blocked_at=now - timedelta(days=2),
    )
    await make_task(session, w.amb, w.lead.id, status="Done")
    await session.commit()

    await call(
        client,
        w.lead,
        "POST",
        f"{API}/projects/{w.red.id}/milestones",
        {"name": "Design signed", "due_date": str(on - timedelta(days=3))},
    )
    await save_board(client, w.lead, w.red, "at_risk", both=False)
    for project in (w.amb, w.okk):
        await save_board(client, w.lead, project, "happy", both=True)
    await call(
        client,
        w.lead,
        "POST",
        f"{API}/projects/{w.amb.id}/attention-items",
        {"text": "Decide on hosting", "type": "decision"},
    )
    await raise_cr(client, w.lead, w.amb, "Extra report")
    return w


def by_code(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["code"]: row for row in body["projects"]}


async def test_rows_worst_first_in_each_roles_scope(
    client: httpx.AsyncClient, world: World
) -> None:
    body = await call(client, world.manager, "GET", URL)
    assert [row["code"] for row in body["projects"]] == ["RED", "AMB", "FOR", "OKK", "DON"]
    lead = await call(client, world.lead, "GET", URL)
    assert [row["code"] for row in lead["projects"]] == ["RED", "AMB", "OKK", "DON"]
    # Account Manager: their client's project (RED) and every internal one (Mayank 11.12.2026)
    am = await call(client, world.am, "GET", URL)
    assert [row["code"] for row in am["projects"]] == [row["code"] for row in body["projects"]]
    am_external = await call(client, world.am, "GET", f"{URL}?type=external")
    assert [row["code"] for row in am_external["projects"]] == ["RED"]
    external = await call(client, world.manager, "GET", f"{URL}?type=external")
    assert [row["code"] for row in external["projects"]] == ["RED"]
    for user in (world.dev,):
        refused = await client.get(URL, headers={HEADER: str(user.id)})
        assert refused.status_code == 403


async def test_each_row_explains_its_verdict(client: httpx.AsyncClient, world: World) -> None:
    rows = by_code(await call(client, world.manager, "GET", URL))

    red = rows["RED"]
    assert red["health"]["level"] == "needs_intervention"
    codes = [r["code"] for r in red["health"]["reasons"]]
    assert codes[:4] == ["rag_red", "client_at_risk", "milestone_late", "behind_plan"]
    assert set(codes[4:]) == {"no_developer", "blocker_status_stale"}
    assert red["health"]["reasons"][2]["detail"] == "M-01"
    assert (red["rag"], red["late_milestones"]) == ("red", 1)
    assert red["client"]["status"] == "at_risk" and red["client"]["stale"] is False
    assert red["client"]["updated_by"]["id"] == str(world.lead.id)
    assert red["team"]["stale"] is True and red["team"]["updated_by"] is None
    assert red["next_milestone"]["code"] == "M-01"
    # only a milestone: the timeline is its date, no phase
    due = red["next_milestone"]["due_date"]
    assert (red["timeline_start"], red["timeline_end"], red["current_phase"]) == (due, due, None)
    assert red["client_organisation"]["name"] == "Acme"
    assert [p["id"] for p in red["leads"]] == [str(world.lead.id)]

    amb = rows["AMB"]
    assert amb["health"]["level"] == "needs_attention"
    assert {r["code"]: r["detail"] for r in amb["health"]["reasons"]} == {
        "tasks_past_due": "1",
        "attention_items_open": "1",
    }
    assert amb["tasks"] == {"open": 2, "on_hold": 1, "past_due": 1}
    assert (amb["attention_items_open"], amb["change_requests_waiting"]) == (1, 1)
    assert amb["team"]["no_developer"] is False and amb["board_version"] == 2

    assert rows["OKK"]["health"] == {"level": "on_track", "reasons": []}
    assert rows["DON"]["health"] == {"level": "on_track", "reasons": []}
    # FOR is internal: no client, so only its never-saved blocker part is stale
    assert [r["code"] for r in rows["FOR"]["health"]["reasons"]] == ["blocker_status_stale"]
    assert rows["FOR"]["client"]["stale"] is False


async def test_internal_projects_have_no_client_part(
    client: httpx.AsyncClient, world: World
) -> None:
    """Rina 10.12: internal projects counted as stale forever (no client to update). The client
    part of an internal project is never stale and a saved "at risk" does not count."""
    okk = by_code(await call(client, world.lead, "GET", URL))["OKK"]
    await call(
        client,
        world.lead,
        "PUT",
        f"{API}/projects/{world.okk.id}/client-status",
        {"version": okk["board_version"], "client_status": "at_risk"},
    )
    body = await call(client, world.manager, "GET", URL)
    rows = by_code(body)
    assert rows["OKK"]["client"]["status"] == "at_risk"  # stored as sent, but ignored
    assert rows["OKK"]["health"] == {"level": "on_track", "reasons": []}
    assert body["summary"]["client_at_risk"] == 1  # RED (external) only

    board = f"{API}/projects/{world.foreign.id}"
    internal = await call(client, world.manager, "GET", f"{board}/client-status")
    assert (internal["version"], internal["updated_by"], internal["stale"]) == (0, None, False)
    team = await call(client, world.manager, "GET", f"{board}/team-blocker")
    assert team["stale"] is True


async def test_task_counts_match_the_projects_task_stats(
    client: httpx.AsyncClient, world: World
) -> None:
    rows = by_code(await call(client, world.lead, "GET", URL))
    for project in (world.red, world.amb):
        stats = await call(client, world.lead, "GET", f"{API}/projects/{project.id}/task-stats")
        row = rows[project.code]["tasks"]
        assert (row["open"], row["on_hold"], row["past_due"]) == (
            stats["open"],
            stats["blocked"],
            stats["overdue"],
        )


async def test_summary_adds_up_the_rows(client: httpx.AsyncClient, world: World) -> None:
    body = await call(client, world.manager, "GET", URL)
    summary, rows = body["summary"], body["projects"]
    assert summary["projects"] == 5
    assert summary["by_health"] == {
        "needs_intervention": 1,
        "needs_attention": 2,
        "on_track": 2,
    }
    for field in ("open", "on_hold", "past_due"):
        assert summary["tasks"][field] == sum(r["tasks"][field] for r in rows)
    assert summary["client_at_risk"] == 1
    assert (summary["blockers"], summary["to_discuss"]) == (0, 0)
    assert summary["no_developer"] == 1  # RED (active); FOR is planned, DON completed
    assert summary["stale_boards"] == 3  # blocker part never saved: RED, FOR, DON
    assert summary["late_milestones"] == 1
    assert (summary["attention_items_open"], summary["change_requests_waiting"]) == (1, 1)


async def test_only_the_lead_pm_may_edit_a_row(client: httpx.AsyncClient, world: World) -> None:
    lead = by_code(await call(client, world.lead, "GET", URL))
    assert all(row["can_edit"] for row in lead.values())
    manager = by_code(await call(client, world.manager, "GET", URL))
    assert not any(row["can_edit"] for row in manager.values())
    am = by_code(await call(client, world.am, "GET", URL))
    assert am["RED"]["can_edit"] is False


async def test_blocked_tasks_across_projects(client: httpx.AsyncClient, world: World) -> None:
    body = await call(client, world.manager, "GET", BLOCKED)
    assert [t["title"] for t in body["items"]] == ["Wait for logo", "No server"]  # longest first
    first = body["items"][0]
    assert first["project"]["code"] == "RED"
    assert (first["blocked_category"], first["blocked_reason"]) == (
        "waiting_on_client",
        "Client sends the logo",
    )
    assert first["assignee"]["id"] == str(world.lead.id) and first["status"] == "Blocked"
    assert body["by_category"] == {
        "waiting_on_client": 1,
        "no_resource": 0,
        "access_or_dependency": 0,
        "other": 1,  # no category given counts as other
    }
    only_other = await call(client, world.manager, "GET", f"{BLOCKED}?category=other")
    assert [t["title"] for t in only_other["items"]] == ["No server"]
    assert only_other["by_category"] == body["by_category"]
    one_project = await call(client, world.manager, "GET", f"{BLOCKED}?project_id={world.red.id}")
    assert [t["title"] for t in one_project["items"]] == ["Wait for logo"]
    am = await call(client, world.am, "GET", BLOCKED)
    assert [t["title"] for t in am["items"]] == ["Wait for logo", "No server"]  # AMB is internal
    paged = await call(client, world.manager, "GET", f"{BLOCKED}?page=2&page_size=1")
    assert ([t["title"] for t in paged["items"]], paged["total"]) == (["No server"], 2)
    refused = await client.get(BLOCKED, headers={HEADER: str(world.dev.id)})
    assert refused.status_code == 403
