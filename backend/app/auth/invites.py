"""Invite links: a one-use link that lets a person set their own password.

The administrator creates the account (no password yet) and the link goes to the person. The
person opens it, chooses a password and the link is used up. The same link resets a forgotten
password. Only a hash of the token is stored; the token itself is emailed, or shown once in the
API response when this installation cannot send email.

Security review S2 (Mayank 14.12.2026): an inviter must not be able to open the link first and
use the account. So the link is not returned once it was emailed (app.auth.emails), and with
Microsoft sign-in on, staff accounts get no password link from anyone else at all.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.permissions import is_client
from app.auth.providers.entra import use_microsoft_sign_in
from app.auth.security import hash_password
from app.core.config import Settings
from app.core.errors import AppError
from app.users.models import User, UserInvite


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def invite_url(token: str, settings: Settings) -> str:
    """The address the administrator hands over. The token sits after `#`, so browsers never
    send it to a server or write it into an access log."""
    return f"{settings.invite_base_url}/set-password#token={token}"


def may_get_invite_link(user: User, settings: Settings) -> bool:
    """Whether another person (administrator, PM) may make a password link for this account.
    With Microsoft sign-in on, staff sign in with Microsoft only: a password link would let the
    inviter set the password first and use the account until the person signs in with Microsoft.
    Clients always use email + password. "Forgot password" (sent to the person's own mailbox) is
    not affected."""
    return is_client(user) or not settings.microsoft_sign_in


async def issue_invite(
    session: AsyncSession,
    user: User,
    created_by: User | None,
    settings: Settings,
    valid_for: timedelta | None = None,
) -> tuple[str, datetime]:
    """Make a new link for `user`; any older unused link stops working. Does not commit.
    `created_by` is None for a link the person asked for themselves (forgot password); then
    `valid_for` is short."""
    if user.external_id is not None:
        raise use_microsoft_sign_in()  # signs in with Microsoft: never a password here
    if created_by is not None and not may_get_invite_link(user, settings):
        raise use_microsoft_sign_in()  # staff with Microsoft sign-in on (S2)
    now = datetime.now(UTC)
    await session.execute(
        update(UserInvite)
        .where(
            UserInvite.user_id == user.id,
            UserInvite.used_at.is_(None),
            UserInvite.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    token = secrets.token_urlsafe(32)
    expires_at = now + (valid_for or timedelta(days=settings.invite_valid_days))
    session.add(
        UserInvite(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=expires_at,
            created_by=created_by.id if created_by else None,
        )
    )
    await session.flush()
    return token, expires_at


def invalid_invite() -> AppError:
    # One message for unknown, used, replaced and inactive-account links (and expired ones of
    # inactive accounts): the page learns nothing about whether the person exists.
    return AppError(
        400,
        "INVALID_INVITE",
        "This link is invalid or has expired. Ask your administrator for a new one.",
    )


def expired_invite() -> AppError:
    # A real, unused link of an active account whose date passed (Mayank, 27.11.2026). Carries
    # nothing about the person; the token is unguessable, so this reveals nothing either.
    return AppError(
        400,
        "INVITE_EXPIRED",
        "This link has expired. Ask your administrator for a new one.",
    )


async def _open_invite(
    session: AsyncSession, invite: UserInvite | None, now: datetime, settings: Settings
) -> tuple[UserInvite, User]:
    if invite is None or invite.used_at is not None or invite.revoked_at is not None:
        raise invalid_invite()
    user = await session.get(User, invite.user_id)
    if user is None or not user.is_active or user.external_id is not None:
        raise invalid_invite()
    if invite.created_by is not None and not may_get_invite_link(user, settings):
        # A staff link someone else made before Microsoft sign-in was on (S2): no longer valid.
        raise invalid_invite()
    if invite.expires_at <= now:
        raise expired_invite()
    return invite, user


def link_purpose(invite: UserInvite, user: User) -> Literal["invite", "reset"]:
    """Why the person opens the link, so the page can say "reset your password" instead of "you
    are invited". A reset is a link they asked for themselves ("forgot password" has no creator)
    or a new link for someone who already has a password."""
    return "reset" if invite.created_by is None or user.password_hash is not None else "invite"


async def usable_invite(
    session: AsyncSession, token: str, settings: Settings
) -> tuple[UserInvite, User]:
    """The open link and its active account, or `invalid_invite` / `expired_invite`. Reads only."""
    invite = await session.scalar(
        select(UserInvite).where(UserInvite.token_hash == hash_token(token))
    )
    return await _open_invite(session, invite, datetime.now(UTC), settings)


async def accept_invite(
    session: AsyncSession, token: str, password: str, settings: Settings
) -> User:
    """Set the password of the person the link belongs to and use the link up. Commits."""
    invite = await session.scalar(
        select(UserInvite).where(UserInvite.token_hash == hash_token(token)).with_for_update()
    )
    now = datetime.now(UTC)
    invite, user = await _open_invite(session, invite, now, settings)
    user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.token_version += 1  # a new password ends the sessions made with the old one
    invite.used_at = now
    await session.commit()
    return user


async def pending_invite_user_ids(
    session: AsyncSession, user_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """Which of these users have a link that can still be used."""
    if not user_ids:
        return set()
    rows = await session.scalars(
        select(UserInvite.user_id).where(
            UserInvite.user_id.in_(user_ids),
            UserInvite.used_at.is_(None),
            UserInvite.revoked_at.is_(None),
            UserInvite.expires_at > datetime.now(UTC),
        )
    )
    return set(rows)
