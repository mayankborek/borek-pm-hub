import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy import func, select

from app.audit.service import record_audit
from app.auth.dependencies import CurrentUser
from app.auth.emails import reset_email
from app.auth.events import email_hash, security_event
from app.auth.invites import (
    accept_invite,
    invite_url,
    issue_invite,
    link_purpose,
    usable_invite,
)
from app.auth.providers.entra import use_microsoft_sign_in
from app.auth.rate_limit import SlidingWindowLimiter, client_ip
from app.auth.schemas import (
    AcceptInviteIn,
    AcceptInviteOut,
    AuthConfigOut,
    ChangePasswordIn,
    ForgotPasswordIn,
    InviteInfoIn,
    InviteInfoOut,
    LoginIn,
    LoginOut,
    MembershipOut,
    MeOut,
    MicrosoftConfigOut,
    UserOut,
)
from app.auth.security import (
    burn_password_check,
    create_access_token,
    hash_password,
    verify_password,
)
from app.common.enums import GLOBAL_ROLE_LABELS, GlobalRole
from app.core import mail
from app.core.config import Settings, get_settings
from app.core.database import SessionDep
from app.core.errors import AppError
from app.organisations.models import Organisation
from app.projects.membership import list_memberships
from app.users.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_out(user: User) -> UserOut:
    return UserOut(id=user.id, name=user.name, email=user.email, role=user.global_role)


@router.get("/config", response_model=AuthConfigOut)
async def auth_config(settings: Annotated[Settings, Depends(get_settings)]) -> AuthConfigOut:
    """Public. Which sign-in methods this installation offers, and what the frontend's MSAL
    needs for Microsoft sign-in (none of it is secret). Read once when the app starts, so one
    frontend build works on every environment."""
    microsoft = None
    if settings.microsoft_sign_in:
        microsoft = MicrosoftConfigOut(
            tenant_id=settings.entra_tenant_id,
            client_id=settings.entra_spa_client_id,
            authority=settings.entra_authority,
            scopes=[settings.entra_scope],
        )
    return AuthConfigOut(
        dev_user_picker=settings.auth_mode == "dev",
        password_sign_in=settings.password_sign_in,
        password_reset=settings.password_reset_available,
        microsoft_sign_in=settings.microsoft_sign_in,
        microsoft=microsoft,
    )


@router.get("/dev-users", response_model=list[UserOut])
async def dev_users(
    session: SessionDep, settings: Annotated[Settings, Depends(get_settings)]
) -> list[UserOut]:
    """Phase 1 user picker. Not available once real sign-in (AUTH_MODE=entra) is on."""
    if settings.auth_mode != "dev":
        raise AppError(404, "NOT_FOUND", "Not found.")
    result = await session.scalars(
        select(User).where(User.is_active.is_(True)).order_by(User.global_role, User.name)
    )
    return [_to_user_out(user) for user in result]


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser, session: SessionDep) -> MeOut:
    memberships = await list_memberships(session, user.id)
    return MeOut(
        **_to_user_out(user).model_dump(),
        is_active=user.is_active,
        sign_in_method="microsoft" if user.external_id is not None else "password",
        memberships=[
            MembershipOut(
                project_id=m.project_id,
                project_code=m.project_code,
                project_name=m.project_name,
                project_role=m.project_role,
            )
            for m in memberships
        ],
    )


def _invalid_credentials() -> AppError:
    # One message for every failure (unknown email, wrong password, inactive, locked).
    return AppError(401, "INVALID_CREDENTIALS", "Invalid email or password.")


def _check_rate_limit(request: Request, settings: Settings) -> None:
    limiter: SlidingWindowLimiter = request.app.state.login_limiter
    client = client_ip(request, settings.trust_proxy_headers)
    retry_after = limiter.hit(client, settings.login_rate_limit_per_minute)
    if retry_after is not None:
        security_event("login_rate_limited", request, retry_after=retry_after)
        raise AppError(
            429,
            "RATE_LIMITED",
            "Too many sign-in attempts. Please wait a minute and try again.",
            headers={"Retry-After": str(retry_after)},
        )


@router.post("/login", response_model=LoginOut)
async def login(
    body: LoginIn,
    request: Request,
    session: SessionDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> LoginOut:
    """Email + password sign-in (AUTH_MODE=local or entra). An account linked to Microsoft has
    no password: it gets 409 `USE_MICROSOFT_SIGN_IN` so the person is told to use the Microsoft
    button (Mayank 30.11.2026: no confusion). Every other failure is INVALID_CREDENTIALS."""
    if not settings.password_sign_in:
        raise AppError(404, "NOT_FOUND", "Not found.")
    _check_rate_limit(request, settings)
    # Row lock: parallel wrong guesses must not overwrite each other's failure count.
    user = await session.scalar(
        select(User).where(func.lower(User.email) == body.email.strip().lower()).with_for_update()
    )
    if user is not None and user.is_active and user.external_id is not None:
        security_event("login_refused", request, user_id=user.id, reason="microsoft_account")
        raise use_microsoft_sign_in()
    now = datetime.now(UTC)
    if (
        user is None
        or not user.is_active
        or user.password_hash is None
        or (user.locked_until is not None and user.locked_until > now)
    ):
        burn_password_check(body.password)
        if user is None:
            security_event(
                "login_failed", request, reason="unknown_email", email_hash=email_hash(body.email)
            )
        else:
            reason = (
                "locked" if user.is_active and user.password_hash else "inactive_or_no_password"
            )
            security_event("login_failed", request, user_id=user.id, reason=reason)
        raise _invalid_credentials()
    if not verify_password(body.password, user.password_hash):
        user.failed_login_count += 1
        if user.failed_login_count >= settings.max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_login_count = 0
            security_event(
                "account_locked", request, user_id=user.id, minutes=settings.lockout_minutes
            )
        else:
            security_event(
                "login_failed",
                request,
                user_id=user.id,
                reason="wrong_password",
                failures=user.failed_login_count,
            )
        await session.commit()
        raise _invalid_credentials()
    user.failed_login_count = 0
    user.locked_until = None
    await session.commit()
    token, expires_in = create_access_token(
        user.id, settings, user.token_version, remember_me=body.remember_me
    )
    security_event(
        "login_succeeded",
        request,
        level=logging.INFO,
        user_id=user.id,
        remember_me=body.remember_me,
    )
    return LoginOut(access_token=token, expires_in=expires_in, user=_to_user_out(user))


# Reset emails per address per hour.
RESET_EMAILS_PER_HOUR = 3


@router.post("/forgot-password", status_code=204)
async def forgot_password(
    body: ForgotPasswordIn,
    request: Request,
    session: SessionDep,
    settings: Annotated[Settings, Depends(get_settings)],
    background: BackgroundTasks,
) -> Response:
    """Public. Emails a one-use link to choose a new password, valid `PASSWORD_RESET_MINUTES`
    (60). Always 204, whether or not the email has an account, so the answer tells nothing.
    Only password accounts get a link: Microsoft accounts reset their password at Microsoft,
    deactivated accounts get nothing. A new link replaces older unused links of the person.
    404 when this installation cannot send email (`password_reset` false in GET /auth/config).
    Shares the sign-in rate limit per client IP; at most 3 emails per address per hour."""
    if not settings.password_reset_available:
        raise AppError(404, "NOT_FOUND", "Not found.")
    _check_rate_limit(request, settings)
    email = body.email.strip().lower()
    reset_limiter: SlidingWindowLimiter = request.app.state.reset_limiter
    if reset_limiter.hit(email_hash(email), RESET_EMAILS_PER_HOUR) is not None:
        security_event("password_reset_limited", request, email_hash=email_hash(email))
        return Response(status_code=204)
    user = await session.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not user.is_active or user.external_id is not None:
        reason = "unknown_email" if user is None else "not_a_password_account"
        security_event(
            "password_reset_skipped", request, reason=reason, email_hash=email_hash(email)
        )
        return Response(status_code=204)
    token, _ = await issue_invite(
        session, user, None, settings, timedelta(minutes=settings.password_reset_minutes)
    )
    record_audit(session, None, "user.password_reset_requested", "user", user.id)
    await session.commit()
    url = invite_url(token, settings)
    background.add_task(
        mail.send, reset_email(user, url, settings.password_reset_minutes), settings
    )
    security_event("password_reset_requested", request, level=logging.INFO, user_id=user.id)
    return Response(status_code=204)


@router.post("/accept-invite", response_model=AcceptInviteOut)
async def accept_invite_link(
    body: AcceptInviteIn,
    request: Request,
    session: SessionDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AcceptInviteOut:
    """Public. Set the password with the one-use link an administrator handed over.
    400 `INVITE_EXPIRED` when the link is past its date, 400 `INVALID_INVITE` for anything else
    (unknown, used, replaced, account inactive). Shares the sign-in rate limit per client IP."""
    if not settings.password_sign_in:
        raise AppError(404, "NOT_FOUND", "Not found.")
    _check_rate_limit(request, settings)
    user = await accept_invite(session, body.token, body.password, settings)
    return AcceptInviteOut(email=user.email)


@router.post("/invite-info", response_model=InviteInfoOut)
async def invite_info(
    body: InviteInfoIn,
    request: Request,
    session: SessionDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> InviteInfoOut:
    """Public. Who an invite link is for, so the page can greet the person before they set a
    password; `purpose` tells an invitation from a password reset. Does not use the link up. The
    token travels in the body, never in the URL, so it stays out of access logs. Failures are the
    same as accept-invite: 400 `INVITE_EXPIRED` for a real, unused link of an active account past
    its date, otherwise 400 `INVALID_INVITE`.
    Shares the sign-in rate limit per client IP."""
    if not settings.password_sign_in:
        raise AppError(404, "NOT_FOUND", "Not found.")
    _check_rate_limit(request, settings)
    invite, user = await usable_invite(session, body.token, settings)
    inviter = await session.get(User, invite.created_by) if invite.created_by else None
    organisation = (
        await session.get(Organisation, user.organisation_id) if user.organisation_id else None
    )
    role = GlobalRole(user.global_role)
    return InviteInfoOut(
        purpose=link_purpose(invite, user),
        email=user.email,
        name=user.name,
        role=role.value,
        role_label=GLOBAL_ROLE_LABELS[role],
        organisation_name=organisation.name if organisation else None,
        inviter_name=inviter.name if inviter else None,
        expires_at=invite.expires_at,
    )


@router.post("/change-password", status_code=204)
async def change_password(
    body: ChangePasswordIn,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    """Signed-in users change their own password. Wrong attempts count towards the lockout.

    Ends every session of the user, including the one that made the change (sign in again)."""
    if not settings.password_sign_in:
        raise AppError(404, "NOT_FOUND", "Not found.")
    if user.external_id is not None:
        raise use_microsoft_sign_in()
    now = datetime.now(UTC)
    locked = user.locked_until is not None and user.locked_until > now
    if (
        locked
        or user.password_hash is None
        or not verify_password(body.current_password, user.password_hash)
    ):
        if not locked:
            user.failed_login_count += 1
            if user.failed_login_count >= settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                user.failed_login_count = 0
            await session.commit()
        raise AppError(400, "WRONG_CURRENT_PASSWORD", "The current password is not correct.")
    if body.new_password == body.current_password:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            "The request is not valid.",
            [
                {
                    "field": "new_password",
                    "issue": "same_as_current",
                    "message": "The new password must be different from the current one.",
                }
            ],
        )
    user.password_hash = hash_password(body.new_password)
    user.failed_login_count = 0
    user.locked_until = None
    user.token_version += 1  # a new password ends every session, this one too: sign in again
    await session.commit()
    security_event("password_changed", request, level=logging.INFO, user_id=user.id)
    return Response(status_code=204)


@router.post("/logout", status_code=204)
async def logout(user: CurrentUser, request: Request, session: SessionDep) -> None:
    """Sign out everywhere: every token issued to this user so far stops working.

    A user can be signed in on several devices or tabs at once (one token each); this ends
    all of them. The client also deletes its own copy of the token.
    """
    user.token_version += 1
    await session.commit()
    security_event("logout_all_sessions", request, level=logging.INFO, user_id=user.id)
