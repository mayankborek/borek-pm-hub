"""Email: invite links emailed after the commit, "forgot password", and the Graph transport.

`mail.deliver` is replaced by an outbox list, so no test sends anything. The Graph test runs the
real HTTP code against httpx's MockTransport.
"""

import re
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import hash_password
from app.common.enums import GlobalRole
from app.core import mail
from app.core.config import Settings, get_settings
from app.users.models import User, UserInvite
from tests.conftest import make_user
from tests.test_admin_users import create, headers, make_admin
from tests.test_auth import build_app, client_for

PASSWORD = "a long enough password"
BASE: dict[str, Any] = {
    "_env_file": None,
    "auth_mode": "local",
    "environment": "test",
    "secret_key": "k" * 40,
    "frontend_url": "https://hub.example",
}
SETTINGS = Settings(**BASE)
GRAPH: dict[str, Any] = {
    "mail_mode": "graph",
    "mail_sender": "no-reply@borek.example",
    "mail_client_id": "44444444-4444-4444-8444-444444444444",
    "mail_client_secret": "secret",
    "mail_tenant_id": "11111111-1111-4111-8111-111111111111",
}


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
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_with(session, SETTINGS) as http:
        yield http


def link_in(text: str) -> str:
    return re.findall(r"https://\S+", text)[0]


def token_of(url: str) -> str:
    return url.split("#token=", 1)[1]


async def forgot(client: httpx.AsyncClient, email: str) -> httpx.Response:
    return await client.post("/api/v1/auth/forgot-password", json={"email": email})


# --- invite emails ----------------------------------------------------------------------------


async def test_a_new_account_gets_its_invite_link_by_email(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    admin = await make_admin(session)
    admin.name = "Rina Admin"
    await session.commit()

    body = await create(client, admin, name="Chris Client", email="chris@test.example")

    assert len(outbox) == 1
    email = outbox[0]
    assert email.to == "chris@test.example" and email.subject == "Your Borek Flow account"
    assert body["invite"]["url"] in email.text and body["invite"]["url"] in email.html
    assert "Rina Admin has invited you" in email.text
    assert body["invite"]["emailed"] is False  # MAIL_MODE=log: nothing reached a mailbox


async def test_a_new_link_is_emailed_too_and_says_emailed_with_graph(
    session: AsyncSession, outbox: list[mail.Email]
) -> None:
    admin = await make_admin(session)
    person = await make_user(session, email="pat@test.example")
    await session.commit()

    async with client_with(session, Settings(**BASE, **GRAPH)) as http:
        response = await http.post(
            f"/api/v1/admin/users/{person.id}/invite", headers=headers(admin)
        )

    assert response.status_code == 200, response.text
    assert response.json()["invite"]["emailed"] is True
    assert response.json()["invite"]["url"] is None  # emailed: only the person gets it (S2)
    assert [e.to for e in outbox] == ["pat@test.example"]


async def test_a_failed_email_does_not_fail_the_request(
    client: httpx.AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(email: mail.Email, settings: Settings) -> None:
        raise mail.MailError("mailbox down")

    monkeypatch.setattr(mail, "deliver", broken)
    admin = await make_admin(session)
    await session.commit()

    body = await create(client, admin)  # asserts 201

    assert body["invite"]["url"].startswith("https://hub.example/set-password#token=")


async def test_names_are_escaped_in_the_html(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    admin = await make_admin(session)
    await session.commit()

    await create(client, admin, name="Eve <b>Bold</b>")

    assert "<b>Bold</b>" not in outbox[0].html and "&lt;b&gt;" in outbox[0].html


# --- forgot password --------------------------------------------------------------------------


async def password_account(session: AsyncSession, email: str = "pat@test.example") -> User:
    user = await make_user(session, GlobalRole.CLIENT, email=email)
    user.password_hash = hash_password(PASSWORD)
    await session.commit()
    return user


async def test_forgot_password_emails_a_link_that_sets_a_new_password(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    user = await password_account(session)

    response = await forgot(client, "  PAT@test.example ")

    assert response.status_code == 204
    assert len(outbox) == 1 and outbox[0].to == "pat@test.example"
    assert "60 minutes" in outbox[0].text
    url = link_in(outbox[0].text)
    assert url.startswith("https://hub.example/set-password#token=")
    invite = await session.scalar(select(UserInvite).where(UserInvite.user_id == user.id))
    assert invite is not None and invite.created_by is None
    assert invite.expires_at - datetime.now(UTC) < timedelta(minutes=61)
    info = await client.post("/api/v1/auth/invite-info", json={"token": token_of(url)})
    assert info.status_code == 200
    assert info.json()["purpose"] == "reset" and info.json()["inviter_name"] is None
    accepted = await client.post(
        "/api/v1/auth/accept-invite",
        json={"token": token_of(url), "password": "my brand new password"},
    )
    assert accepted.status_code == 200
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "pat@test.example", "password": "my brand new password"},
    )
    assert login.status_code == 200


async def test_forgot_password_before_joining_is_a_reset_link_too(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    await make_user(session, GlobalRole.CLIENT, email="new@test.example")  # no password yet
    await session.commit()

    await forgot(client, "new@test.example")

    token = token_of(link_in(outbox[0].text))
    info = await client.post("/api/v1/auth/invite-info", json={"token": token})
    assert info.json()["purpose"] == "reset"


async def test_forgot_password_tells_nothing_and_sends_nothing_for_others(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    gone = await password_account(session, "gone@test.example")
    gone.is_active = False
    staff = await make_user(session, email="staff@test.example")
    staff.external_id = "microsoft-oid"
    await session.commit()

    responses = [
        await forgot(client, "nobody@test.example"),
        await forgot(client, "gone@test.example"),
        await forgot(client, "staff@test.example"),
    ]

    assert [r.status_code for r in responses] == [204, 204, 204]
    assert outbox == []
    assert await session.scalar(select(func.count()).select_from(UserInvite)) == 0


async def test_forgot_password_sends_at_most_three_emails_per_hour(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    await password_account(session)

    for _ in range(5):
        assert (await forgot(client, "pat@test.example")).status_code == 204

    assert len(outbox) == 3


async def test_a_new_reset_link_replaces_the_older_one(
    client: httpx.AsyncClient, session: AsyncSession, outbox: list[mail.Email]
) -> None:
    await password_account(session)
    await forgot(client, "pat@test.example")
    await forgot(client, "pat@test.example")

    first = token_of(link_in(outbox[0].text))
    response = await client.post(
        "/api/v1/auth/accept-invite", json={"token": first, "password": "my brand new password"}
    )

    assert response.status_code == 400


async def test_forgot_password_is_off_where_no_email_can_be_sent(
    session: AsyncSession, outbox: list[mail.Email]
) -> None:
    staging = Settings(**{**BASE, "environment": "staging"})
    async with client_with(session, staging) as http:
        response = await forgot(http, "pat@test.example")
        config = (await http.get("/api/v1/auth/config")).json()
    async with client_with(
        session, Settings(**{**BASE, "environment": "staging"}, **GRAPH)
    ) as http:
        with_graph = (await http.get("/api/v1/auth/config")).json()

    assert response.status_code == 404
    assert config["password_reset"] is False and with_graph["password_reset"] is True


# --- settings and the Graph transport -------------------------------------------------------


def test_graph_mode_needs_sender_app_and_secret() -> None:
    with pytest.raises(ValidationError, match="MAIL_SENDER, MAIL_CLIENT_ID, MAIL_CLIENT_SECRET"):
        Settings(_env_file=None, mail_mode="graph", entra_tenant_id=GRAPH["mail_tenant_id"])
    settings = Settings(
        **BASE, **{**GRAPH, "mail_tenant_id": ""}, entra_tenant_id=GRAPH["mail_tenant_id"]
    )
    assert settings.mail_tenant == GRAPH["mail_tenant_id"]  # falls back to the Entra tenant


async def test_graph_sends_with_an_app_token_and_reuses_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/oauth2/v2.0/token"):
            return httpx.Response(200, json={"access_token": "app-token", "expires_in": 3600})
        return httpx.Response(202)

    real_client: Callable[..., httpx.AsyncClient] = httpx.AsyncClient
    monkeypatch.setattr(
        mail.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    mail._tokens.clear()
    settings = Settings(**BASE, **GRAPH)
    email = mail.Email(to="pat@test.example", subject="Hello", text="t", html="<p>h</p>")

    assert await mail.send(email, settings) is True
    assert await mail.send(email, settings) is True

    token_calls = [r for r in requests if r.url.path.endswith("/token")]
    sends = [r for r in requests if r.url.path.endswith("/sendMail")]
    assert len(token_calls) == 1 and len(sends) == 2
    assert b"grant_type=client_credentials" in token_calls[0].content
    assert sends[0].url.path == "/v1.0/users/no-reply@borek.example/sendMail"
    assert sends[0].headers["Authorization"] == "Bearer app-token"
    payload = sends[0].read().decode()
    assert '"address":"pat@test.example"' in payload.replace(" ", "")
    mail._tokens.clear()


async def test_graph_failure_is_reported_not_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    real_client: Callable[..., httpx.AsyncClient] = httpx.AsyncClient
    monkeypatch.setattr(
        mail.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(
            transport=httpx.MockTransport(lambda r: httpx.Response(400)), **kwargs
        ),
    )
    mail._tokens.clear()
    email = mail.Email(to="pat@test.example", subject="Hello", text="t", html="h")

    assert await mail.send(email, Settings(**BASE, **GRAPH)) is False
