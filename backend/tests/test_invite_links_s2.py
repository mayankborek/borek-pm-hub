"""Security review S2 (Mayank 14.12.2026): whoever invites someone must not be able to open the
person's link first and use the account.

- A link that was emailed is not returned to the inviter (`url` null), only to the mailbox.
- With Microsoft sign-in on, staff accounts get no password link from anyone else: creating them
  makes no link, a new link / resend is refused, and older links made for them stop working.
  Clients keep their links; "forgot password" (to the person's own mailbox) is not affected.
"""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.invites import issue_invite
from app.common.enums import GlobalRole
from app.core import mail
from app.core.config import Settings, get_settings
from app.organisations.models import Organisation
from app.projects.models import ProjectMember
from tests.conftest import make_project, make_user
from tests.test_admin_users import headers, make_admin
from tests.test_auth import build_app, client_for

API = "/api/v1"
PASSWORD = "a long enough password"
COMMON: dict[str, Any] = {
    "_env_file": None,
    "environment": "test",
    "secret_key": "k" * 40,
    "frontend_url": "https://hub.example",
}
LOCAL = Settings(**COMMON, auth_mode="local")
MICROSOFT = Settings(
    **COMMON,
    auth_mode="entra",
    entra_tenant_id=str(uuid.UUID(int=1)),
    entra_api_client_id=str(uuid.UUID(int=2)),
    entra_spa_client_id=str(uuid.UUID(int=3)),
)
GRAPH = Settings(
    **COMMON,
    auth_mode="local",
    mail_mode="graph",
    mail_sender="no-reply@borek.example",
    mail_client_id="44444444-4444-4444-8444-444444444444",
    mail_client_secret="secret",
    mail_tenant_id="11111111-1111-4111-8111-111111111111",
)


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[mail.Email]:
    sent: list[mail.Email] = []

    async def deliver(email: mail.Email, settings: Settings) -> None:
        sent.append(email)

    monkeypatch.setattr(mail, "deliver", deliver)
    return sent


def client_with(session: AsyncSession, settings: Settings) -> httpx.AsyncClient:
    application = build_app(session)
    application.dependency_overrides[get_settings] = lambda: settings
    return client_for(application)


@pytest_asyncio.fixture
async def microsoft(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_with(session, MICROSOFT) as http:
        yield http


# --- an emailed link goes to the mailbox only ---------------------------------------------------


async def test_an_emailed_link_is_not_returned_to_the_inviter(
    session: AsyncSession, outbox: list[mail.Email]
) -> None:
    admin = await make_admin(session)
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id)
    await session.commit()

    async with client_with(session, GRAPH) as http:
        created = await http.post(
            f"{API}/admin/users",
            json={"name": "Dana Dev", "email": "dana@test.example", "role": "developer"},
            headers=headers(admin),
        )
        invited = await http.post(
            f"{API}/projects/{project.id}/people/invite",
            json={"kind": "team", "name": "Noah Patel", "email": "noah@test.example"},
            headers=headers(pm),
        )
        person = created.json()["user"]["id"]
        renewed = await http.post(f"{API}/admin/users/{person}/invite", headers=headers(admin))

    for response in (created, invited, renewed):
        assert response.status_code in (200, 201), response.text
        invite = response.json()["invite"]
        assert invite["url"] is None and invite["emailed"] is True
        assert invite["expires_at"]
    # Every link went to the person's own mailbox, and it works from there.
    assert [e.to for e in outbox] == ["dana@test.example", "noah@test.example", "dana@test.example"]
    token = outbox[-1].text.split("#token=", 1)[1].split()[0]
    async with client_with(session, GRAPH) as http:
        accepted = await http.post(
            f"{API}/auth/accept-invite", json={"token": token, "password": PASSWORD}
        )
    assert accepted.status_code == 200, accepted.text


async def test_without_email_the_inviter_still_gets_the_link_to_hand_over(
    session: AsyncSession, outbox: list[mail.Email]
) -> None:
    admin = await make_admin(session)
    await session.commit()

    async with client_with(session, LOCAL) as http:
        created = await http.post(
            f"{API}/admin/users",
            json={"name": "Dana Dev", "email": "dana@test.example", "role": "developer"},
            headers=headers(admin),
        )

    assert created.status_code == 201, created.text
    invite = created.json()["invite"]
    assert invite["emailed"] is False
    assert invite["url"].startswith("https://hub.example/set-password#token=")


# --- Microsoft sign-in on: no password links for staff ------------------------------------------


async def test_staff_created_while_microsoft_is_on_get_no_link_clients_do(
    microsoft: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    admin = await make_admin(session)
    organisation = Organisation(name="Acme", type="client")
    session.add(organisation)
    await session.commit()

    staff = await microsoft.post(
        f"{API}/admin/users",
        json={"name": "Dana Dev", "email": "dana@test.example", "role": "developer"},
        headers=headers(admin),
    )
    client = await microsoft.post(
        f"{API}/organisations/{organisation.id}/members",
        json={"name": "Chris Client", "email": "chris@test.example"},
        headers=headers(admin),
    )

    assert staff.status_code == 201, staff.text
    assert staff.json()["invite"] is None
    assert staff.json()["user"]["role"] == "developer"
    assert client.status_code == 201, client.text
    assert client.json()["member"]["role"] == "client"
    assert client.json()["invite"]["url"].startswith("https://hub.example/set-password#token=")
    assert [e.to for e in outbox] == ["chris@test.example"]  # nothing sent to the staff member


async def test_no_new_link_or_resend_for_staff_while_microsoft_is_on(
    microsoft: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    admin = await make_admin(session)
    pm = await make_user(session, GlobalRole.PM)
    project = await make_project(session, pm.id)
    # A staff account made silently (portfolio import): no password, not linked to Microsoft yet.
    silent = await make_user(session, GlobalRole.DEVELOPER, email="silent@test.example")
    session.add(ProjectMember(project_id=project.id, user_id=silent.id))
    await session.commit()

    by_admin = await microsoft.post(f"{API}/admin/users/{silent.id}/invite", headers=headers(admin))
    by_pm = await microsoft.post(
        f"{API}/projects/{project.id}/people/{silent.id}/invite", headers=headers(pm)
    )
    new_member = await microsoft.post(
        f"{API}/projects/{project.id}/people/invite",
        json={"kind": "team", "name": "Noah Patel", "email": "noah@test.example"},
        headers=headers(pm),
    )

    for refused in (by_admin, by_pm):
        assert refused.status_code == 409, refused.text
        assert refused.json()["error"]["code"] == "USE_MICROSOFT_SIGN_IN"
    assert new_member.status_code == 201, new_member.text
    assert new_member.json()["invite"] is None
    assert new_member.json()["person"]["email"] == "noah@test.example"
    assert outbox == []


async def test_a_staff_link_made_before_microsoft_was_on_stops_working(
    microsoft: httpx.AsyncClient, session: AsyncSession
) -> None:
    admin = await make_admin(session)
    staff = await make_user(session, GlobalRole.DEVELOPER, email="dana@test.example")
    old_token, _ = await issue_invite(session, staff, admin, LOCAL)  # made in password mode
    await session.commit()

    info = await microsoft.post(f"{API}/auth/invite-info", json={"token": old_token})
    accepted = await microsoft.post(
        f"{API}/auth/accept-invite", json={"token": old_token, "password": PASSWORD}
    )

    for response in (info, accepted):
        assert response.status_code == 400, response.text
        assert response.json()["error"]["code"] == "INVALID_INVITE"
    await session.refresh(staff)
    assert staff.password_hash is None


async def test_a_staff_members_own_reset_link_and_client_links_still_work(
    microsoft: httpx.AsyncClient, session: AsyncSession
) -> None:
    admin = await make_admin(session)
    staff = await make_user(session, GlobalRole.DEVELOPER, email="dana@test.example")
    client = await make_user(session, GlobalRole.CLIENT, email="chris@test.example")
    own_token, _ = await issue_invite(session, staff, None, MICROSOFT)  # forgot password
    await session.flush()
    client_token, _ = await issue_invite(session, client, admin, MICROSOFT)
    await session.commit()

    for token in (own_token, client_token):
        accepted = await microsoft.post(
            f"{API}/auth/accept-invite", json={"token": token, "password": PASSWORD}
        )
        assert accepted.status_code == 200, accepted.text
