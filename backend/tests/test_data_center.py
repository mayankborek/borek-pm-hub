"""Data Management Center: who gets in, who removes a document, attachments and their integrity.

Everything goes through the production routes.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.access_policy.models import ProjectPermissionSetting
from app.audit.models import AuditEvent
from app.common.enums import GlobalRole, ProjectRole
from app.core import storage
from app.core.config import get_settings
from app.core.errors import AppError
from app.data_center import documents, messages
from app.data_center.access import resolve_access
from app.data_center.models import ProjectDocument, ProjectMessage, ProjectMessageAttachment
from app.data_center.schemas import MAX_MESSAGE
from app.notifications.models import Notification
from app.organisations.models import Organisation, OrganisationAccountManager
from app.projects.models import Project, ProjectMember
from app.users.models import User
from tests.conftest import make_project, make_user
from tests.test_auth import HEADER, build_app, client_for

ROLES = ("client", "pm", "am", "manager")


class World:
    client: User  # contact of Acme
    colleague: User  # another contact of Acme
    other_client: User  # contact of Globex
    pm: User  # leads acme, globex and internal
    second_pm: User  # also leads acme
    other_pm: User  # in no project
    member_pm: User  # a plain member of acme, not a lead
    am: User  # Account Manager of Acme
    other_am: User  # Account Manager of Globex
    manager: User
    dev: User  # member of every project
    lead_dev: User  # project lead of acme, but a Developer
    admin: User
    acme: Project
    globex: Project
    internal: Project


@pytest_asyncio.fixture
async def http(
    session: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path))
    app = build_app(session)
    async with client_for(app) as client:
        yield client


@pytest_asyncio.fixture
async def world(session: AsyncSession) -> World:
    w = World()
    acme = Organisation(name="Acme", type="client")
    globex = Organisation(name="Globex", type="client")
    session.add_all([acme, globex])
    await session.flush()
    for name, role in {
        "client": GlobalRole.CLIENT,
        "colleague": GlobalRole.CLIENT,
        "other_client": GlobalRole.CLIENT,
        "pm": GlobalRole.PM,
        "second_pm": GlobalRole.PM,
        "other_pm": GlobalRole.PM,
        "member_pm": GlobalRole.PM,
        "am": GlobalRole.ACCOUNT_MANAGER,
        "other_am": GlobalRole.ACCOUNT_MANAGER,
        "manager": GlobalRole.MANAGER,
        "dev": GlobalRole.DEVELOPER,
        "lead_dev": GlobalRole.DEVELOPER,
        "admin": GlobalRole.ADMIN,
    }.items():
        user = await make_user(session, role, f"{name}@t.example")
        user.name = name
        setattr(w, name, user)
    w.client.organisation_id = w.colleague.organisation_id = acme.id
    w.other_client.organisation_id = globex.id
    session.add_all(
        [
            OrganisationAccountManager(organisation_id=acme.id, user_id=w.am.id),
            OrganisationAccountManager(organisation_id=globex.id, user_id=w.other_am.id),
        ]
    )
    w.acme = await make_project(session, w.pm.id, "ACM")
    w.globex = await make_project(session, w.pm.id, "GLO")
    w.internal = await make_project(session, w.pm.id, "INT")
    for project, organisation in ((w.acme, acme), (w.globex, globex)):
        project.project_type = "external"
        project.client_organisation_id = organisation.id
    lead, plain = ProjectRole.PROJECT_LEAD, ProjectRole.DEVELOPER
    session.add_all(
        ProjectMember(project_id=project.id, user_id=user.id, project_role=role)
        for project, user, role in (
            (w.acme, w.second_pm, lead),
            (w.acme, w.lead_dev, lead),
            (w.acme, w.member_pm, plain),
            (w.acme, w.dev, plain),
            (w.globex, w.dev, plain),
            (w.internal, w.dev, plain),
        )
    )
    await session.commit()
    return w


async def call(
    http: httpx.AsyncClient, user: User, method: str, project: Project, tail: str, **kwargs: Any
) -> httpx.Response:
    """The client's or the staff route, by the user's role."""
    base = "/api/v1/client" if user.global_role == GlobalRole.CLIENT else "/api/v1"
    return await http.request(
        method, f"{base}/projects/{project.id}/{tail}", headers={HEADER: str(user.id)}, **kwargs
    )


async def names(http: httpx.AsyncClient, user: User, project: Project, **params: Any) -> list[str]:
    response = await call(http, user, "GET", project, "documents", params=params)
    assert response.status_code == 200, response.text
    return [d["file_name"] for d in response.json()["items"]]


async def chat(
    http: httpx.AsyncClient, user: User, project: Project, **params: Any
) -> list[dict[str, Any]]:
    response = await call(http, user, "GET", project, "messages", params=params)
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


async def send(
    http: httpx.AsyncClient, user: User, project: Project, *files: tuple[str, bytes], **data: Any
) -> httpx.Response:
    parts = [("files", (name, content)) for name, content in files]
    return await call(http, user, "POST", project, "messages", data=data, files=parts or None)


async def reload(session: AsyncSession, world: World) -> None:
    """The tests share one session; a real request ends with its own (nothing committed)."""
    await session.rollback()
    for row in (world.client, world.pm, world.acme):
        await session.refresh(row)


def view_off(w: World, user: User) -> ProjectPermissionSetting:
    """The administrator switched this person's view of the Acme project off."""
    return ProjectPermissionSetting(
        project_id=w.acme.id,
        user_id=user.id,
        permission="view_project",
        enabled=False,
        updated_by=w.admin.id,
    )


async def upload(
    http: httpx.AsyncClient,
    user: User,
    project: Project,
    name: str = "brief.pdf",
    data: bytes = b"%PDF-1",
) -> httpx.Response:
    files = {"file": (name, data, "text/html")}
    return await call(http, user, "POST", project, "documents", files=files)


async def every_operation(
    http: httpx.AsyncClient, user: User, project: Project, document_id: str
) -> list[int]:
    """The status codes of all six operations, as this user."""
    responses = [
        await call(http, user, "GET", project, "documents"),
        await upload(http, user, project),
        await call(http, user, "GET", project, f"documents/{document_id}/download"),
        await call(http, user, "DELETE", project, f"documents/{document_id}"),
        await call(http, user, "GET", project, "messages"),
        await call(http, user, "POST", project, "messages", data={"body": "Hello"}),
    ]
    return [r.status_code for r in responses]


# --- access ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ROLES)
async def test_the_four_roles_read_and_add_documents_and_messages(
    http: httpx.AsyncClient, world: World, role: str
) -> None:
    user = getattr(world, role)
    shared = await upload(http, world.pm, world.acme, "plan.docx", b"plan")
    assert shared.status_code == 201, shared.text

    added = await upload(http, user, world.acme, "notes.txt", b"hello")
    assert added.status_code == 201, added.text
    body = added.json()
    assert (body["file_name"], body["content_type"], body["size_bytes"]) == (
        "notes.txt",
        "text/plain",  # from the name, not the type the client claimed
        5,
    )
    assert body["uploaded_by"] == {"id": str(user.id), "name": role, "role": user.global_role}
    sent = await call(http, user, "POST", world.acme, "messages", data={"body": " Hi "})
    assert sent.status_code == 201, sent.text
    assert sent.json()["body"] == "Hi"
    assert sent.json()["sender"]["role"] == user.global_role

    for reader in ROLES:
        reads = getattr(world, reader)
        assert await names(http, reads, world.acme) == ["notes.txt", "plan.docx"]
        path = f"documents/{shared.json()['id']}/download"
        file = await call(http, reads, "GET", world.acme, path)
        assert file.content == b"plan"
        assert file.headers["content-disposition"] == 'attachment; filename="plan.docx"'
        assert file.headers["x-content-type-options"] == "nosniff"
        seen = (await call(http, reads, "GET", world.acme, "messages")).json()["items"]
        assert [m["id"] for m in seen] == [sent.json()["id"]]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("dev", 403),  # a member, but a Developer
        ("lead_dev", 403),  # even as project lead
        ("member_pm", 403),  # a PM who does not lead the project has a developer's rights
        ("other_pm", 404),
        ("other_client", 404),
        ("other_am", 404),
        ("admin", 404),
    ],
)
async def test_everyone_else_is_refused_on_every_operation(
    http: httpx.AsyncClient, session: AsyncSession, world: World, name: str, expected: int
) -> None:
    document = (await upload(http, world.pm, world.acme)).json()
    codes = await every_operation(http, getattr(world, name), world.acme, document["id"])
    assert codes == [expected] * 6
    assert await session.scalar(select(func.count(ProjectDocument.id))) == 1
    assert await session.scalar(select(func.count(ProjectMessage.id))) == 0


@pytest.mark.parametrize(
    ("name", "expected"),
    [("pm", 409), ("manager", 409), ("am", 403), ("dev", 403), ("client", 404)],
)
async def test_internal_projects_do_not_have_one(
    http: httpx.AsyncClient, world: World, name: str, expected: int
) -> None:
    codes = await every_operation(http, getattr(world, name), world.internal, str(uuid.uuid4()))
    assert codes == [expected] * 6


async def test_a_document_of_another_project_is_not_found(
    http: httpx.AsyncClient, world: World
) -> None:
    """The PM leads both projects: the document still only exists in its own."""
    theirs = (await upload(http, world.other_client, world.globex, "secret.pdf")).json()
    path = f"documents/{theirs['id']}"
    for user in (world.client, world.pm, world.am, world.manager):
        opened = await call(http, user, "GET", world.acme, f"{path}/download")
        assert opened.status_code == 404
        assert (await call(http, user, "DELETE", world.acme, path)).status_code == 404
        body = {"body": "Look", "document_ids": [theirs["id"]]}
        refused = await call(http, user, "POST", world.acme, "messages", data=body)
        assert refused.status_code == 422
        assert await names(http, user, world.acme) == []
        assert (await call(http, user, "GET", world.acme, "messages")).json()["items"] == []


async def test_role_sender_and_project_are_never_taken_from_the_request(
    http: httpx.AsyncClient, world: World
) -> None:
    for extra in (
        {"sender_role": "manager"},
        {"sender_id": str(world.manager.id)},
        {"project_id": str(world.globex.id)},
    ):
        body = {"body": "Hello", **extra}
        sent = (await call(http, world.client, "POST", world.acme, "messages", data=body)).json()
        assert sent["sender"] == {"id": str(world.client.id), "name": "client", "role": "client"}
    assert len(await chat(http, world.pm, world.acme)) == 3
    assert await chat(http, world.pm, world.globex) == []


async def test_a_person_whose_project_view_is_switched_off_is_refused(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    session.add(view_off(world, world.am))
    await session.commit()
    assert (await call(http, world.am, "GET", world.acme, "documents")).status_code == 403


async def test_each_side_uses_its_own_routes(http: httpx.AsyncClient, world: World) -> None:
    project = f"projects/{world.acme.id}/documents"
    client, manager = {HEADER: str(world.client.id)}, {HEADER: str(world.manager.id)}
    assert (await http.get(f"/api/v1/{project}", headers=client)).status_code == 404
    assert (await http.get(f"/api/v1/client/{project}", headers=manager)).status_code == 403
    for path in (project, f"client/{project}"):
        assert (await http.get(f"/api/v1/{path}")).status_code == 401


async def test_every_document_is_reachable_and_searchable_page_by_page(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    session.add_all(
        ProjectDocument(
            project_id=world.acme.id,
            file_name=f"file-{n:03}.pdf" if n else "Oldest 100%_final.pdf",
            storage_key="k",
            content_type="application/pdf",
            size_bytes=1,
            uploaded_by=world.am.id if n % 2 else world.client.id,
            uploader_role="account_manager" if n % 2 else "client",
            created_at=start + timedelta(minutes=n),
        )
        for n in range(520)
    )
    await session.commit()
    seen: list[str] = []
    for page in (1, 2, 3):
        seen += await names(http, world.client, world.acme, page=page, page_size=200)
    assert len(seen) == len(set(seen)) == 520
    assert (seen[0], seen[-1]) == ("file-519.pdf", "Oldest 100%_final.pdf")

    for q in ("oldest", "100%", "%_f"):  # case-insensitive; % and _ are plain characters
        assert await names(http, world.pm, world.acme, q=q) == ["Oldest 100%_final.pdf"]
    assert await names(http, world.pm, world.acme, q="nothing") == []
    listed = await call(
        http, world.pm, "GET", world.acme, "documents", params={"q": "client", "page_size": 10}
    )
    body = listed.json()
    assert (body["total"], len(body["items"]), body["can_upload"]) == (260, 10, True)
    assert "storage_key" not in listed.text


async def test_the_client_stays_fixed_before_and_after_sharing(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    acme, globex = world.acme, world.globex.client_organisation_id

    async def patch(**changes: Any) -> httpx.Response:
        await session.refresh(acme)
        return await http.patch(
            f"/api/v1/projects/{acme.id}",
            headers={HEADER: str(world.manager.id)},
            json={"version": acme.version, **changes},
        )

    # Project details are locked from creation, including before anything is shared.
    original = str(acme.client_organisation_id)
    refused = await patch(client_organisation_id=str(globex))
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "PROJECT_DETAILS_LOCKED"
    assert (await patch(client_organisation_id=original)).status_code == 200

    document = (await upload(http, world.client, acme)).json()
    removed = await call(http, world.client, "DELETE", acme, f"documents/{document['id']}")
    assert removed.status_code == 204
    for changes in (
        {"client_organisation_id": str(globex)},
        {"client_organisation_id": None, "type": "internal"},
    ):
        refused = await patch(**changes)
        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "PROJECT_DETAILS_LOCKED"
    # Names stay locked too; delivery priority remains editable.
    assert (await patch(name="New", client_organisation_id=original)).status_code == 409
    assert (await patch(priority="high", client_organisation_id=original)).status_code == 200
    assert (await call(http, world.other_client, "GET", acme, "documents")).status_code == 404


async def test_a_message_keeps_the_client_fixed(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await call(http, world.pm, "POST", world.acme, "messages", data={"body": "Hi"})
    await session.refresh(world.acme)
    refused = await http.patch(
        f"/api/v1/projects/{world.acme.id}",
        headers={HEADER: str(world.pm.id)},
        json={
            "version": world.acme.version,
            "client_organisation_id": str(world.globex.client_organisation_id),
        },
    )
    assert refused.json()["error"]["code"] == "PROJECT_DETAILS_LOCKED"


async def test_an_upload_and_a_client_change_wait_for_each_other(
    session: AsyncSession, world: World, test_db_url: str
) -> None:
    """Two real connections: while one has the project open for writing, the client can not be
    changed; afterwards the old client is out."""
    engine = create_async_engine(test_db_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as writer, sessions() as changer:
        await resolve_access(writer, world.client, world.acme.id, writable=True)
        await changer.execute(text("SET lock_timeout = '200ms'"))
        with pytest.raises(DBAPIError, match="lock timeout"):
            await changer.execute(
                select(Project.id).where(Project.id == world.acme.id).with_for_update()
            )
        await changer.rollback()
        await writer.commit()

        project = await changer.get(Project, world.acme.id)
        assert project is not None
        project.client_organisation_id = world.globex.client_organisation_id
        await changer.commit()
        with pytest.raises(AppError) as refused:
            await resolve_access(writer, world.client, world.acme.id, writable=True)
        assert refused.value.status_code == 404
    await engine.dispose()


async def test_a_cancelled_project_is_read_only(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    document = (await upload(http, world.client, world.acme)).json()
    assert document["can_remove"] is True
    world.acme.status = "cancelled"
    await session.commit()
    codes = await every_operation(http, world.client, world.acme, document["id"])
    assert codes == [200, 409, 200, 409, 200, 409]
    listed = (await call(http, world.client, "GET", world.acme, "documents")).json()["items"]
    assert listed[0]["can_remove"] is False


async def test_an_archived_project_is_read_only(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await send(http, world.pm, world.acme, body="Before")
    document = (await upload(http, world.pm, world.acme)).json()
    world.acme.archived_at = datetime.now(UTC)
    await session.commit()
    codes = await every_operation(http, world.pm, world.acme, document["id"])
    assert codes == [200, 409, 200, 409, 200, 409]
    listed = (await call(http, world.pm, "GET", world.acme, "messages")).json()
    assert (len(listed["items"]), listed["can_send"]) == (1, False)


# --- removal --------------------------------------------------------------------------------------


@pytest.mark.parametrize("uploader", ROLES)
async def test_only_the_uploaders_role_removes_a_document(
    http: httpx.AsyncClient, session: AsyncSession, world: World, uploader: str
) -> None:
    document = (await upload(http, getattr(world, uploader), world.acme)).json()
    path = f"documents/{document['id']}"
    for other in (r for r in ROLES if r != uploader):
        user = getattr(world, other)
        listed = (await call(http, user, "GET", world.acme, "documents")).json()["items"]
        assert listed[0]["can_remove"] is False
        assert (await call(http, user, "DELETE", world.acme, path)).status_code == 403

    # a colleague with the same role may, not only the uploader
    same_role = {"client": world.colleague, "pm": world.second_pm}
    user = same_role.get(uploader, getattr(world, uploader))
    assert (await call(http, user, "DELETE", world.acme, path)).status_code == 204
    assert await names(http, user, world.acme) == []
    assert (await call(http, user, "GET", world.acme, f"{path}/download")).status_code == 404
    assert (await call(http, user, "DELETE", world.acme, path)).status_code == 404

    row = await session.get(ProjectDocument, uuid.UUID(document["id"]))
    assert row is not None and row.archived_at is not None
    assert storage.path_for(row.storage_key).is_file()  # nothing is physically deleted


async def test_the_role_at_upload_time_counts(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    document = (await upload(http, world.second_pm, world.acme)).json()
    world.second_pm.global_role = GlobalRole.MANAGER.value
    await session.commit()
    path = f"documents/{document['id']}"
    assert (await call(http, world.second_pm, "DELETE", world.acme, path)).status_code == 403
    assert (await call(http, world.pm, "DELETE", world.acme, path)).status_code == 204


# --- attachments and integrity --------------------------------------------------------------------


async def test_an_attached_file_is_one_document_and_stays_visible_as_removed(
    http: httpx.AsyncClient, session: AsyncSession, world: World, tmp_path: Path
) -> None:
    document = (await upload(http, world.client, world.acme, "scope.pdf")).json()
    body = {"body": "The scope", "document_ids": [document["id"], document["id"]]}
    first = await call(http, world.client, "POST", world.acme, "messages", data=body)
    second = await call(http, world.pm, "POST", world.acme, "messages", data=body)
    assert first.status_code == 201 and second.status_code == 201, first.text + second.text
    attachment = {
        "document_id": document["id"],
        "file_name": "scope.pdf",
        "content_type": "application/pdf",
        "size_bytes": 6,
        "removed": False,
    }
    assert first.json()["attachments"] == [attachment]
    listed = (await call(http, world.am, "GET", world.acme, "documents")).json()["items"]
    assert [d["id"] for d in listed] == [document["id"]]
    assert len(list(tmp_path.iterdir())) == 1  # stored once, attached twice

    path = f"documents/{document['id']}"
    assert (await call(http, world.client, "DELETE", world.acme, path)).status_code == 204
    seen = (await call(http, world.am, "GET", world.acme, "messages")).json()["items"]
    assert [m["body"] for m in seen] == ["The scope", "The scope"]
    assert [m["attachments"] for m in seen] == [[{**attachment, "removed": True}]] * 2
    again = await call(http, world.client, "POST", world.acme, "messages", data=body)
    assert again.status_code == 422
    assert await session.scalar(select(func.count(ProjectMessage.id))) == 2


async def test_the_database_refuses_broken_rows(session: AsyncSession, world: World) -> None:
    def document(project: Project, role: str = "pm") -> ProjectDocument:
        return ProjectDocument(
            project_id=project.id,
            file_name="a.pdf",
            storage_key="k",
            content_type="application/pdf",
            size_bytes=1,
            uploaded_by=world.pm.id,
            uploader_role=role,
        )

    mine, theirs = document(world.acme), document(world.globex)
    message = ProjectMessage(
        project_id=world.acme.id, sender_id=world.pm.id, sender_role="pm", body="x"
    )
    session.add_all([mine, theirs, message])
    await session.commit()
    # ids up front: a rollback below expires the objects
    acme, globex = world.acme.id, world.globex.id
    pm, message_id, mine_id, theirs_id = world.pm.id, message.id, mine.id, theirs.id

    def link(document_id: uuid.UUID, project_id: uuid.UUID) -> ProjectMessageAttachment:
        return ProjectMessageAttachment(
            message_id=message_id, document_id=document_id, project_id=project_id
        )

    developer_document = document(world.acme, "developer")
    developer_message = ProjectMessage(
        project_id=acme, sender_id=pm, sender_role="developer", body="x"
    )
    for name, row in {
        "document of another project": link(theirs_id, acme),
        "message of another project": link(theirs_id, globex),
        "unknown document": link(uuid.uuid4(), acme),
        "developer document": developer_document,
        "developer message": developer_message,
    }.items():
        session.add(row)
        with pytest.raises(IntegrityError):
            await session.flush()
            pytest.fail(name)
        await session.rollback()
    session.add(link(mine_id, acme))
    await session.commit()


async def test_upload_uses_the_shared_checks(
    http: httpx.AsyncClient, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert get_settings().max_upload_mb == 25
    assert (await upload(http, world.client, world.acme, "run.exe", b"MZ")).status_code == 415
    assert (await upload(http, world.client, world.acme, "empty.pdf", b"")).status_code == 422
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = b"x" * (1024 * 1024 + 1)
    assert (await upload(http, world.client, world.acme, "big.pdf", big)).status_code == 413
    assert list(tmp_path.iterdir()) == []


async def test_a_failed_save_leaves_no_file(
    http: httpx.AsyncClient,
    session: AsyncSession,
    world: World,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken(*_: Any) -> None:
        raise RuntimeError("database gone")

    kept = (await upload(http, world.client, world.acme, "kept.pdf")).json()
    with monkeypatch.context() as patched:
        patched.setattr(documents.notifications, "project_document_added", broken)
        assert (await upload(http, world.client, world.acme, "lost.pdf")).status_code == 500
        await reload(session, world)
        patched.undo()
        patched.setattr(session, "commit", broken)
        assert (await upload(http, world.client, world.acme, "lost.pdf")).status_code == 500
    await reload(session, world)
    assert len(list(tmp_path.iterdir())) == 1
    assert await names(http, world.pm, world.acme) == [kept["file_name"]]


async def test_a_missing_file_is_a_clear_404_and_not_logged_as_a_download(
    http: httpx.AsyncClient, session: AsyncSession, world: World, tmp_path: Path
) -> None:
    document = (await upload(http, world.client, world.acme)).json()
    for stored in tmp_path.iterdir():
        stored.unlink()
    path = f"documents/{document['id']}/download"
    missing = await call(http, world.pm, "GET", world.acme, path)
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "FILE_MISSING")
    actions = await session.scalars(select(AuditEvent.action))
    assert "project_document.downloaded" not in set(actions)


async def test_odd_file_names_are_cleaned_and_safe_in_the_header(
    http: httpx.AsyncClient, world: World
) -> None:
    name = '../../Übersicht "final".pdf'
    document = (await upload(http, world.client, world.acme, name)).json()
    assert "/" not in document["file_name"]
    path = f"documents/{document['id']}/download"
    header = (await call(http, world.pm, "GET", world.acme, path)).headers["content-disposition"]
    assert header.startswith("attachment; filename*=utf-8''%C3%9Cbersicht")
    assert header.isascii()


# --- messages with files --------------------------------------------------------------------------


async def test_text_files_or_both_but_not_nothing(
    http: httpx.AsyncClient, session: AsyncSession, world: World, tmp_path: Path
) -> None:
    text_only = await send(http, world.client, world.acme, body=" One\r\ntwo <b>x</b> ")
    assert text_only.json()["body"] == "One\ntwo <b>x</b>"  # as typed: the page shows plain text
    files_only = await send(http, world.pm, world.acme, ("b.pdf", b"bbb"))
    assert files_only.status_code == 201, files_only.text
    both = await send(http, world.am, world.acme, ("c.txt", b"c"), ("d.png", b"dd"), body="Both")
    for body in ({}, {"body": "  \n "}):
        empty = await send(http, world.client, world.acme, **body)
        assert empty.status_code == 422
        assert empty.json()["error"]["details"][0]["issue"] == "empty"
    assert (await send(http, world.pm, world.acme, body="x" * MAX_MESSAGE)).status_code == 201
    assert (await send(http, world.pm, world.acme, body="x" * (MAX_MESSAGE + 1))).status_code == 422
    many = [(f"{n}.txt", b"x") for n in range(21)]
    assert (await send(http, world.pm, world.acme, *many)).status_code == 422

    seen = await chat(http, world.manager, world.acme)
    assert [(m["sender"]["role"], [a["file_name"] for a in m["attachments"]]) for m in seen] == [
        ("client", []),
        ("pm", ["b.pdf"]),
        ("account_manager", ["c.txt", "d.png"]),
        ("pm", []),
    ]
    assert both.json() == seen[2]
    # each file is one document, stored once, and comes back byte for byte
    assert sorted(await names(http, world.client, world.acme)) == ["b.pdf", "c.txt", "d.png"]
    assert len(list(tmp_path.iterdir())) == 3
    path = f"documents/{seen[1]['attachments'][0]['document_id']}/download"
    assert (await call(http, world.client, "GET", world.acme, path)).content == b"bbb"
    uploads = await session.scalars(
        select(AuditEvent.actor_id).where(AuditEvent.action == "project_document.uploaded")
    )
    assert sorted(uploads) == sorted([world.pm.id, world.am.id, world.am.id])


async def test_older_messages_page_by_page(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    session.add_all(
        ProjectMessage(
            project_id=world.acme.id,
            sender_id=world.pm.id,
            sender_role="pm",
            body=str(n),
            created_at=start + timedelta(minutes=n // 3),  # several at the same moment
        )
        for n in range(520)
    )
    await session.commit()
    seen: list[dict[str, Any]] = []
    more, params = True, {"limit": 100}
    while more:
        page = (await call(http, world.client, "GET", world.acme, "messages", params=params)).json()
        seen = page["items"] + seen
        more, params = page["has_older"], {"limit": 100, "before": page["items"][0]["id"]}
    assert sorted(int(m["body"]) for m in seen) == list(range(520))
    assert [m["created_at"] for m in seen] == sorted(m["created_at"] for m in seen)
    assert len(await chat(http, world.client, world.acme)) == 50

    foreign = await call(
        http, world.pm, "GET", world.globex, "messages", params={"before": seen[0]["id"]}
    )
    assert foreign.status_code == 404


async def test_sending_again_never_saves_twice(
    http: httpx.AsyncClient, session: AsyncSession, world: World, tmp_path: Path
) -> None:
    message_id = str(uuid.uuid4())
    first = await send(http, world.client, world.acme, ("a.pdf", b"a"), id=message_id, body="Hi")
    again = await send(http, world.client, world.acme, ("a.pdf", b"a"), id=message_id, body="Hi")
    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()
    assert first.json()["id"] == message_id
    assert len(await chat(http, world.pm, world.acme)) == 1
    assert len(await names(http, world.pm, world.acme)) == len(list(tmp_path.iterdir())) == 1
    assert await bell(http, world.pm) == ["project_message.posted"]  # and none for the file

    # the id says nothing about someone else's message, also not in another project
    for user, project in ((world.colleague, world.acme), (world.other_client, world.globex)):
        taken = await send(http, user, project, id=message_id, body="Hi")
        assert (taken.status_code, taken.json()["error"]["code"]) == (409, "MESSAGE_ID_TAKEN")


async def test_the_same_message_twice_at_once(
    session: AsyncSession, world: World, test_db_url: str, tmp_path: Path
) -> None:
    """Two real connections send the same message: the second waits, then gets the first's."""
    engine = create_async_engine(test_db_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    message_id = uuid.uuid4()

    async def post() -> uuid.UUID:
        async with sessions() as own:
            user = await own.get(User, world.client.id)
            assert user is not None
            sent = await messages.post_message(
                own, user, world.acme.id, message_id=message_id, body="Hi"
            )
            return sent.id

    assert await asyncio.gather(*(post() for _ in range(4))) == [message_id] * 4
    await engine.dispose()
    assert await session.scalar(select(func.count(ProjectMessage.id))) == 1
    count = select(func.count(Notification.id)).where(Notification.recipient_id == world.pm.id)
    assert await session.scalar(count) == 1


@pytest.mark.parametrize("bad", [("setup.exe", b"MZ"), ("empty.pdf", b"")])
async def test_one_refused_file_refuses_the_message(
    http: httpx.AsyncClient,
    session: AsyncSession,
    world: World,
    tmp_path: Path,
    bad: tuple[str, bytes],
) -> None:
    refused = await send(http, world.client, world.acme, ("ok.pdf", b"ok"), bad, body="Hi")
    assert refused.status_code in (415, 422)
    assert refused.json()["error"]["details"][-1]["message"] == bad[0]
    await reload(session, world)
    assert await chat(http, world.client, world.acme) == []
    assert await names(http, world.client, world.acme) == []
    assert list(tmp_path.iterdir()) == []


async def test_the_size_limits_of_a_message(
    http: httpx.AsyncClient, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    monkeypatch.setattr(get_settings(), "max_message_upload_mb", 3)
    mb = 1024 * 1024
    full = [(f"{n}.pdf", b"x" * mb) for n in range(3)]
    assert (await send(http, world.client, world.acme, *full)).status_code == 201
    large = await send(http, world.client, world.acme, ("large.pdf", b"x" * (mb + 1)))
    assert (large.status_code, large.json()["error"]["code"]) == (413, "FILE_TOO_LARGE")
    assert (await send(http, world.client, world.acme, *full, *full)).status_code == 413
    assert len(list(tmp_path.iterdir())) == 3


async def test_a_failed_message_leaves_nothing_and_can_be_sent_again(
    http: httpx.AsyncClient,
    session: AsyncSession,
    world: World,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def broken(*_: Any) -> None:
        raise RuntimeError("database gone")

    message_id = str(uuid.uuid4())
    files = (("a.pdf", b"a"), ("b.pdf", b"b"))
    for target, name in ((messages.notifications, "project_message_posted"), (session, "commit")):
        with monkeypatch.context() as patched:
            patched.setattr(target, name, broken)
            failed = await send(http, world.client, world.acme, *files, id=message_id, body="Hi")
            assert failed.status_code == 500
        await reload(session, world)
        assert list(tmp_path.iterdir()) == []
        assert await names(http, world.pm, world.acme) == []
        assert await chat(http, world.pm, world.acme) == []
        assert await bell(http, world.pm) == []

    sent = await send(http, world.client, world.acme, *files, id=message_id, body="Hi")
    assert sent.status_code == 201
    assert len(await chat(http, world.pm, world.acme)) == 1
    assert len(await names(http, world.pm, world.acme)) == len(list(tmp_path.iterdir())) == 2


async def test_notifications_of_a_message_name_its_text_or_files(
    http: httpx.AsyncClient, world: World
) -> None:
    await send(http, world.client, world.acme, body="Hello")
    await send(http, world.client, world.acme, ("a.pdf", b"a"), ("b.pdf", b"b"))
    response = await http.get("/api/v1/me/notifications", headers={HEADER: str(world.pm.id)})
    params = [n["params"] for n in response.json()["items"]]
    assert {"text": "Hello", "files": 0, "file": None} in params
    assert {"text": "", "files": 2, "file": "a.pdf"} in params
    muted = await http.get("/api/v1/me/notifications", headers={HEADER: str(world.lead_dev.id)})
    assert muted.json()["items"] == []


# --- notifications and audit ----------------------------------------------------------------------


@pytest.mark.parametrize("actor", ROLES)
async def test_the_other_roles_are_notified(
    http: httpx.AsyncClient, session: AsyncSession, world: World, actor: str
) -> None:
    await upload(http, getattr(world, actor), world.acme)
    await call(http, getattr(world, actor), "POST", world.acme, "messages", data={"body": "Hi"})
    people = {
        "client": {"client", "colleague"},
        "pm": {"pm", "second_pm"},
        "am": {"am"},
        "manager": {"manager"},
    }
    expected = set().union(*(names for role, names in people.items() if role != actor))
    for type_ in ("project_document.added", "project_message.posted"):
        names = await session.scalars(
            select(User.name)
            .join(Notification, Notification.recipient_id == User.id)
            .where(Notification.type == type_)
        )
        assert sorted(names) == sorted(expected), type_


async def bell(http: httpx.AsyncClient, user: User) -> list[str]:
    response = await http.get("/api/v1/me/notifications", headers={HEADER: str(user.id)})
    return [n["type"] for n in response.json()["items"]]


async def test_only_people_with_access_are_notified(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    """lead_dev leads the project as a Developer; second_pm's and
    the Manager's view of it is switched off."""
    session.add_all([view_off(world, world.second_pm), view_off(world, world.manager)])
    await session.commit()
    await upload(http, world.client, world.acme)
    await call(http, world.client, "POST", world.acme, "messages", data={"body": "Hi"})
    got = await session.scalars(
        select(User.name)
        .join(Notification, Notification.recipient_id == User.id)
        .where(Notification.setting == "data_center")
        .distinct()
    )
    assert sorted(got) == ["am", "pm"]


async def test_notifications_disappear_with_the_access(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    await upload(http, world.client, world.acme)
    for user in (world.pm, world.second_pm, world.am, world.manager):
        assert await bell(http, user) == ["project_document.added"]
    session.add(view_off(world, world.am))
    lead = await session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == world.acme.id, ProjectMember.user_id == world.second_pm.id
        )
    )
    assert lead is not None
    lead.project_role = ProjectRole.DEVELOPER
    await session.commit()
    assert await bell(http, world.am) == []
    assert await bell(http, world.second_pm) == []
    assert await bell(http, world.pm) == ["project_document.added"]


async def test_upload_download_and_removal_are_audited(
    http: httpx.AsyncClient, session: AsyncSession, world: World
) -> None:
    document = (await upload(http, world.client, world.acme)).json()
    path = f"documents/{document['id']}"
    await call(http, world.am, "GET", world.acme, f"{path}/download")
    await call(http, world.client, "DELETE", world.acme, path)
    rows = await session.execute(
        select(AuditEvent.action, AuditEvent.actor_id, AuditEvent.project_id).where(
            AuditEvent.entity_id == uuid.UUID(document["id"])
        )
    )
    assert {tuple(row) for row in rows.all()} == {
        ("project_document.uploaded", world.client.id, world.acme.id),
        ("project_document.downloaded", world.am.id, world.acme.id),
        ("project_document.removed", world.client.id, world.acme.id),
    }
