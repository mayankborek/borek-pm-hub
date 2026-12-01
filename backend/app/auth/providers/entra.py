"""Microsoft Entra ID sign-in for Borek staff (AUTH_MODE=entra).

The frontend signs the person in with Microsoft (MSAL) and sends the access token it got for our
API as `Authorization: Bearer <token>`. Here the token is checked: signature (Microsoft's public
keys, cached), issuer and tenant (Borek's directory only), audience (our API app registration),
expiry and the `access_as_user` scope (so app-only tokens are refused). Then the token is mapped
to a `User`:

1. by the Microsoft object ID (`oid`) stored in `users.external_id`;
2. else once by email: the account the administrator created (or bootstrapped) is linked to the
   Microsoft account. Its password and open invite links are removed: people who sign in with
   Microsoft never have a password here (Mayank 30.11.2026);
3. else a new account is created as a Developer with no projects; the administrator raises the
   role later (Mayank 30.11.2026).

Client accounts never sign in with Microsoft: they always use email + password (Mayank
30.11.2026). Routers, services and `can()` do not change.
"""

import logging
from datetime import UTC, datetime
from typing import Any

import anyio
import jwt
from fastapi import Request
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit
from app.auth.events import security_event
from app.auth.permissions import NEW_MICROSOFT_STAFF_ROLE, is_client
from app.auth.providers.dev import unauthenticated
from app.auth.security import LOCAL_ISSUER
from app.core.config import Settings
from app.core.errors import AppError
from app.users.models import User, UserInvite

logger = logging.getLogger(__name__)

REQUIRED_SCOPE = "access_as_user"
# Small allowance for clocks that differ between Microsoft and this server.
LEEWAY_SECONDS = 60

# One key client per keys URL. PyJWKClient caches the key set and fetches it again when a token
# names a key it has not seen (Microsoft rotates its keys).
_key_clients: dict[str, jwt.PyJWKClient] = {}


def _key_client(settings: Settings) -> jwt.PyJWKClient:
    url = settings.entra_jwks_url
    client = _key_clients.get(url)
    if client is None:
        client = jwt.PyJWKClient(url, cache_keys=True, lifespan=3600, timeout=10)
        _key_clients[url] = client
    return client


def use_microsoft_sign_in() -> AppError:
    return AppError(
        409,
        "USE_MICROSOFT_SIGN_IN",
        'This account signs in with Microsoft. Use "Sign in with Microsoft".',
    )


def use_password_sign_in() -> AppError:
    return AppError(
        403,
        "USE_PASSWORD_SIGN_IN",
        "Client accounts sign in with email and password, not with Microsoft.",
    )


def bearer_token(request: Request) -> str:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise unauthenticated("Missing bearer token.")
    return token.strip()


def is_microsoft_token(token: str) -> bool:
    """True unless the token carries our own password sign-in issuer. Read without checking the
    signature on purpose: it only picks the checker, and each checker verifies everything."""
    try:
        claims = jwt.decode(token, options={"verify_signature": False})
    except jwt.PyJWTError:
        return False
    return claims.get("iss") != LOCAL_ISSUER


async def _verified_claims(token: str, settings: Settings) -> dict[str, Any]:
    try:
        # Blocking HTTP on first use and after a key rotation: run it off the event loop.
        signing_key = await anyio.to_thread.run_sync(
            _key_client(settings).get_signing_key_from_jwt, token
        )
    except jwt.PyJWKClientConnectionError:
        logger.exception("Microsoft signing keys could not be loaded")
        raise AppError(
            503,
            "SIGN_IN_UNAVAILABLE",
            "Microsoft sign-in is not reachable right now. Please try again in a moment.",
        ) from None
    except jwt.PyJWTError:
        raise unauthenticated("Invalid or expired token.") from None
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.entra_audiences,
            issuer=settings.entra_issuer,
            leeway=LEEWAY_SECONDS,
            options={"require": ["exp", "iat", "iss", "aud", "oid", "tid"]},
        )
    except jwt.PyJWTError:
        raise unauthenticated("Invalid or expired token.") from None
    if str(claims["tid"]).lower() != settings.entra_tenant_id.strip().lower():
        raise unauthenticated("Invalid or expired token.")
    if REQUIRED_SCOPE not in str(claims.get("scp", "")).split():
        raise unauthenticated("Invalid or expired token.")
    return claims


def _identity(claims: dict[str, Any]) -> tuple[str, str, str]:
    """(object ID, email in lower case, display name)."""
    oid = str(claims["oid"]).strip()
    email = str(claims.get("email") or claims.get("preferred_username") or "").strip().lower()
    if not oid or "@" not in email or len(email) > 320:
        raise unauthenticated("Your Microsoft account has no email address. Ask IT for help.")
    name = str(claims.get("name") or "").strip() or email.split("@")[0]
    return oid, email, name[:200]


def _usable(user: User, request: Request) -> User:
    if is_client(user):
        security_event("microsoft_sign_in_refused", request, user_id=user.id, reason="client")
        raise use_password_sign_in()
    if not user.is_active:
        raise unauthenticated("Unknown or inactive user.")
    return user


async def _link(session: AsyncSession, user: User, oid: str, request: Request) -> User:
    """Tie the existing account to the Microsoft account and remove its password. Commits."""
    user.external_id = oid
    user.password_hash = None
    user.failed_login_count = 0
    user.locked_until = None
    user.token_version += 1  # password sessions of this account end
    await session.execute(
        update(UserInvite)
        .where(
            UserInvite.user_id == user.id,
            UserInvite.used_at.is_(None),
            UserInvite.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    record_audit(session, user, "user.microsoft_linked", "user", user.id)
    await session.commit()
    security_event("microsoft_account_linked", request, level=logging.INFO, user_id=user.id)
    return user


async def _create(session: AsyncSession, oid: str, email: str, name: str, request: Request) -> User:
    """A staff member signing in for the first time: Developer, no projects. Commits."""
    user = User(name=name, email=email, global_role=NEW_MICROSOFT_STAFF_ROLE.value, external_id=oid)
    session.add(user)
    await session.flush()
    record_audit(
        session,
        user,
        "user.created",
        "user",
        user.id,
        after={"name": name, "email": email, "role": user.global_role, "via": "microsoft"},
    )
    await session.commit()
    security_event("microsoft_account_created", request, level=logging.INFO, user_id=user.id)
    return user


async def user_for_claims(session: AsyncSession, claims: dict[str, Any], request: Request) -> User:
    oid, email, name = _identity(claims)
    user = await session.scalar(select(User).where(User.external_id == oid))
    if user is not None:
        return _usable(user, request)
    user = await session.scalar(
        select(User).where(func.lower(User.email) == email).with_for_update()
    )
    if user is not None:
        _usable(user, request)
        if user.external_id is not None:  # another Microsoft account already owns this email
            security_event("microsoft_sign_in_refused", request, user_id=user.id, reason="oid")
            raise unauthenticated("Unknown or inactive user.")
        return await _link(session, user, oid, request)
    try:
        return await _create(session, oid, email, name, request)
    except IntegrityError:
        # Two first requests at the same moment: the other one already created the account.
        await session.rollback()
        user = await session.scalar(select(User).where(User.external_id == oid))
        if user is None:
            raise unauthenticated("Unknown or inactive user.") from None
        return _usable(user, request)


async def authenticate(request: Request, session: AsyncSession, settings: Settings) -> User:
    claims = await _verified_claims(bearer_token(request), settings)
    return await user_for_claims(session, claims, request)
