"""Microsoft sign-in (AUTH_MODE=entra) next to email + password.

Microsoft is replaced by a self-signed RSA key: the key client's download is patched to return
our own key set, so the real verification code runs (signature, issuer, tenant, audience,
expiry, scope).
"""

import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.auth.invites import issue_invite
from app.auth.providers import entra
from app.auth.security import hash_password
from app.common.enums import GlobalRole
from app.core.config import Settings, get_settings
from app.users.models import User, UserInvite
from scripts.bootstrap_users import ensure_accounts
from tests.conftest import make_user
from tests.test_auth import build_app, client_for

TENANT = "11111111-1111-4111-8111-111111111111"
API_CLIENT = "22222222-2222-4222-8222-222222222222"
SPA_CLIENT = "33333333-3333-4333-8333-333333333333"
HOST = "https://login.test"
PASSWORD = "correct horse battery"
SETTINGS = Settings(
    _env_file=None,
    auth_mode="entra",
    environment="test",
    secret_key="k" * 40,
    entra_tenant_id=TENANT,
    entra_api_client_id=API_CLIENT,
    entra_spa_client_id=SPA_CLIENT,
    entra_authority_host=HOST,
)

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KID = "test-key"


def _jwks() -> dict[str, Any]:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
    return {"keys": [{**jwk, "kid": KID, "use": "sig", "alg": "RS256"}]}


@pytest.fixture(autouse=True)
def microsoft_keys(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    entra._key_clients.clear()
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: _jwks())
    yield
    entra._key_clients.clear()


def ms_token(
    oid: str = "oid-1",
    username: str | None = "sam@borek.example",
    *,
    key: rsa.RSAPrivateKey = KEY,
    **overrides: Any,
) -> str:
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "iss": f"{HOST}/{TENANT}/v2.0",
        "aud": API_CLIENT,
        "tid": TENANT,
        "oid": oid,
        "scp": "access_as_user",
        "name": "Sam Staff",
        "preferred_username": username,
        "iat": now,
        "exp": now + timedelta(hours=1),
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": KID})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def entra_app(session: AsyncSession) -> FastAPI:
    application = build_app(session)
    application.dependency_overrides[get_settings] = lambda: SETTINGS
    return application


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(entra_app(session)) as http:
        yield http


async def me(client: httpx.AsyncClient, token: str) -> httpx.Response:
    return await client.get("/api/v1/auth/me", headers=bearer(token))


# --- settings ---------------------------------------------------------------------------------


def test_entra_mode_needs_the_microsoft_ids_and_a_secret_key() -> None:
    with pytest.raises(ValidationError, match="ENTRA_TENANT_ID"):
        Settings(_env_file=None, auth_mode="entra", secret_key="k" * 40)
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            _env_file=None,
            auth_mode="entra",
            entra_tenant_id=TENANT,
            entra_api_client_id=API_CLIENT,
            entra_spa_client_id=SPA_CLIENT,
        )
    assert SETTINGS.password_sign_in and SETTINGS.microsoft_sign_in
    assert SETTINGS.entra_scope == f"api://{API_CLIENT}/access_as_user"


async def test_auth_config_tells_the_frontend_what_to_offer(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    response = await client.get("/api/v1/auth/config")

    assert response.status_code == 200
    assert response.json() == {
        "dev_user_picker": False,
        "password_sign_in": True,
        "password_reset": True,  # environment "test": emails go to the log
        "microsoft_sign_in": True,
        "microsoft": {
            "tenant_id": TENANT,
            "client_id": SPA_CLIENT,
            "authority": f"{HOST}/{TENANT}",
            "scopes": [f"api://{API_CLIENT}/access_as_user"],
        },
    }
    async with client_for(build_app(session)) as dev_client:  # AUTH_MODE=dev
        dev = (await dev_client.get("/api/v1/auth/config")).json()
    assert dev["dev_user_picker"] is True and dev["microsoft"] is None


# --- who gets in ------------------------------------------------------------------------------


async def test_new_staff_member_is_created_as_developer_without_projects(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    first = await me(client, ms_token())
    again = await me(client, ms_token())

    assert first.status_code == 200, first.text
    body = first.json()
    assert body["email"] == "sam@borek.example" and body["name"] == "Sam Staff"
    assert body["role"] == "developer" and body["memberships"] == []
    assert body["sign_in_method"] == "microsoft"
    assert again.json()["id"] == body["id"]
    assert await session.scalar(select(func.count()).select_from(User)) == 1
    user = await session.get(User, uuid.UUID(body["id"]))
    assert user is not None and user.external_id == "oid-1" and user.password_hash is None
    audit = await session.scalar(select(AuditEvent).where(AuditEvent.entity_id == user.id))
    assert audit is not None and audit.action == "user.created"
    assert audit.after is not None and audit.after["via"] == "microsoft"


async def test_email_claim_wins_and_case_does_not_matter(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    pm = await make_user(session, GlobalRole.PM, email="pat@borek.example")
    await session.commit()

    response = await me(
        client, ms_token("oid-pat", "alias@borek.example", email="PAT@Borek.example")
    )

    assert response.status_code == 200 and response.json()["id"] == str(pm.id)


async def test_existing_account_is_linked_and_loses_its_password(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, GlobalRole.ADMIN, email="admin@borek.example")
    pm = await make_user(session, GlobalRole.PM, email="pat@borek.example")
    pm.password_hash = hash_password(PASSWORD)
    await issue_invite(session, pm, None, SETTINGS)  # an open reset link of their own
    await session.commit()
    login = await client.post(
        "/api/v1/auth/login", json={"email": "pat@borek.example", "password": PASSWORD}
    )
    password_token = login.json()["access_token"]

    response = await me(client, ms_token("oid-pat", "pat@borek.example"))

    assert response.status_code == 200
    assert response.json()["id"] == str(pm.id) and response.json()["role"] == "pm"  # role kept
    await session.refresh(pm)
    assert pm.external_id == "oid-pat" and pm.password_hash is None
    open_links = await session.scalar(
        select(func.count())
        .select_from(UserInvite)
        .where(UserInvite.user_id == pm.id, UserInvite.revoked_at.is_(None))
    )
    assert open_links == 0
    assert (await me(client, password_token)).status_code == 401  # old password session ended
    again = await client.post(
        "/api/v1/auth/login", json={"email": "pat@borek.example", "password": PASSWORD}
    )
    assert again.status_code == 409  # told to use the Microsoft button
    assert again.json()["error"]["code"] == "USE_MICROSOFT_SIGN_IN"
    wrong = await client.post(
        "/api/v1/auth/login", json={"email": "pat@borek.example", "password": "wrong guess"}
    )
    assert wrong.status_code == 409  # no password exists, so the hint does not depend on it


async def test_clients_never_sign_in_with_microsoft(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    contact = await make_user(session, GlobalRole.CLIENT, email="chris@client.example")
    await session.commit()

    response = await me(client, ms_token("oid-chris", "chris@client.example"))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "USE_PASSWORD_SIGN_IN"
    await session.refresh(contact)
    assert contact.external_id is None


async def test_a_linked_account_that_became_a_client_is_refused(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, GlobalRole.CLIENT, email="x@borek.example")
    user.external_id = "oid-x"
    await session.commit()

    response = await me(client, ms_token("oid-x", "x@borek.example"))

    assert response.status_code == 403


async def test_deactivated_staff_are_refused(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    linked = await make_user(session, GlobalRole.PM, email="gone@borek.example")
    linked.external_id = "oid-gone"
    linked.is_active = False
    unlinked = await make_user(session, GlobalRole.PM, email="left@borek.example")
    unlinked.is_active = False
    await session.commit()

    assert (await me(client, ms_token("oid-gone", "gone@borek.example"))).status_code == 401
    assert (await me(client, ms_token("oid-left", "left@borek.example"))).status_code == 401
    await session.refresh(unlinked)
    assert unlinked.external_id is None


async def test_an_email_owned_by_another_microsoft_account_is_refused(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, GlobalRole.PM, email="pat@borek.example")
    user.external_id = "oid-original"
    await session.commit()

    response = await me(client, ms_token("oid-someone-else", "pat@borek.example"))

    assert response.status_code == 401


# --- the token itself -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"tid": "99999999-9999-4999-8999-999999999999"},  # another tenant
        {"iss": f"{HOST}/99999999-9999-4999-8999-999999999999/v2.0"},
        {"iss": f"https://sts.windows.net/{TENANT}/"},  # v1 token
        {"aud": "00000003-0000-0000-c000-000000000000"},  # a Microsoft Graph token
        {"scp": None},  # app-only token (no delegated scope)
        {"scp": "User.Read"},
        {"exp": datetime.now(UTC) - timedelta(minutes=5)},
        {"oid": None},
    ],
)
async def test_tokens_that_are_not_for_us_are_refused(
    client: httpx.AsyncClient, overrides: dict[str, Any]
) -> None:
    response = await me(client, ms_token(**overrides))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_application_id_uri_audience_is_accepted(client: httpx.AsyncClient) -> None:
    response = await me(client, ms_token(aud=f"api://{API_CLIENT}"))

    assert response.status_code == 200


async def test_a_token_signed_with_another_key_is_refused(client: httpx.AsyncClient) -> None:
    assert (await me(client, ms_token(key=OTHER_KEY))).status_code == 401


async def test_account_without_email_is_refused(client: httpx.AsyncClient) -> None:
    response = await me(client, ms_token(username=None))

    assert response.status_code == 401
    assert "email" in response.json()["error"]["message"]


async def test_microsoft_unreachable_gives_503(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(self: jwt.PyJWKClient) -> Any:
        raise jwt.PyJWKClientConnectionError("down")

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", down)

    response = await me(client, ms_token())

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SIGN_IN_UNAVAILABLE"


# --- password sign-in next to it --------------------------------------------------------------


async def test_password_accounts_keep_working_in_entra_mode(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    contact = await make_user(session, GlobalRole.CLIENT, email="chris@client.example")
    contact.password_hash = hash_password(PASSWORD)
    await session.commit()

    login = await client.post(
        "/api/v1/auth/login", json={"email": "chris@client.example", "password": PASSWORD}
    )

    assert login.status_code == 200
    response = await me(client, login.json()["access_token"])
    assert response.status_code == 200 and response.json()["sign_in_method"] == "password"
    assert (await client.get("/api/v1/auth/dev-users")).status_code == 404


async def test_microsoft_accounts_get_no_password_or_invite_link(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    admin = await make_user(session, GlobalRole.ADMIN, email="admin@borek.example")
    admin.external_id = "oid-admin"
    staff = await make_user(session, GlobalRole.DEVELOPER, email="dev@borek.example")
    staff.external_id = "oid-dev"
    await session.commit()
    admin_token = ms_token("oid-admin", "admin@borek.example")

    change = await client.post(
        "/api/v1/auth/change-password",
        headers=bearer(admin_token),
        json={"current_password": "anything at all", "new_password": "a brand new password"},
    )
    invite = await client.post(
        f"/api/v1/admin/users/{staff.id}/invite", headers=bearer(admin_token)
    )
    listed = await client.get("/api/v1/admin/users", headers=bearer(admin_token))

    assert change.status_code == 409 and change.json()["error"]["code"] == "USE_MICROSOFT_SIGN_IN"
    assert invite.status_code == 409 and invite.json()["error"]["code"] == "USE_MICROSOFT_SIGN_IN"
    flags = {u["email"]: u["microsoft_sign_in"] for u in listed.json()["items"]}
    assert flags == {"admin@borek.example": True, "dev@borek.example": True}


async def test_an_old_invite_link_of_a_linked_account_is_dead(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, GlobalRole.ADMIN, email="admin@borek.example")
    staff = await make_user(session, GlobalRole.PM, email="pat@borek.example")
    token, _ = await issue_invite(session, staff, None, SETTINGS)  # e.g. forgot password
    staff.external_id = "oid-pat"  # e.g. linked by hand in the database
    await session.commit()

    response = await client.post(
        "/api/v1/auth/accept-invite", json={"token": token, "password": "a brand new password"}
    )

    assert response.status_code == 400 and response.json()["error"]["code"] == "INVALID_INVITE"


# --- bootstrap --------------------------------------------------------------------------------


async def test_bootstrap_admin_without_password_in_entra_mode(session: AsyncSession) -> None:
    env = {
        "AUTH_MODE": "entra",
        "BOOTSTRAP_ADMIN_EMAIL": "Mayank@Borek.example",
        "BOOTSTRAP_BREAKGLASS_EMAIL": "breakglass@flow.example",
        "BOOTSTRAP_BREAKGLASS_PASSWORD": PASSWORD,
    }

    report = await ensure_accounts(session, env)

    assert "created mayank@borek.example (admin), signs in with Microsoft" in report
    assert "created breakglass@flow.example (admin)" in report
    admin = await session.scalar(select(User).where(User.email == "mayank@borek.example"))
    assert admin is not None and admin.password_hash is None
    breakglass = await session.scalar(select(User).where(User.email == "breakglass@flow.example"))
    assert breakglass is not None and breakglass.password_hash is not None


async def test_bootstrap_admin_without_password_is_skipped_outside_entra(
    session: AsyncSession,
) -> None:
    report = await ensure_accounts(session, {"AUTH_MODE": "local"})

    assert await session.scalar(select(func.count()).select_from(User)) == 0
    assert "skipped BOOTSTRAP_BREAKGLASS_EMAIL: not set" in report


async def test_bootstrap_never_gives_a_linked_account_a_password(session: AsyncSession) -> None:
    admin = await make_user(session, GlobalRole.ADMIN, email="mayank@borek.example")
    admin.external_id = "oid-mayank"
    await session.flush()

    report = await ensure_accounts(
        session,
        {"BOOTSTRAP_ADMIN_EMAIL": "mayank@borek.example", "BOOTSTRAP_ADMIN_PASSWORD": PASSWORD},
        reset_passwords=True,
    )

    assert "kept mayank@borek.example: signs in with Microsoft, no password" in report
    assert admin.password_hash is None
