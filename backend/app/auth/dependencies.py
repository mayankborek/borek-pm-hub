"""get_current_user(): the one place that turns a request into a User."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select

from app.access_policy.models import RolePermissionSetting
from app.auth.policy import attach_role_policy
from app.auth.providers import dev, entra, local
from app.core.config import Settings, get_settings
from app.core.database import SessionDep
from app.users.models import User


async def get_current_user(
    request: Request, session: SessionDep, settings: Annotated[Settings, Depends(get_settings)]
) -> User:
    if settings.auth_mode == "dev":
        user = await dev.authenticate(request, session)
    elif settings.auth_mode == "entra" and entra.is_microsoft_token(entra.bearer_token(request)):
        # Microsoft sign-in (staff) and password sign-in (clients, outside people) side by
        # side: our own tokens carry our issuer, everything else is checked as a Microsoft one.
        user = await entra.authenticate(request, session, settings)
    else:
        user = await local.authenticate(request, session, settings)
    # The administrator's role matrix switches for this role, read fresh on every request.
    rows = await session.execute(
        select(RolePermissionSetting.permission, RolePermissionSetting.enabled).where(
            RolePermissionSetting.role == user.global_role
        )
    )
    attach_role_policy(user, {permission: enabled for permission, enabled in rows.all()})
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
