"""Project Health report of one project (CR 5): six fixed sections, one object for the screen, the
PDF and the "Project status" report."""

# ruff: noqa: F811

from datetime import UTC, datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.attention.models import AttentionItem
from app.change_requests.models import ChangeRequest
from app.registers.models import RegisterItem
from tests.conftest import make_task
from tests.test_portfolio_health import PROJECTS, World, as_user, client, world  # noqa: F401

SECTIONS = ["overall", "schedule", "scope", "delivery", "risks", "client"]


def url(w: World) -> str:
    return f"{PROJECTS}/{w.project.id}/health-report"


async def test_every_project_gets_the_same_six_sections_even_when_empty(
    client: httpx.AsyncClient,
    world: World,
) -> None:
    response = await client.get(url(world), headers=as_user(world.lead))

    assert response.status_code == 200, response.text
    body = response.json()
    sections = [k for k in body if k in SECTIONS]
    assert sections == SECTIONS  # same sections, same order
    assert body["overall"]["rag"] in {"green", "amber", "red"}
    assert body["overall"]["reporting_date"] == datetime.now(UTC).date().isoformat()
    assert body["overall"]["reason"]  # one line, even when nothing is wrong
    assert body["scope"] == {"open_change_requests": 0, "not_assessed": 0, "items": []}
    assert body["risks"] == {"total_open": 0, "items": []}
    assert body["delivery"] == {"open": 0, "on_hold": 0, "past_due": 0, "completed": 0, "total": 0}
    assert body["schedule"]["overall_progress"] is None
    assert body["client"]["attention_items"] == []


async def test_sections_list_what_is_open_and_who_owns_it(
    client: httpx.AsyncClient,
    session: AsyncSession,
    world: World,
) -> None:
    project = world.project
    session.add_all(
        [
            RegisterItem(
                project_id=project.id,
                kind="risk",
                code="R-01",
                title="Key person leaves",
                status="open",
                probability="high",
                impact="high",
                owner_id=world.lead.id,
                created_by=world.lead.id,
            ),
            RegisterItem(
                project_id=project.id,
                kind="issue",
                code="I-01",
                title="Build is flaky",
                status="open",
                priority="medium",
                created_by=world.lead.id,
            ),
            RegisterItem(
                project_id=project.id,
                kind="risk",
                code="R-02",
                title="Closed one",
                status="closed",
                probability="high",
                impact="high",
                created_by=world.lead.id,
            ),
            ChangeRequest(
                project_id=project.id,
                code="CR-01",
                title="More reports",
                description="x",
                status="pending",
                submitted_by=world.lead.id,
            ),
            ChangeRequest(
                project_id=project.id,
                code="CR-02",
                title="Done already",
                description="x",
                status="approved",
                review_started_at=datetime.now(UTC),
                decided_by=world.manager.id,
                decided_at=datetime.now(UTC),
                submitted_by=world.lead.id,
            ),
            AttentionItem(
                project_id=project.id,
                text="Decide on the budget",
                item_type="decision",
                state="open",
                created_by=world.manager.id,
            ),
        ]
    )
    await make_task(
        session,
        project,
        world.lead.id,
        status="Blocked",
        title="Waiting for access",
        blocked_reason="No credentials",
        assignee_id=world.dev.id,
    )
    await make_task(session, project, world.lead.id, status="Done")
    await make_task(session, project, world.lead.id)
    await session.flush()

    body = (await client.get(url(world), headers=as_user(world.manager))).json()

    assert body["scope"]["open_change_requests"] == 1
    assert body["scope"]["not_assessed"] == 1
    assert [c["code"] for c in body["scope"]["items"]] == ["CR-01"]
    assert body["delivery"] == {
        "open": 2,
        "on_hold": 1,
        "past_due": 0,
        "completed": 1,
        "total": 3,
    }
    assert body["risks"]["total_open"] == 3
    refs = [(i["ref"], i["owner"]["name"] if i["owner"] else None) for i in body["risks"]["items"]]
    assert refs[0] == ("R-01", world.lead.name)  # most severe first, each with its owner
    assert ("I-01", None) in refs  # nobody owns it yet: shown as such, not hidden
    assert any(ref.endswith("-1") for ref, _ in refs)  # the blocked task (HLT-1), too
    assert body["client"]["attention_open"] == 1
    assert [a["text"] for a in body["client"]["attention_items"]] == ["Decide on the budget"]
    assert "Closed one" not in str(body) and "Done already" not in str(body)


async def test_same_access_as_the_status_board_and_the_same_verdict_as_the_portfolio(
    client: httpx.AsyncClient,
    world: World,
) -> None:
    for user in (world.lead, world.manager, world.am):
        assert (await client.get(url(world), headers=as_user(user))).status_code == 200
    for user in (world.dev, world.outside_pm, world.other_am):
        assert (await client.get(url(world), headers=as_user(user))).status_code in (403, 404)

    report = (await client.get(url(world), headers=as_user(world.manager))).json()
    portfolio = (
        await client.get("/api/v1/portfolio-health", headers=as_user(world.manager))
    ).json()
    row = next(r for r in portfolio["projects"] if r["project_id"] == str(world.project.id))
    assert report["overall"]["level"] == row["health"]["level"]
    assert report["schedule"]["overall_progress"] == row["progress"]
    assert report["delivery"]["on_hold"] == row["tasks"]["on_hold"]


async def test_the_pdf_comes_from_the_same_report(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await make_task(session, world.project, world.lead.id, title="A task")
    await session.flush()

    pdf = await client.get(f"{url(world)}/pdf", headers=as_user(world.manager))
    denied = await client.get(f"{url(world)}/pdf", headers=as_user(world.dev))

    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert "project-health-hlt-" in pdf.headers["content-disposition"]
    assert denied.status_code in (403, 404)


async def test_archived_and_cancelled_projects_open_read_only_but_stay_out_of_the_list(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    active = (await client.get(url(world), headers=as_user(world.manager))).json()
    assert active["read_only"] is False

    world.project.status = "cancelled"
    await session.flush()
    cancelled = await client.get(url(world), headers=as_user(world.manager))
    world.project.status = "active"
    world.project.archived_at = datetime.now(UTC)
    await session.flush()
    archived = await client.get(url(world), headers=as_user(world.manager))
    archived_pdf = await client.get(f"{url(world)}/pdf", headers=as_user(world.lead))
    am_denied = await client.get(url(world), headers=as_user(world.am))
    listed = (await client.get("/api/v1/portfolio-health", headers=as_user(world.manager))).json()
    denied = await client.get(url(world), headers=as_user(world.dev))

    assert cancelled.status_code == 200 and cancelled.json()["read_only"] is True
    assert cancelled.json()["project_status"] == "cancelled"
    assert archived.status_code == 200 and archived.json()["read_only"] is True
    assert archived.json()["overall"]["rag"] in {"green", "amber", "red"}  # same health rule
    assert archived_pdf.status_code == 200 and archived_pdf.content.startswith(b"%PDF")
    assert str(world.project.id) not in {r["project_id"] for r in listed["projects"]}
    # Access follows the existing rules: the lead PM and Managers; an Account Manager and a
    # developer do not reach an archived project.
    assert denied.status_code in (403, 404)
    assert am_denied.status_code in (403, 404)
