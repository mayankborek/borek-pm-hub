"""Project APIs (PT-15): CRUD, archive, search, membership and access rules."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.common.enums import GlobalRole
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import Project, ProjectMember
from tests.conftest import make_project, make_task, make_user
from tests.test_auth import HEADER, build_app, client_for

URL = "/api/v1/projects"


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(build_app(session)) as http:
        yield http


def as_user(user_id: uuid.UUID) -> dict[str, str]:
    return {HEADER: str(user_id)}


async def add_member(session: AsyncSession, project: Project, user_id: uuid.UUID) -> None:
    session.add(
        ProjectMember(project_id=project.id, user_id=user_id, granted_by=project.created_by)
    )
    await session.flush()


# --- create ---------------------------------------------------------------------------------


async def test_pm_creates_project_with_members(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)

    response = await client.post(
        URL,
        headers=as_user(pm.id),
        json={
            "code": " web-1 ",
            "name": "Website",
            "start_date": "2026-11-01",
            "target_end_date": "2026-12-01",
            "members": [{"user_id": str(dev.id), "project_role": "project_lead"}],
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["code"] == "WEB-1"  # trimmed and upper-cased
    assert body["status"] == "planned"
    assert body["version"] == 1
    assert body["created_by"] == str(pm.id)
    assert body["task_summary"]["total"] == 0
    assert {(m["user_id"], m["project_role"]) for m in body["members"]} == {
        (str(dev.id), "project_lead"),
        (str(pm.id), "project_lead"),  # the creator always leads the project
    }
    assert response.headers["location"] == f"{URL}/{body['id']}"


async def test_developer_cannot_create_project(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    dev = await make_user(session)
    response = await client.post(URL, headers=as_user(dev.id), json={"code": "AB", "name": "X"})
    assert response.status_code == 403
    assert await session.scalar(select(Project.id)) is None


async def test_create_requires_sign_in(client: httpx.AsyncClient) -> None:
    response = await client.post(URL, json={"code": "AB", "name": "X"})
    assert response.status_code == 401


async def test_duplicate_code_is_rejected_case_insensitively(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    await make_project(session, pm.id, code="DUP")

    response = await client.post(URL, headers=as_user(pm.id), json={"code": "dup", "name": "X"})

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "DUPLICATE_CODE"
    assert error["details"][0]["field"] == "code"


async def test_invalid_input_is_rejected_without_saving(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    cases = [
        {"code": "AB", "name": "   "},  # blank name
        {"code": "A", "name": "X"},  # code too short
        {"code": "bad code!", "name": "X"},  # illegal characters
        {"code": "AB", "name": "X", "status": "nonsense"},
        {"code": "AB", "name": "X", "start_date": "2026-12-01", "target_end_date": "2026-11-01"},
        {"code": "AB", "name": "X", "unknown_field": 1},
    ]
    for payload in cases:
        response = await client.post(URL, headers=as_user(pm.id), json=payload)
        assert response.status_code == 422, payload
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert await session.scalar(select(Project.id)) is None


async def test_unknown_or_duplicate_member_rejects_whole_request(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    unknown = {"user_id": str(uuid.uuid4())}
    same = {"user_id": str(dev.id)}

    for members in ([unknown], [same, same]):
        response = await client.post(
            URL, headers=as_user(pm.id), json={"code": "AB", "name": "X", "members": members}
        )
        assert response.status_code == 422
    assert await session.scalar(select(Project.id)) is None


# --- read / list ----------------------------------------------------------------------------


async def test_developer_sees_only_member_projects(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    mine = await make_project(session, pm.id, code="MINE")
    other = await make_project(session, pm.id, code="OTHER")
    await add_member(session, mine, dev.id)

    listing = await client.get(URL, headers=as_user(dev.id))
    assert [p["code"] for p in listing.json()["items"]] == ["MINE"]
    assert listing.json()["total"] == 1

    assert (await client.get(f"{URL}/{mine.id}", headers=as_user(dev.id))).status_code == 200
    hidden = await client.get(f"{URL}/{other.id}", headers=as_user(dev.id))
    assert hidden.status_code == 404  # existence is not revealed


async def test_pm_sees_all_projects_with_search_status_and_paging(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    alpha = await make_project(session, pm.id, code="ALPHA")
    alpha.name = "Portal rebuild"
    alpha.status = "active"
    await make_project(session, pm.id, code="BETA")
    await make_project(session, pm.id, code="GAMMA")
    await session.flush()
    headers = as_user(pm.id)

    assert (await client.get(URL, headers=headers)).json()["total"] == 3
    by_name = await client.get(URL, headers=headers, params={"q": "rebuild"})
    assert [p["code"] for p in by_name.json()["items"]] == ["ALPHA"]
    by_code = await client.get(URL, headers=headers, params={"q": "bet"})
    assert [p["code"] for p in by_code.json()["items"]] == ["BETA"]
    wildcard = await client.get(URL, headers=headers, params={"q": "%"})
    assert wildcard.json()["total"] == 0  # '%' is a literal, not a wildcard
    active = await client.get(URL, headers=headers, params={"status": "active"})
    assert [p["code"] for p in active.json()["items"]] == ["ALPHA"]
    page = await client.get(URL, headers=headers, params={"page": 2, "page_size": 2})
    assert [p["code"] for p in page.json()["items"]] == ["GAMMA"]
    assert page.json()["total"] == 3
    assert (await client.get(URL, headers=headers, params={"page_size": 500})).status_code == 422


async def test_task_summary_has_every_count_the_frontend_shows(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id, code="TSKS")
    today = datetime.now(UTC).date()
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    # (status name, due date, archived)
    tasks = [
        ("To do", yesterday, False),  # overdue
        ("In progress", tomorrow, False),
        ("Code review", tomorrow, False),  # also counts as in progress (same category)
        ("Blocked", yesterday, False),  # blocked and overdue
        ("Done", yesterday, False),  # done, so not overdue
        ("Done", None, False),
        ("To do", yesterday, True),  # archived, ignored
    ]
    for number, (status, due, archived) in enumerate(tasks, start=1):
        await make_task(
            session,
            project,
            pm.id,
            status=status,
            title=f"t{number}",
            due_date=due,
            blocked_reason="waiting" if status == "Blocked" else None,
            archived_at=datetime.now(UTC) if archived else None,
        )
    await session.flush()
    expected = {
        "total": 6,
        "completed": 2,
        "in_progress": 2,
        "blocked": 1,
        "overdue": 2,
        "completion_percent": 33,
    }

    listing = await client.get(URL, headers=as_user(pm.id))
    detail = await client.get(f"{URL}/{project.id}", headers=as_user(pm.id))

    assert listing.json()["items"][0]["task_summary"] == expected
    assert detail.json()["task_summary"] == expected


async def test_project_without_tasks_has_zero_summary(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id)

    detail = await client.get(f"{URL}/{project.id}", headers=as_user(pm.id))

    assert detail.json()["task_summary"] == {
        "total": 0,
        "completed": 0,
        "in_progress": 0,
        "blocked": 0,
        "overdue": 0,
        "completion_percent": 0,
    }


async def test_unknown_project_is_404_and_bad_id_is_422(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    assert (await client.get(f"{URL}/{uuid.uuid4()}", headers=as_user(pm.id))).status_code == 404
    assert (await client.get(f"{URL}/not-a-uuid", headers=as_user(pm.id))).status_code == 422


# --- update ---------------------------------------------------------------------------------


async def test_pm_updates_project_and_version_increases(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id, code="UPD")

    response = await client.patch(
        f"{URL}/{project.id}",
        headers=as_user(pm.id),
        json={"version": 1, "status": "active"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "active"
    assert body["code"] == "UPD"
    assert body["version"] == 2


async def test_patch_can_clear_optional_fields(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id)
    project.category = "old"
    await session.flush()

    response = await client.patch(
        f"{URL}/{project.id}",
        headers=as_user(pm.id),
        json={"version": project.version, "category": None},
    )

    assert response.status_code == 200
    assert response.json()["category"] is None
    assert response.json()["name"] == "Test project"  # untouched


async def test_a_new_code_counts_from_now_on(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id, code="OLD")
    task = await make_task(session, project, pm.id)
    await session.commit()
    await session.refresh(project)
    url, headers = f"{URL}/{project.id}", as_user(pm.id)
    before = (await client.get(url, headers=headers)).json()

    changed = await client.patch(
        url, headers=headers, json={"version": before["version"], "code": " new-1 "}
    )

    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert (body["code"], body["version"]) == ("NEW-1", before["version"] + 1)
    moved = {"code", "version", "updated_at"}
    assert {k: v for k, v in body.items() if k not in moved} == {
        k: v for k, v in before.items() if k not in moved
    }
    # The task keeps its key; the next one takes the new code and goes on counting.
    await session.refresh(task)
    assert (task.key, task.project_id) == ("OLD-1", project.id)
    made = await client.post(f"{url}/tasks", headers=headers, json={"title": "Next"})
    assert made.json()["key"] == "NEW-1-2"
    found = await client.get(URL, headers=headers, params={"q": "new-1"})
    assert [p["id"] for p in found.json()["items"]] == [str(project.id)]

    # The same code again, with a status, is no change of the code: one audit record.
    again = await client.patch(
        url, headers=headers, json={"version": body["version"], "code": "new-1", "status": "active"}
    )
    assert (again.status_code, again.json()["status"]) == (200, "active")
    events = await session.scalars(
        select(AuditEvent).where(AuditEvent.action == "project.code_changed")
    )
    assert [(e.actor_id, e.project_id, e.before, e.after) for e in events] == [
        (pm.id, project.id, {"code": "OLD"}, {"code": "NEW-1"})
    ]


async def test_invalid_or_taken_codes_are_refused(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    await make_project(session, pm.id, code="TAKEN")
    project = await make_project(session, pm.id, code="KEEP")
    await session.commit()
    url, headers = f"{URL}/{project.id}", as_user(pm.id)

    for value in (None, "", "  ", "X", "-AB", "A B", "ÄÖ", "A" * 21):
        refused = await client.patch(url, headers=headers, json={"version": 1, "code": value})
        error = refused.json()["error"]
        assert (refused.status_code, error["code"]) == (422, "VALIDATION_ERROR"), value
        assert error["details"][0]["field"] == "code"
    # Nothing of the request is saved.
    taken = await client.patch(
        url, headers=headers, json={"version": 1, "code": "taken", "status": "active"}
    )
    error = taken.json()["error"]
    assert (taken.status_code, error["code"]) == (409, "DUPLICATE_CODE")
    assert error["details"][0]["field"] == "code"
    after = (await client.get(url, headers=headers)).json()
    assert (after["code"], after["status"], after["version"]) == ("KEEP", "planned", 1)


async def test_only_who_manages_the_project_changes_its_code(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id, code="KEEP")
    organisation = Organisation(name="Acme")
    session.add(organisation)
    await session.flush()
    project.project_type, project.client_organisation_id = "external", organisation.id
    others = {
        role: await make_user(session, role)
        for role in (
            GlobalRole.DEVELOPER,
            GlobalRole.ACCOUNT_MANAGER,
            GlobalRole.ADMIN,
            GlobalRole.CLIENT,
        )
    }
    await add_member(session, project, others[GlobalRole.DEVELOPER].id)
    session.add(
        OrganisationAccountManager(
            organisation_id=organisation.id, user_id=others[GlobalRole.ACCOUNT_MANAGER].id
        )
    )
    other_pm = await make_user(session, GlobalRole.PM)
    manager = await make_user(session, GlobalRole.MANAGER)
    await session.commit()
    url, version = f"{URL}/{project.id}", project.version

    for user in (*others.values(), other_pm):
        for body in ({"code": "NEW"}, {"code": "NEW", "status": "active"}):
            refused = await client.patch(
                url, headers=as_user(user.id), json={"version": version, **body}
            )
            assert refused.status_code in (403, 404), user.global_role
    await session.refresh(project)
    assert (project.code, project.status) == ("KEEP", "planned")
    # The Account Manager still changes the status alone.
    status = await client.patch(
        url,
        headers=as_user(others[GlobalRole.ACCOUNT_MANAGER].id),
        json={"version": version, "status": "active"},
    )
    assert status.status_code == 200
    changed = await client.patch(
        url, headers=as_user(manager.id), json={"version": version + 1, "code": "NEW"}
    )
    assert (changed.status_code, changed.json()["code"]) == (200, "NEW")


async def test_stale_version_gives_409(client: httpx.AsyncClient, session: AsyncSession) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id)
    url, headers = f"{URL}/{project.id}", as_user(pm.id)

    assert (
        await client.patch(url, headers=headers, json={"version": 1, "status": "active"})
    ).status_code == 200
    stale = await client.patch(url, headers=headers, json={"version": 1, "status": "on_hold"})

    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"


async def test_null_status_or_priority_is_rejected(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id)
    for payload in ({"status": None}, {"priority": None}):
        response = await client.patch(
            f"{URL}/{project.id}", headers=as_user(pm.id), json={"version": 1, **payload}
        )
        assert response.status_code == 422


async def test_developer_cannot_update_or_archive(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    project = await make_project(session, pm.id)
    await add_member(session, project, dev.id)
    url, headers = f"{URL}/{project.id}", as_user(dev.id)

    assert (
        await client.patch(url, headers=headers, json={"version": 1, "name": "Z"})
    ).status_code == 403
    assert (await client.delete(url, headers=headers)).status_code == 403
    await session.refresh(project)
    assert project.name == "Test project"
    assert project.archived_at is None


async def test_non_member_developer_gets_404_on_write(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    project = await make_project(session, pm.id)
    url, headers = f"{URL}/{project.id}", as_user(dev.id)

    assert (await client.patch(url, headers=headers, json={"version": 1})).status_code == 404
    assert (await client.delete(url, headers=headers)).status_code == 404


# --- archive --------------------------------------------------------------------------------


async def test_archive_hides_project_but_keeps_data(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    project = await make_project(session, pm.id, code="OLD")
    await add_member(session, project, dev.id)
    url = f"{URL}/{project.id}"

    assert (await client.delete(url, headers=as_user(pm.id))).status_code == 204
    assert (await client.delete(url, headers=as_user(pm.id))).status_code == 204  # idempotent

    assert (await client.get(URL, headers=as_user(pm.id))).json()["total"] == 0
    with_archived = await client.get(URL, headers=as_user(pm.id), params={"include_archived": True})
    assert [p["code"] for p in with_archived.json()["items"]] == ["OLD"]
    assert with_archived.json()["items"][0]["archived_at"] is not None
    assert (await client.get(url, headers=as_user(pm.id))).status_code == 200
    # Developers never see it, even with the flag.
    dev_list = await client.get(URL, headers=as_user(dev.id), params={"include_archived": True})
    assert dev_list.json()["total"] == 0
    assert (await client.get(url, headers=as_user(dev.id))).status_code == 404

    row = await session.scalar(select(Project).where(Project.code == "OLD"))
    assert row is not None  # never physically deleted


async def test_archived_project_cannot_be_edited(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id)
    await client.delete(f"{URL}/{project.id}", headers=as_user(pm.id))

    response = await client.patch(
        f"{URL}/{project.id}", headers=as_user(pm.id), json={"version": 1, "name": "Nope"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROJECT_ARCHIVED"


# --- members --------------------------------------------------------------------------------


async def test_member_lifecycle(client: httpx.AsyncClient, session: AsyncSession) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    project = await make_project(session, pm.id)
    base, headers = f"{URL}/{project.id}/members", as_user(pm.id)

    added = await client.post(base, headers=headers, json={"user_id": str(dev.id)})
    assert added.status_code == 201
    assert added.json()["project_role"] == "developer"

    again = await client.post(base, headers=headers, json={"user_id": str(dev.id)})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "ALREADY_MEMBER"

    promoted = await client.patch(
        f"{base}/{dev.id}", headers=headers, json={"project_role": "project_lead"}
    )
    assert promoted.status_code == 200
    assert promoted.json()["project_role"] == "project_lead"

    listing = await client.get(base, headers=as_user(dev.id))  # members may see the team
    assert {m["user_id"] for m in listing.json()} == {str(dev.id), str(pm.id)}

    assert (await client.delete(f"{base}/{dev.id}", headers=headers)).status_code == 204
    assert (await client.delete(f"{base}/{dev.id}", headers=headers)).status_code == 404
    assert (await client.get(base, headers=as_user(dev.id))).status_code == 404  # access is gone


async def test_unknown_user_cannot_be_added(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id)

    response = await client.post(
        f"{URL}/{project.id}/members", headers=as_user(pm.id), json={"user_id": str(uuid.uuid4())}
    )

    assert response.status_code == 422


async def test_developer_cannot_manage_members(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    other = await make_user(session)
    project = await make_project(session, pm.id)
    await add_member(session, project, dev.id)
    base, headers = f"{URL}/{project.id}/members", as_user(dev.id)

    assert (
        await client.post(base, headers=headers, json={"user_id": str(other.id)})
    ).status_code == 403
    assert (
        await client.patch(
            f"{base}/{dev.id}", headers=headers, json={"project_role": "project_lead"}
        )
    ).status_code == 403
    assert (await client.delete(f"{base}/{dev.id}", headers=headers)).status_code == 403


async def test_removing_member_unassigns_their_tasks(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    project = await make_project(session, pm.id)
    await add_member(session, project, dev.id)
    task = await make_task(session, project, pm.id, assignee_id=dev.id)

    response = await client.delete(f"{URL}/{project.id}/members/{dev.id}", headers=as_user(pm.id))

    assert response.status_code == 204
    await session.refresh(task)
    assert task.assignee_id is None
    assert task.version == 2


# --- cancelled projects ---------------------------------------------------------------------


async def test_project_can_be_created_cancelled_and_reopened(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    headers = as_user(pm.id)

    created = await client.post(
        URL, headers=headers, json={"code": "CAN", "name": "Stopped", "status": "cancelled"}
    )
    assert created.status_code == 201 and created.json()["status"] == "cancelled"
    project_id = created.json()["id"]

    fetched = await client.get(f"{URL}/{project_id}", headers=headers)
    assert fetched.json()["status"] == "cancelled"
    listed = await client.get(URL, headers=headers, params={"status": "cancelled"})
    assert [p["code"] for p in listed.json()["items"]] == ["CAN"]

    reopened = await client.patch(
        f"{URL}/{project_id}", headers=headers, json={"version": 1, "status": "active"}
    )
    assert reopened.status_code == 200 and reopened.json()["status"] == "active"

    again = await client.patch(
        f"{URL}/{project_id}", headers=headers, json={"version": 2, "status": "cancelled"}
    )
    assert again.json()["status"] == "cancelled"


async def test_cancelled_project_keeps_its_tasks_inside_the_project(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id, code="KEEP")
    await make_task(session, project, pm.id, title="Still here")
    project.status = "cancelled"
    await session.flush()

    response = await client.get(f"{URL}/{project.id}/tasks", headers=as_user(pm.id))

    assert [t["title"] for t in response.json()["items"]] == ["Still here"]
    detail = await client.get(f"{URL}/{project.id}", headers=as_user(pm.id))
    assert detail.json()["task_summary"]["total"] == 1


async def test_cancelled_project_is_read_only_until_reopened(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    other = await make_user(session)
    project = await make_project(session, pm.id, code="RO")
    await add_member(session, project, dev.id)
    task = await make_task(session, project, pm.id, assignee_id=dev.id)
    project.status = "cancelled"
    await session.flush()
    pm_h, dev_h = as_user(pm.id), as_user(dev.id)
    tasks_url = f"/api/v1/tasks/{task.id}"
    statuses_url = f"{URL}/{project.id}/statuses"

    blocked_writes = [
        client.post(f"{URL}/{project.id}/tasks", headers=pm_h, json={"title": "new"}),
        client.patch(tasks_url, headers=pm_h, json={"version": 1, "title": "x"}),
        client.patch(tasks_url, headers=dev_h, json={"version": 1, "priority": "high"}),
        client.put(f"{tasks_url}/assignee", headers=pm_h, json={"version": 1, "assignee_id": None}),
        client.post(f"{tasks_url}/comments", headers=dev_h, json={"body": "hi"}),
        client.post(f"{tasks_url}/attachments/link", headers=pm_h, json={"url": "https://a.b"}),
        client.delete(tasks_url, headers=pm_h),
        client.post(statuses_url, headers=pm_h, json={"name": "QA", "category": "todo"}),
        client.post(f"{URL}/{project.id}/members", headers=pm_h, json={"user_id": str(other.id)}),
        client.delete(f"{URL}/{project.id}/members/{dev.id}", headers=pm_h),
    ]
    for call in blocked_writes:
        response = await call
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "PROJECT_CANCELLED"

    # reading still works for members
    assert (await client.get(tasks_url, headers=dev_h)).status_code == 200
    assert (await client.get(f"{URL}/{project.id}", headers=dev_h)).status_code == 200

    # the PM reopens it, then writes work again
    version = (await client.get(f"{URL}/{project.id}", headers=pm_h)).json()["version"]
    reopened = await client.patch(
        f"{URL}/{project.id}", headers=pm_h, json={"version": version, "status": "active"}
    )
    assert reopened.status_code == 200
    edited = await client.patch(tasks_url, headers=pm_h, json={"version": 1, "title": "x"})
    assert edited.status_code == 200


async def test_removing_a_member_records_unassignment_in_task_history(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM)
    dev = await make_user(session)
    project = await make_project(session, pm.id, code="HIS")
    await add_member(session, project, dev.id)
    task = await make_task(session, project, pm.id, assignee_id=dev.id)

    removed = await client.delete(f"{URL}/{project.id}/members/{dev.id}", headers=as_user(pm.id))
    assert removed.status_code == 204

    history = await client.get(f"/api/v1/tasks/{task.id}/activity", headers=as_user(pm.id))
    entry = history.json()["items"][0]
    assert entry["action"] == "updated" and entry["actor"]["id"] == str(pm.id)
    assert entry["changes"] == {"assignee": [dev.name, None]}
