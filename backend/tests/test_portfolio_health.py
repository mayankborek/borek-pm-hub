"""Status board of a project (BE-03): client status + team/blockers, edited by the lead PM only."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.common.enums import GlobalRole, ProjectRole
from app.organisations.models import Organisation, OrganisationAccountManager
from app.portfolio_health.models import ProjectStatusBoard
from app.projects.models import Project, ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_user
from tests.test_auth import HEADER, build_app, client_for

PROJECTS = "/api/v1/projects"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


def as_user(user: User) -> dict[str, str]:
    return {HEADER: str(user.id)}


class World:
    lead: User  # PM leading `project`
    pm_member: User  # PM in `project` with the developer project role
    outside_pm: User  # PM not in `project`
    dev: User  # developer member
    manager: User
    am: User  # Account Manager of the project's client
    other_am: User  # Account Manager of another client
    project: Project


@pytest_asyncio.fixture
async def world(session: AsyncSession) -> World:
    w = World()
    w.lead = await make_user(session, GlobalRole.PM)
    w.pm_member = await make_user(session, GlobalRole.PM)
    w.outside_pm = await make_user(session, GlobalRole.PM)
    w.dev = await make_user(session)
    w.manager = await make_user(session, GlobalRole.MANAGER)
    w.am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    w.other_am = await make_user(session, GlobalRole.ACCOUNT_MANAGER)
    client_org = Organisation(name="Acme", type="client")
    other_org = Organisation(name="Globex", type="client")
    session.add_all([client_org, other_org])
    await session.flush()
    session.add_all(
        [
            OrganisationAccountManager(organisation_id=client_org.id, user_id=w.am.id),
            OrganisationAccountManager(organisation_id=other_org.id, user_id=w.other_am.id),
        ]
    )
    w.project = await make_project(session, w.lead.id, "HLT")
    w.project.client_organisation_id = client_org.id
    w.project.project_type = "external"
    for user in (w.pm_member, w.dev):
        session.add(
            ProjectMember(
                project_id=w.project.id, user_id=user.id, project_role=ProjectRole.DEVELOPER
            )
        )
    await session.flush()
    await session.refresh(w.project)
    return w


def _client_url(w: World) -> str:
    return f"{PROJECTS}/{w.project.id}/client-status"


def _blocker_url(w: World) -> str:
    return f"{PROJECTS}/{w.project.id}/team-blocker"


async def test_only_the_lead_pm_edits_and_managers_and_account_managers_read(
    client: httpx.AsyncClient, world: World
) -> None:
    body = {"version": 0, "client_status": "happy", "client_reason": "Signed phase 2"}
    readers = {"lead": world.lead, "manager": world.manager, "am": world.am}
    for name, user in readers.items():
        got = await client.get(_client_url(world), headers=as_user(user))
        assert got.status_code == 200, (name, got.text)
        assert got.json()["can_edit"] is (name == "lead"), name
        got = await client.get(_blocker_url(world), headers=as_user(user))
        assert got.status_code == 200, (name, got.text)

    # members without the lead role (PM or developer): 403; outsiders do not see the project
    expected = {
        "manager": (world.manager, 200, 403),
        "am": (world.am, 200, 403),
        "pm member": (world.pm_member, 403, 403),
        "developer": (world.dev, 403, 403),
        "outside pm": (world.outside_pm, 404, 404),
        "other am": (world.other_am, 404, 404),
    }
    for name, (user, read, write) in expected.items():
        headers = as_user(user)
        assert (await client.get(_client_url(world), headers=headers)).status_code == read, name
        put = await client.put(_client_url(world), headers=headers, json=body)
        assert put.status_code == write, (name, put.text)
        patch = await client.patch(
            _blocker_url(world), headers=headers, json={"version": 0, "blocker_status": "blocker"}
        )
        assert patch.status_code == write, (name, patch.text)

    saved = await client.put(_client_url(world), headers=as_user(world.lead), json=body)
    assert saved.status_code == 200, saved.text
    out = saved.json()
    assert (out["client_status"], out["client_reason"], out["version"]) == (
        "happy",
        "Signed phase 2",
        1,
    )
    assert out["updated_by"]["id"] == str(world.lead.id)
    assert out["stale"] is False


async def test_never_saved_board_shows_defaults_and_is_stale(
    client: httpx.AsyncClient, world: World
) -> None:
    client_part = (await client.get(_client_url(world), headers=as_user(world.manager))).json()
    assert (client_part["client_status"], client_part["version"]) == ("unknown", 0)
    assert (client_part["updated_by"], client_part["stale"]) == (None, True)
    team = (await client.get(_blocker_url(world), headers=as_user(world.manager))).json()
    assert (team["blocker_status"], team["blocker_note"], team["stale"]) == (
        "no_blockers",
        None,
        True,
    )
    assert {m["id"]: m["project_role"] for m in team["members"]} == {
        str(world.lead.id): "project_lead",
        str(world.pm_member.id): "developer",
        str(world.dev.id): "developer",
    }
    assert team["no_developer"] is False


async def test_no_developer_flag_when_only_the_lead_is_in_the_project(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    alone = await make_project(session, world.lead.id, "ALN")
    team = await client.get(f"{PROJECTS}/{alone.id}/team-blocker", headers=as_user(world.lead))
    assert team.status_code == 200, team.text
    assert [m["project_role"] for m in team.json()["members"]] == ["project_lead"]
    assert team.json()["no_developer"] is True


async def test_each_part_keeps_its_own_stamp_and_the_version_is_shared(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    headers = as_user(world.lead)
    first = await client.put(
        _client_url(world), headers=headers, json={"version": 0, "client_status": "neutral"}
    )
    assert first.status_code == 200, first.text
    # a stale version (0 again) is refused
    again = await client.put(
        _client_url(world), headers=headers, json={"version": 0, "client_status": "happy"}
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "VERSION_CONFLICT"

    # make the client part 15 days old, then save only the blocker part
    # (plain SQL: an ORM update would raise the version, like a real save)
    await session.execute(
        update(ProjectStatusBoard)
        .where(ProjectStatusBoard.project_id == world.project.id)
        .values(client_updated_at=datetime.now(UTC) - timedelta(days=15))
    )
    await session.commit()
    patched = await client.patch(
        _blocker_url(world),
        headers=headers,
        json={"version": 1, "blocker_status": "to_discuss", "blocker_note": "  Waiting on VPN  "},
    )
    assert patched.status_code == 200, patched.text
    out = patched.json()
    assert (out["blocker_status"], out["blocker_note"], out["version"]) == (
        "to_discuss",
        "Waiting on VPN",
        2,
    )
    assert out["stale"] is False
    client_part = (await client.get(_client_url(world), headers=headers)).json()
    assert (client_part["client_status"], client_part["stale"]) == ("neutral", True)

    # only the note: the status stays; null clears the note
    cleared = await client.patch(
        _blocker_url(world), headers=headers, json={"version": 2, "blocker_note": None}
    )
    assert cleared.status_code == 200, cleared.text
    assert (cleared.json()["blocker_status"], cleared.json()["blocker_note"]) == (
        "to_discuss",
        None,
    )


async def test_every_save_is_audited_with_old_and_new_values(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    headers = as_user(world.lead)
    await client.put(
        _client_url(world),
        headers=headers,
        json={"version": 0, "client_status": "at_risk", "client_reason": "Late payment"},
    )
    await client.patch(
        _blocker_url(world), headers=headers, json={"version": 1, "blocker_status": "blocker"}
    )
    events = (
        await session.scalars(
            select(AuditEvent)
            .where(AuditEvent.entity_id == world.project.id)
            .where(AuditEvent.action.like("status_board.%"))
            .order_by(AuditEvent.at)
        )
    ).all()
    assert [(e.action, e.actor_id, e.before, e.after) for e in events] == [
        (
            "status_board.client_updated",
            world.lead.id,
            {"client_status": "unknown", "client_reason": None},
            {"client_status": "at_risk", "client_reason": "Late payment"},
        ),
        (
            "status_board.blocker_updated",
            world.lead.id,
            {"blocker_status": "no_blockers", "blocker_note": None},
            {"blocker_status": "blocker", "blocker_note": None},
        ),
    ]


async def test_invalid_values_are_refused(client: httpx.AsyncClient, world: World) -> None:
    headers = as_user(world.lead)
    bad = [
        (_client_url(world), "put", {"version": 0, "client_status": "angry"}),
        (_client_url(world), "put", {"version": 0, "client_status": "happy", "x": 1}),
        (
            _client_url(world),
            "put",
            {"version": 0, "client_status": "happy", "client_reason": "x" * 201},
        ),
        (_blocker_url(world), "patch", {"version": 0, "blocker_status": None}),
        (_blocker_url(world), "patch", {"version": 0, "blocker_note": "x" * 1001}),
        (_blocker_url(world), "patch", {"version": -1, "blocker_status": "blocker"}),
    ]
    for url, method, body in bad:
        response = await client.request(method, url, headers=headers, json=body)
        assert response.status_code == 422, (body, response.text)


async def test_archived_project_is_read_only(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    world.project.archived_at = datetime.now(UTC)
    world.project.archived_by = world.lead.id
    await session.commit()
    headers = as_user(world.lead)
    got = await client.get(_client_url(world), headers=headers)
    assert got.status_code == 200, got.text
    assert got.json()["can_edit"] is False
    put = await client.put(
        _client_url(world), headers=headers, json={"version": 0, "client_status": "happy"}
    )
    assert put.status_code == 409
    assert put.json()["error"]["code"] == "PROJECT_ARCHIVED"


async def test_raising_a_blocker_notifies_managers_and_the_clients_account_manager(
    client: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    """Mayank 11.12.2026: a blocker or "to discuss" set or changed by the lead PM reaches every
    Manager and the client's Account Managers; clearing or resolving it, or saving it unchanged,
    does not."""
    from app.notifications.models import Notification

    async def received() -> dict[object, list[dict[str, object]]]:
        rows = await session.scalars(
            select(Notification).where(Notification.type == "status_board.blocker_raised")
        )
        out: dict[object, list[dict[str, object]]] = {}
        for n in rows:
            out.setdefault(n.recipient_id, []).append(n.params)
        return out

    headers = as_user(world.lead)
    saved = await client.patch(
        _blocker_url(world),
        headers=headers,
        json={"version": 0, "blocker_status": "blocker", "blocker_note": "No test server"},
    )
    assert saved.status_code == 200, saved.text
    first = await received()
    assert set(first) == {world.manager.id, world.am.id}
    assert first[world.am.id] == [
        {
            "code": "HLT",
            "name": world.project.name,
            "blocker_status": "blocker",
            "note": "No test server",
        }
    ]

    # the same values again (a confirmation), then resolved: nobody hears
    for version, body in (
        (1, {"blocker_status": "blocker", "blocker_note": "No test server"}),
        (2, {"blocker_status": "resolved"}),
    ):
        again = await client.patch(
            _blocker_url(world), headers=headers, json={"version": version, **body}
        )
        assert again.status_code == 200, again.text
    assert {k: len(v) for k, v in (await received()).items()} == {
        world.manager.id: 1,
        world.am.id: 1,
    }

    # muted: the Manager switched the setting off
    muted = await client.put(
        "/api/v1/me/notification-settings",
        headers=as_user(world.manager),
        json={"settings": {"project_blockers": False}},
    )
    assert muted.status_code == 200, muted.text
    raised = await client.patch(
        _blocker_url(world),
        headers=headers,
        json={"version": 3, "blocker_status": "to_discuss", "blocker_note": "Budget"},
    )
    assert raised.status_code == 200, raised.text
    assert {k: len(v) for k, v in (await received()).items()} == {
        world.manager.id: 1,
        world.am.id: 2,
    }
