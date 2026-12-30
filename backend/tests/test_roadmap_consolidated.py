"""Consolidated Project Roadmap (Phase 5): the row of every project and its opened detail."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest_asyncio
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.access_policy.models import ProjectPermissionSetting
from app.change_requests.models import ChangeRequest
from app.common.enums import GlobalRole, ProjectRole
from app.milestones.models import Milestone, ProjectPhase
from app.milestones.service import today
from app.organisations.models import Organisation, OrganisationAccountManager
from app.portfolio_health.models import ProjectStatusBoard
from app.projects.membership import access_by_project, project_access
from app.projects.models import Project, ProjectMember
from app.registers.models import RegisterItem
from app.users.models import User
from tests.conftest import make_project, make_task, make_user
from tests.test_auth import HEADER, build_app, client_for

API = "/api/v1"
URL = f"{API}/portfolio-health/roadmap"
DAY = timedelta(days=1)


class World:
    session: AsyncSession
    http: httpx.AsyncClient
    lead: User  # leads `own` and `empty`
    other_pm: User  # leads `foreign`, plain member of `own`
    dev: User
    admin: User
    client: User
    manager: User
    am: User  # Account Manager of `own`'s client
    other_am: User  # Account Manager of nobody
    own: Project  # external
    empty: Project  # internal, nothing in it
    foreign: Project  # external, another client's

    async def get(self, user: User, path: str = "", expect: int = 200, **params: Any) -> Any:
        response = await self.http.get(
            URL + path, headers={HEADER: str(user.id)}, params=params or None
        )
        assert response.status_code == expect, response.text
        return response.json()

    async def lane(self, project: Project, user: User | None = None) -> dict[str, Any]:
        body = await self.get(user or self.manager)
        return next(p for p in body["projects"] if p["project_id"] == str(project.id))

    async def detail(self, project: Project, user: User | None = None) -> dict[str, Any]:
        found: dict[str, Any] = await self.get(user or self.manager, f"/{project.id}")
        return found

    async def phase(self, name: str, start: int, end: int, position: int = 0) -> ProjectPhase:
        """Days from today."""
        row = ProjectPhase(
            project_id=self.own.id,
            name=name,
            start_date=today() + start * DAY,
            end_date=today() + end * DAY,
            position=position,
            created_by=self.lead.id,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def milestone(
        self, code: str, due: int, phase: ProjectPhase | None = None, *, done: bool = False
    ) -> Milestone:
        row = Milestone(
            project_id=self.own.id,
            phase_id=phase.id if phase else None,
            code=code,
            name=f"Milestone {code}",
            due_date=today() + due * DAY,
            owner_id=self.lead.id,
            created_by=self.lead.id,
            completed_at=datetime.now(UTC) if done else None,
            completed_by=self.lead.id if done else None,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def tasks(self, milestone: Milestone | None, *names: str, **values: Any) -> None:
        for name in names:
            if name == "Blocked":
                values = {"blocked_reason": "Waiting for access", **values}
            await make_task(
                self.session,
                self.own,
                self.lead.id,
                status=name,
                milestone_id=milestone.id if milestone else None,
                **values,
            )

    def issue(self, code: str, status: str, kind: str = "issue", **values: Any) -> None:
        self.session.add(
            RegisterItem(
                project_id=self.own.id,
                kind=kind,
                code=code,
                title=f"Issue {code}",
                status=status,
                created_by=self.lead.id,
                **values,
            )
        )

    def change(self, code: str, status: str) -> None:
        now = datetime.now(UTC)
        decided = status in ("approved", "declined")
        self.session.add(
            ChangeRequest(
                project_id=self.own.id,
                code=code,
                title=f"Change {code}",
                description="More",
                status=status,
                submitted_by=self.lead.id,
                review_started_at=None if status == "pending" else now,
                sent_to_client_at=now if status == "waiting_for_client" else None,
                decided_at=now if decided else None,
                decided_by=self.am.id if decided else None,
            )
        )


@pytest_asyncio.fixture
async def world(session: AsyncSession) -> AsyncIterator[World]:
    w = World()
    w.session = session
    w.lead = await make_user(session, GlobalRole.PM)
    w.other_pm = await make_user(session, GlobalRole.PM)
    w.dev = await make_user(session)
    w.admin = await make_user(session, GlobalRole.ADMIN)
    w.client = await make_user(session, GlobalRole.CLIENT)
    w.manager = await make_user(session, GlobalRole.MANAGER)
    w.am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    w.other_am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    acme, other = Organisation(name="Acme", type="client"), Organisation(name="Oth", type="client")
    session.add_all([acme, other])
    await session.flush()
    session.add(OrganisationAccountManager(organisation_id=acme.id, user_id=w.am.id))
    w.own = await make_project(session, w.lead.id, "OWN")
    w.own.client_organisation_id, w.own.project_type = acme.id, "external"
    w.empty = await make_project(session, w.lead.id, "EMP")
    w.foreign = await make_project(session, w.other_pm.id, "FOR")
    w.foreign.client_organisation_id, w.foreign.project_type = other.id, "external"
    for user in (w.other_pm, w.dev):
        session.add(
            ProjectMember(project_id=w.own.id, user_id=user.id, project_role=ProjectRole.DEVELOPER)
        )
    await session.commit()
    async with client_for(build_app(session)) as http:
        w.http = http
        yield w


# --- who sees what ------------------------------------------------------------------------------


async def test_rows_and_details_only_for_authorized_projects(world: World) -> None:
    async def codes(user: User) -> list[str]:
        return [p["code"] for p in (await world.get(user))["projects"]]

    assert await codes(world.manager) == ["EMP", "FOR", "OWN"]
    assert await codes(world.lead) == ["EMP", "OWN"]
    assert await codes(world.other_pm) == ["FOR"]
    assert await codes(world.am) == ["EMP", "OWN"]
    assert await codes(world.other_am) == ["EMP"]

    allowed = {
        world.own.id: (world.manager, world.lead, world.am),
        world.foreign.id: (world.manager, world.other_pm),
        world.empty.id: (world.manager, world.lead, world.am, world.other_am),
    }
    for project_id, readers in allowed.items():
        for user in (world.manager, world.lead, world.other_pm, world.am, world.other_am):
            await world.get(user, f"/{project_id}", 200 if user in readers else 404)
    for user in (world.dev, world.admin, world.client):
        await world.get(user, "", 403)
        await world.get(user, f"/{world.own.id}", 403)
    await world.get(world.manager, f"/{uuid.uuid4()}", 404)


async def test_cancelled_and_archived_projects_are_not_opened(world: World) -> None:
    world.own.status = "cancelled"
    world.empty.archived_at = datetime.now(UTC)
    world.empty.archived_by = world.lead.id
    await world.session.commit()
    assert [p["code"] for p in (await world.get(world.manager))["projects"]] == ["FOR"]
    for project in (world.own, world.empty):
        for user in (world.manager, world.lead):
            await world.get(user, f"/{project.id}", 404)


async def test_a_persons_switches_hide_what_their_own_pages_hide(world: World) -> None:
    await world.tasks(None, "Blocked")
    world.change("CR-01", "pending")
    world.issue("I-01", "open")
    for key in ("view_backlog_board", "view_change_requests"):
        world.session.add(
            ProjectPermissionSetting(
                project_id=world.own.id, user_id=world.lead.id, permission=key, enabled=False
            )
        )
    await world.session.commit()

    for shown in (
        (await world.lane(world.own, world.lead))["signals"],
        (await world.detail(world.own, world.lead))["signals"],
    ):
        assert (shown["blocked_tasks"], shown["team_issues"], shown["blockers"]) == (None, 1, 1)
        assert (shown["changes_in_review"], shown["changes_declined"]) == (None, None)
    detail = await world.detail(world.own, world.lead)
    assert detail["blocked_tasks"] is None
    assert detail["changes_in_review"] is None and detail["changes_declined"] is None
    # nobody else is touched by it
    assert (await world.lane(world.own))["signals"]["blockers"] == 2

    world.session.add(
        ProjectPermissionSetting(
            project_id=world.own.id, user_id=world.lead.id, permission="view_project", enabled=False
        )
    )
    await world.session.commit()
    await world.get(world.lead, f"/{world.own.id}", 403)


async def test_access_for_many_projects_is_the_access_of_each(world: World) -> None:
    world.session.add(
        ProjectPermissionSetting(
            project_id=world.own.id, user_id=world.am.id, permission="view_project", enabled=False
        )
    )
    await world.session.commit()
    projects = [world.own, world.empty, world.foreign]
    for user in (world.manager, world.lead, world.other_pm, world.am, world.other_am, world.dev):
        many = await access_by_project(world.session, user, projects)
        for project in projects:
            assert many[project.id] == await project_access(world.session, user, project)


# --- progress -----------------------------------------------------------------------------------


async def test_progress_is_task_weighted_and_the_same_everywhere(world: World) -> None:
    build = await world.phase("Build", -10, 10)
    small = await world.milestone("M-01", 3, build)
    large = await world.milestone("M-02", 5, build)
    await world.tasks(small, "Done")  # 1/1
    await world.tasks(large, "Done", "To do", "To do", "In progress", "Blocked")  # 1/5
    await world.tasks(None, "Done", "To do")  # without a milestone: counts for the project
    await world.tasks(large, "Done", archived_at=datetime.now(UTC))  # never counts
    await world.session.commit()

    lane = await world.lane(world.own)
    assert (lane["progress"], lane["tasks_done"], lane["tasks_total"]) == (38, 3, 8)  # not 60
    detail = await world.detail(world.own)
    assert (detail["progress"], detail["tasks_done"], detail["tasks_total"]) == (38, 3, 8)
    phase = detail["phases"][0]
    assert (phase["progress"], phase["tasks_done"], phase["tasks_total"]) == (33, 2, 6)
    assert [
        (m["code"], m["progress"], m["tasks_done"], m["tasks_total"], m["blocked_tasks"])
        for m in phase["milestones"]
    ] == [("M-01", 100, 1, 1, 0), ("M-02", 20, 1, 5, 1)]

    # All Projects Status and the project's own pages say the same
    header = {HEADER: str(world.manager.id)}
    health = (await world.http.get(f"{API}/portfolio-health", headers=header)).json()
    row = next(p for p in health["projects"] if p["code"] == "OWN")
    assert row["progress"] == 38
    base = f"{API}/projects/{world.own.id}"
    own = (await world.http.get(f"{base}/roadmap", headers=header)).json()
    assert (own["overall_progress"], own["phases"][0]["progress"]) == (38, 33)
    stats = (await world.http.get(f"{base}/task-stats", headers=header)).json()
    assert (stats["overall_progress"], stats["total"], stats["completed"]) == (38, 8, 3)


async def test_no_tasks_is_unknown_progress_not_zero_or_done(world: World) -> None:
    phase = await world.phase("Design", -20, -5)
    await world.milestone("M-01", -6, phase, done=True)  # ticked off by hand
    await world.session.commit()
    lane = await world.lane(world.own)
    assert (lane["progress"], lane["tasks_total"], lane["phases_completed"]) == (None, 0, 1)
    detail = await world.detail(world.own)
    assert detail["phases"][0]["status"] == "completed"
    assert detail["phases"][0]["progress"] is None
    assert detail["phases"][0]["milestones"][0]["progress"] is None


async def test_a_project_without_phases_and_milestones(world: World) -> None:
    lane = await world.lane(world.empty)
    assert (lane["has_dates"], lane["current_phases"], lane["next_phase"]) == (False, [], None)
    assert (lane["next_milestone"], lane["late_milestones"], lane["progress"]) == (None, 0, None)
    detail = await world.detail(world.empty)
    assert detail["phases"] == detail["unphased_milestones"] == detail["upcoming"] == []
    assert detail["blocked_tasks"] == detail["team_issues"] == detail["changes_declined"] == []
    assert detail["signals"]["blockers"] == 0
    assert detail["team_status"]["status"] == "no_blockers"


# --- phases -------------------------------------------------------------------------------------


async def test_current_phases_follow_the_lifecycle(world: World) -> None:
    done = await world.phase("Discovery", -60, -30, 0)
    await world.milestone("M-01", -31, done, done=True)
    overrun = await world.phase("Design", -30, -5, 1)  # end passed, milestone still open
    await world.milestone("M-02", -6, overrun)
    await world.phase("Build", -10, 30, 2)
    await world.phase("Launch", 31, 60, 3)
    await world.phase("Care", 61, 90, 4)
    await world.session.commit()

    lane = await world.lane(world.own)
    assert [(p["name"], p["is_late"]) for p in lane["current_phases"]] == [
        ("Design", True),
        ("Build", False),
    ]
    assert lane["next_phase"]["name"] == "Launch"
    assert (lane["phases_completed"], lane["phases_total"]) == (1, 5)
    # the window only cuts the drawn bars, not what is current
    far = await world.get(world.manager, "", **{"from": str(today() + 400 * DAY), "months": 1})
    row = next(p for p in far["projects"] if p["code"] == "OWN")
    assert row["phases"] == [] and len(row["current_phases"]) == 2


# --- what is in the way -------------------------------------------------------------------------


async def test_blocked_tasks_issues_and_change_requests(world: World) -> None:
    first = await world.milestone("M-01", 5)
    await world.tasks(first, "Blocked", title="Get access", assignee_id=world.dev.id)
    await world.tasks(None, "Blocked", "In progress", "Done")
    await world.tasks(None, "Blocked", archived_at=datetime.now(UTC))
    world.issue("I-01", "open", priority="high", owner_id=world.dev.id, due_date=today() - DAY)
    world.issue("I-02", "in_progress")
    world.issue("I-03", "resolved")
    world.issue("I-04", "closed")
    world.issue("I-05", "open", archived_at=datetime.now(UTC))
    world.issue("R-01", "open", kind="risk")
    for code, status in (
        ("CR-01", "pending"),
        ("CR-02", "in_review"),
        ("CR-03", "waiting_for_client"),
        ("CR-04", "approved"),
        ("CR-05", "declined"),
    ):
        world.change(code, status)
    world.session.add(
        ProjectStatusBoard(
            project_id=world.own.id, blocker_status="blocker", blocker_note="No access yet"
        )
    )
    await world.session.commit()

    expected = {
        "blockers": 4,  # 2 tasks + 2 issues: no change request, no team status
        "blocked_tasks": 2,
        "team_issues": 2,
        "changes_in_review": 3,
        "changes_declined": 1,
        "team_status": "blocker",
    }
    assert (await world.lane(world.own))["signals"] == expected
    for user in (world.manager, world.lead, world.am):
        detail = await world.detail(world.own, user)
        assert detail["signals"] == expected
        blocked = {t["title"]: t for t in detail["blocked_tasks"]}
        assert len(detail["blocked_tasks"]) == 2
        assert blocked["Get access"]["blocked_reason"] == "Waiting for access"
        assert blocked["Get access"]["assignee"]["id"] == str(world.dev.id)
        issues = [
            (i["code"], i["status"], i["priority"], i["overdue"]) for i in detail["team_issues"]
        ]
        assert issues == [("I-01", "open", "high", True), ("I-02", "in_progress", None, False)]
        assert {(c["code"], c["status"]) for c in detail["changes_in_review"]} == {
            ("CR-01", "pending"),
            ("CR-02", "in_review"),
            ("CR-03", "waiting_for_client"),
        }
        (declined,) = detail["changes_declined"]
        assert (declined["code"], declined["decided_by"]["id"]) == ("CR-05", str(world.am.id))
        assert detail["team_status"]["note"] == "No access yet"


async def test_many_records_per_project_never_multiply_each_other(world: World) -> None:
    """Two milestones, three members, blocked tasks, issues and requests at once: every record
    counts once however many others the project has."""
    phase = await world.phase("Build", -5, 5)
    for code in ("M-01", "M-02"):
        milestone = await world.milestone(code, 4, phase)
        await world.tasks(milestone, "Blocked", "Done", "Done")
    for n in range(1, 4):
        world.issue(f"I-0{n}", "open")
        world.change(f"CR-0{n}", "declined")
    await world.session.commit()
    lane = await world.lane(world.own)
    assert (lane["tasks_total"], lane["tasks_done"], lane["progress"]) == (6, 4, 67)
    assert (lane["signals"]["blockers"], lane["signals"]["changes_declined"]) == (5, 3)
    detail = await world.detail(world.own)
    ids = [t["id"] for t in detail["blocked_tasks"]]
    assert len(ids) == len(set(ids)) == 2
    assert detail["phases"][0]["tasks_total"] == 6


# --- what comes next ----------------------------------------------------------------------------


async def test_upcoming_is_open_milestones_by_date_with_overdue_marked(world: World) -> None:
    phase = await world.phase("Build", -20, 40)
    await world.milestone("M-04", 30, phase)
    await world.milestone("M-01", -3, phase)
    await world.milestone("M-02", -10, phase, done=True)
    await world.milestone("M-05", 12, done=True)
    await world.milestone("M-03", 0)  # due today: not overdue
    await world.session.commit()

    upcoming = (await world.detail(world.own))["upcoming"]
    assert [(m["code"], m["overdue"], m["phase_name"]) for m in upcoming] == [
        ("M-01", True, "Build"),
        ("M-03", False, None),
        ("M-04", False, "Build"),
    ]
    assert upcoming[0]["owner"]["id"] == str(world.lead.id)
    dates = [date.fromisoformat(m["due_date"]) for m in upcoming]
    assert dates == sorted(dates)
    lane = await world.lane(world.own)
    assert (lane["next_milestone"]["code"], lane["late_milestones"]) == ("M-03", 1)


# --- cost ---------------------------------------------------------------------------------------


async def test_the_number_of_queries_does_not_grow_with_the_projects(world: World) -> None:
    async def fill(project: Project) -> None:
        for n in (1, 2):
            session = world.session
            phase = ProjectPhase(
                project_id=project.id,
                name=f"P{n}",
                start_date=today(),
                end_date=today() + DAY,
                position=n,
                created_by=world.lead.id,
            )
            session.add(phase)
            await session.flush()
            milestone = Milestone(
                project_id=project.id,
                phase_id=phase.id,
                code=f"M-0{n}",
                name="M",
                due_date=today(),
                created_by=world.lead.id,
            )
            session.add(milestone)
            await session.flush()
            await make_task(
                session,
                project,
                world.lead.id,
                status="Blocked",
                blocked_reason="x",
                milestone_id=milestone.id,
            )

    connection = (await world.session.connection()).sync_connection
    assert connection is not None
    seen: list[str] = []
    event.listen(connection.engine, "before_cursor_execute", lambda *a: seen.append(a[2]))

    async def count() -> int:
        await world.session.commit()
        seen.clear()
        await world.get(world.manager)
        return len(seen)

    await fill(world.own)
    few = await count()
    for n in range(8):
        await fill(await make_project(world.session, world.lead.id, f"X{n}"))
    assert few > 0
    assert await count() == few
