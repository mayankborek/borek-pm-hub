"""Administration of user accounts (administrator only)."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin import service
from app.admin.schemas import (
    AdminRoleOut,
    AdminUserCreate,
    AdminUserCreatedOut,
    AdminUserListOut,
    AdminUserOut,
    AdminUserUpdate,
    InviteOut,
)
from app.auth.dependencies import CurrentUser
from app.auth.emails import send_invite
from app.auth.permissions import Action, require
from app.common.enums import GlobalRole
from app.common.validation import PageParam, PageSizeParam
from app.core.config import Settings, get_settings
from app.core.database import SessionDep
from app.users.models import User

router = APIRouter(prefix="/admin/users", tags=["admin"])
roles_router = APIRouter(prefix="/admin/roles", tags=["admin"])

SettingsDep = Annotated[Settings, Depends(get_settings)]


async def _one(session: AsyncSession, user: User) -> AdminUserOut:
    return (await service.to_out(session, [user]))[0]


def _no_store(response: Response) -> None:
    """The response holds a link that works once: keep it out of caches."""
    response.headers["Cache-Control"] = "no-store"


async def _with_invite(
    session: AsyncSession,
    response: Response,
    settings: Settings,
    user: User,
    token: str | None,
    expires_at: datetime | None,
    background: BackgroundTasks,
    actor: User,
) -> AdminUserCreatedOut:
    """`token` None: no link was made (staff while Microsoft sign-in is on)."""
    _no_store(response)
    invite = None
    if token is not None and expires_at is not None:
        link = send_invite(background, settings, user, token, expires_at, actor)
        invite = InviteOut(url=link.url, expires_at=link.expires_at, emailed=link.emailed)
    return AdminUserCreatedOut(user=await _one(session, user), invite=invite)


@roles_router.get("", response_model=list[AdminRoleOut])
async def list_roles(actor: CurrentUser, session: SessionDep) -> list[AdminRoleOut]:
    """The roles in the system and how many accounts hold each. The list is fixed: rights are
    defined in the code, so an administrator gives roles to people but does not invent new ones."""
    require(actor, Action.ADMIN_USERS)
    return await service.list_roles(session)


@router.get("", response_model=AdminUserListOut)
async def list_users(
    actor: CurrentUser,
    session: SessionDep,
    q: Annotated[
        str | None, Query(max_length=100, description="Search name, email or organisation")
    ] = None,
    role: Annotated[GlobalRole | None, Query(description="Filter by role")] = None,
    organisation_id: Annotated[
        uuid.UUID | None, Query(description="Only people of this organisation (client contacts)")
    ] = None,
    status: Annotated[
        service.StatusFilter, Query(description="active, inactive or all (default)")
    ] = "all",
    page: PageParam = 1,
    page_size: PageSizeParam = 50,
) -> AdminUserListOut:
    require(actor, Action.ADMIN_USERS)
    users, total, active_total = await service.list_users(
        session,
        q=q,
        role=role,
        organisation_id=organisation_id,
        status=status,
        page=page,
        page_size=page_size,
    )
    return AdminUserListOut(
        items=await service.to_out(session, users),
        total=total,
        active_total=active_total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=AdminUserCreatedOut, status_code=201)
async def create_user(
    body: AdminUserCreate,
    actor: CurrentUser,
    session: SessionDep,
    settings: SettingsDep,
    response: Response,
    background: BackgroundTasks,
) -> AdminUserCreatedOut:
    """Creates the account without a password. Its invite link is emailed to the person, or
    returned once in `invite.url` when no email can be sent. Staff while Microsoft sign-in is on
    get no link (`invite` null): they sign in with Microsoft."""
    require(actor, Action.ADMIN_USERS)
    user, token, expires_at = await service.create_user(session, actor, body, settings)
    response.headers["Location"] = f"/api/v1/admin/users/{user.id}"
    return await _with_invite(
        session, response, settings, user, token, expires_at, background, actor
    )


@router.get("/{user_id}", response_model=AdminUserOut)
async def get_user(user_id: uuid.UUID, actor: CurrentUser, session: SessionDep) -> AdminUserOut:
    require(actor, Action.ADMIN_USERS)
    return await _one(session, await service.get_user(session, user_id))


@router.patch("/{user_id}", response_model=AdminUserOut)
async def update_user(
    user_id: uuid.UUID, body: AdminUserUpdate, actor: CurrentUser, session: SessionDep
) -> AdminUserOut:
    require(actor, Action.ADMIN_USERS)
    return await _one(session, await service.update_user(session, actor, user_id, body))


@router.post("/{user_id}/deactivate", response_model=AdminUserOut)
async def deactivate_user(
    user_id: uuid.UUID, actor: CurrentUser, session: SessionDep
) -> AdminUserOut:
    require(actor, Action.ADMIN_USERS)
    return await _one(session, await service.set_active(session, actor, user_id, active=False))


@router.post("/{user_id}/activate", response_model=AdminUserOut)
async def activate_user(
    user_id: uuid.UUID, actor: CurrentUser, session: SessionDep
) -> AdminUserOut:
    require(actor, Action.ADMIN_USERS)
    return await _one(session, await service.set_active(session, actor, user_id, active=True))


@router.post("/{user_id}/invite", response_model=AdminUserCreatedOut)
async def create_invite(
    user_id: uuid.UUID,
    actor: CurrentUser,
    session: SessionDep,
    settings: SettingsDep,
    response: Response,
    background: BackgroundTasks,
) -> AdminUserCreatedOut:
    """A new link, for a person who lost theirs or forgot their password. The older link stops
    working. Emailed, or shown once when no email can be sent. 409 `USE_MICROSOFT_SIGN_IN` for
    staff while Microsoft sign-in is on and for accounts linked to Microsoft."""
    require(actor, Action.ADMIN_USERS)
    user, token, expires_at = await service.new_invite(session, actor, user_id, settings)
    return await _with_invite(
        session, response, settings, user, token, expires_at, background, actor
    )
